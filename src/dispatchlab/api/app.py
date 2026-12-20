"""The FastAPI application. Build one with :func:`create_app`."""

import asyncio
import platform
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.concurrency import run_in_threadpool

from dispatchlab import __version__
from dispatchlab.api import service
from dispatchlab.api.jobs import JobStore, QueueFullError
from dispatchlab.api.schemas import (
    CheckRequest,
    ErrorItem,
    ErrorResponse,
    Health,
    JobInfo,
    Limits,
    MapRequest,
    SolveRequest,
    SolveResponse,
    SolverInfo,
    ValidationErrorResponse,
    VersionInfo,
)
from dispatchlab.api.settings import Settings
from dispatchlab.feasibility.export import ReportSummary
from dispatchlab.matrix import OsrmError

DESCRIPTION = """\
Solve pickup and delivery problems with time windows, and check solutions.

Problems and solutions use the same JSON format as the `dispatchlab` command line.
Times are seconds from the start of the planning horizon, distances meters, weights
kilograms and volumes cubic meters.
"""

INVALID: dict[int | str, dict[str, Any]] = {
    422: {"model": ValidationErrorResponse, "description": "Invalid or too large input"}
}
OSRM_FAILED: dict[int | str, dict[str, Any]] = {
    502: {"model": ErrorResponse, "description": "The OSRM server failed to build the matrix"}
}


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application. Without ``settings``, they are read from the environment."""
    settings = settings or Settings.from_env()
    # Solver threads cannot be interrupted: a request that times out leaves its solve
    # running until the solver's own time limit, which the server caps.
    solve_pool = ThreadPoolExecutor(settings.solve_workers, thread_name_prefix="solve")
    jobs = JobStore(settings.job_workers, settings.max_active_jobs, settings.keep_finished_jobs)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        solve_pool.shutdown(wait=False, cancel_futures=True)
        jobs.shutdown()

    app = FastAPI(
        title="dispatchlab",
        version=__version__,
        description=DESCRIPTION,
        max_body_size=settings.max_body_bytes,
        lifespan=lifespan,
        responses={413: {"model": ErrorResponse, "description": "Request body too large"}},
    )
    app.state.settings = settings
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(service.InputError, _input_error)
    app.add_exception_handler(OsrmError, _osrm_error)

    @app.get("/health", tags=["service"])
    def health() -> Health:
        """Liveness check."""
        return Health()

    @app.get("/version", tags=["service"])
    def version() -> VersionInfo:
        """Versions, solvers and the server's limits."""
        return VersionInfo(
            version=__version__,
            python=platform.python_version(),
            solvers=tuple(
                SolverInfo(name=name, available=ok)
                for name, ok in service.available_solvers().items()
            ),
            limits=Limits(
                max_body_bytes=settings.max_body_bytes,
                max_orders=settings.max_orders,
                max_drivers=settings.max_drivers,
                default_time_limit=settings.default_time_limit,
                max_time_limit=settings.max_time_limit,
                solve_timeout=settings.solve_timeout,
                max_job_time_limit=settings.max_job_time_limit,
            ),
            maps=service.maps_available(),
            osrm=settings.osrm_url is not None,
        )

    @app.post("/check", tags=["solve"], responses={**INVALID, **OSRM_FAILED})
    async def check(request: CheckRequest) -> ReportSummary:
        """Check a solution against its problem.

        An infeasible solution is still a successful check: the report lists every
        violation. Only malformed input is answered with 422.
        """
        service.check_size(request.problem, settings)
        service.check_travel(request.problem, request.travel, settings)
        return await run_in_threadpool(_check, request, settings)

    @app.post(
        "/solve",
        tags=["solve"],
        responses={
            **INVALID,
            **OSRM_FAILED,
            504: {"model": ErrorResponse, "description": "The solve took too long"},
        },
    )
    async def solve(request: SolveRequest) -> SolveResponse:
        """Solve a problem and check the result.

        The solver stops at `time_limit` seconds (the server's default when omitted).
        Solves that need more than the server's maximum belong in `POST /jobs`.
        """
        time_limit = service.solve_time_limit(request, settings, job=False)
        future = solve_pool.submit(_solve, request, time_limit, settings)
        try:
            return await asyncio.wait_for(asyncio.wrap_future(future), settings.solve_timeout)
        except TimeoutError:
            raise HTTPException(
                504,
                f"the solve did not finish within {settings.solve_timeout:g} s; "
                "submit long solves to POST /jobs",
            ) from None

    @app.post(
        "/map",
        tags=["maps"],
        response_class=HTMLResponse,
        responses={
            200: {"content": {"text/html": {}}, "description": "The map as an HTML page"},
            **INVALID,
            501: {"model": ErrorResponse, "description": "The viz extra is not installed"},
            **OSRM_FAILED,
        },
    )
    async def draw_map(request: MapRequest) -> HTMLResponse:
        """Draw a solution as an interactive map (Leaflet, rendered by folium).

        Routes follow the roads when the server has an OSRM server configured
        (`DISPATCHLAB_OSRM_URL`), and are straight lines otherwise.
        """
        service.check_size(request.problem, settings)
        service.check_travel(request.problem, request.travel, settings)
        if not service.maps_available():
            raise HTTPException(501, "maps need the viz extra, which this server does not have")
        html = await run_in_threadpool(service.render_map, request, settings)
        return HTMLResponse(html)

    @app.post(
        "/jobs",
        tags=["jobs"],
        status_code=202,
        responses={
            **INVALID,
            429: {"model": ErrorResponse, "description": "Too many jobs are active"},
        },
    )
    def submit_job(request: SolveRequest, response: Response) -> JobInfo:
        """Start a solve in the background; poll `GET /jobs/{id}` for the result.

        Takes the same body as `POST /solve` and allows longer time limits. Jobs are
        kept in memory and lost when the server restarts.
        """
        time_limit = service.solve_time_limit(request, settings, job=True)
        try:
            job = jobs.submit(lambda: _solve(request, time_limit, settings))
        except QueueFullError as exc:
            raise HTTPException(429, str(exc)) from None
        response.headers["Location"] = f"/jobs/{job.id}"
        return job

    @app.get(
        "/jobs/{job_id}",
        tags=["jobs"],
        responses={404: {"model": ErrorResponse, "description": "No such job"}},
    )
    def get_job(job_id: str) -> JobInfo:
        """A job's status, and its result once it is done."""
        job = jobs.get(job_id)
        if job is None:
            raise HTTPException(404, f"no job {job_id!r}; finished jobs are kept for a while")
        return job

    return app


def _solve(request: SolveRequest, time_limit: float, settings: Settings) -> SolveResponse:
    instance = service.build_instance(request.problem, request.travel, settings)
    return service.solve(instance, request, time_limit)


def _check(request: CheckRequest, settings: Settings) -> ReportSummary:
    instance = service.build_instance(request.problem, request.travel, settings)
    return service.check(instance, request.solution)


def _errors(items: list[ErrorItem]) -> JSONResponse:
    body = ValidationErrorResponse(detail=tuple(items))
    return JSONResponse(body.model_dump(mode="json"), status_code=422)


async def _validation_error(_: Request, exc: Exception) -> JSONResponse:
    """Pydantic's messages and locations, without echoing the (possibly large) input."""
    assert isinstance(exc, RequestValidationError)
    return _errors(
        [ErrorItem(loc=tuple(err["loc"]), msg=err["msg"], type=err["type"]) for err in exc.errors()]
    )


async def _input_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, service.InputError)
    return _errors([ErrorItem(loc=exc.loc, msg=exc.msg, type="value_error")])


async def _osrm_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, OsrmError)
    return JSONResponse(ErrorResponse(detail=str(exc)).model_dump(mode="json"), status_code=502)
