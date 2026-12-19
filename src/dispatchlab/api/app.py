"""The FastAPI application. Build one with :func:`create_app`."""

import platform
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from dispatchlab import __version__
from dispatchlab.api import service
from dispatchlab.api.schemas import (
    CheckRequest,
    ErrorItem,
    ErrorResponse,
    Health,
    Limits,
    SolverInfo,
    ValidationErrorResponse,
    VersionInfo,
)
from dispatchlab.api.settings import Settings
from dispatchlab.feasibility.export import ReportSummary

DESCRIPTION = """\
Solve pickup and delivery problems with time windows, and check solutions.

Problems and solutions use the same JSON format as the `dispatchlab` command line.
Times are seconds from the start of the planning horizon, distances meters, weights
kilograms and volumes cubic meters.
"""

INVALID: dict[int | str, dict[str, Any]] = {
    422: {"model": ValidationErrorResponse, "description": "Invalid or too large input"}
}


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application. Without ``settings``, they are read from the environment."""
    settings = settings or Settings.from_env()
    app = FastAPI(
        title="dispatchlab",
        version=__version__,
        description=DESCRIPTION,
        max_body_size=settings.max_body_bytes,
        responses={413: {"model": ErrorResponse, "description": "Request body too large"}},
    )
    app.state.settings = settings
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(service.InputError, _input_error)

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
        )

    @app.post("/check", tags=["solve"], responses=INVALID)
    async def check(request: CheckRequest) -> ReportSummary:
        """Check a solution against its problem.

        An infeasible solution is still a successful check: the report lists every
        violation. Only malformed input is answered with 422.
        """
        service.check_size(request.problem, settings)
        return await run_in_threadpool(_check, request)

    return app


def _check(request: CheckRequest) -> ReportSummary:
    instance = service.build_instance(request.problem, request.travel)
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
