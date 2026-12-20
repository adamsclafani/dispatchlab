"""What the endpoints do, without the HTTP layer: validate, build, solve, check."""

import importlib.util
import time

from dispatchlab.api.schemas import MapRequest, SolveRequest, SolveResponse, TravelOptions
from dispatchlab.api.settings import Settings
from dispatchlab.feasibility import check_solution
from dispatchlab.feasibility.export import ReportSummary, summarize
from dispatchlab.instance import Instance
from dispatchlab.matrix import (
    EuclideanProvider,
    HaversineProvider,
    MatrixProvider,
    OsrmError,
    OsrmProvider,
)
from dispatchlab.models import Problem, Solution
from dispatchlab.solvers import SOLVERS, get_solver
from dispatchlab.solvers import ortools as ortools_adapter

Loc = tuple[str | int, ...]


class InputError(ValueError):
    """A request that parsed but cannot be served. Answered with 422, in the same shape
    as a validation error."""

    def __init__(self, loc: Loc, msg: str) -> None:
        super().__init__(msg)
        self.loc = loc
        self.msg = msg


def solver_available(name: str) -> bool:
    return not name.startswith("ortools") or ortools_adapter.available()


def available_solvers() -> dict[str, bool]:
    return {name: solver_available(name) for name in sorted(SOLVERS)}


def maps_available() -> bool:
    return importlib.util.find_spec("folium") is not None


def check_size(problem: Problem, settings: Settings) -> None:
    if len(problem.orders) > settings.max_orders:
        raise InputError(
            ("body", "problem", "orders"),
            f"{len(problem.orders)} orders; this server accepts at most {settings.max_orders}",
        )
    if len(problem.drivers) > settings.max_drivers:
        raise InputError(
            ("body", "problem", "drivers"),
            f"{len(problem.drivers)} drivers; this server accepts at most {settings.max_drivers}",
        )


def check_travel(problem: Problem, travel: TravelOptions, settings: Settings) -> None:
    """Refuse an OSRM matrix the server cannot build, before any work is queued."""
    if travel.matrix != "osrm":
        return
    if settings.osrm_url is None:
        raise InputError(
            ("body", "travel", "matrix"),
            "this server has no OSRM server configured (DISPATCHLAB_OSRM_URL)",
        )
    if problem.is_planar:
        raise InputError(
            ("body", "travel", "matrix"),
            "the osrm matrix needs lat/lon locations; this problem uses x/y",
        )


def solve_time_limit(request: SolveRequest, settings: Settings, *, job: bool) -> float:
    """Validate ``request`` against the server limits; return the time limit to use."""
    check_size(request.problem, settings)
    check_travel(request.problem, request.travel, settings)
    if not solver_available(request.solver):
        raise InputError(
            ("body", "solver"),
            f"the {request.solver} solver needs the ortools extra, which this server "
            "does not have installed",
        )
    if request.time_limit is None:
        return settings.default_time_limit
    limit = settings.max_job_time_limit if job else settings.max_time_limit
    if request.time_limit > limit:
        hint = "" if job else "; submit longer solves to POST /jobs"
        raise InputError(
            ("body", "time_limit"),
            f"{request.time_limit:g} s is above this server's maximum of {limit:g} s{hint}",
        )
    return request.time_limit


def build_instance(problem: Problem, travel: TravelOptions, settings: Settings) -> Instance:
    """The instance for ``problem``. Raises :class:`OsrmError` when OSRM fails, which is
    the OSRM server's fault rather than the request's (502, not 422)."""
    check_travel(problem, travel, settings)
    provider: MatrixProvider
    if problem.is_planar:
        provider = EuclideanProvider()
    elif travel.matrix == "osrm" and settings.osrm_url is not None:
        provider = OsrmProvider(settings.osrm_url)
    else:
        provider = HaversineProvider(travel.speed_kmh, travel.detour_factor)
    try:
        return Instance.build(problem, provider)
    except OsrmError:
        raise
    except ValueError as exc:
        raise InputError(("body", "problem"), str(exc)) from exc


def solve(instance: Instance, request: SolveRequest, time_limit: float) -> SolveResponse:
    solver = get_solver(request.solver)
    started = time.perf_counter()
    solution = solver.solve(instance, seed=request.seed, time_limit=time_limit)
    runtime = time.perf_counter() - started
    return SolveResponse(
        solver=request.solver,
        seed=request.seed,
        time_limit=time_limit,
        runtime=runtime,
        solution=solution,
        report=summarize(instance, check_solution(instance, solution)),
    )


def check(instance: Instance, solution: Solution) -> ReportSummary:
    return summarize(instance, check_solution(instance, solution))


def render_map(request: MapRequest, settings: Settings) -> str:
    """The map as an HTML page. Needs the ``viz`` extra."""
    from dispatchlab.viz import route_map  # noqa: PLC0415
    from dispatchlab.viz.osrm import OsrmGeometry  # noqa: PLC0415

    instance = build_instance(request.problem, request.travel, settings)
    geometry = OsrmGeometry(settings.osrm_url, timeout=5) if settings.osrm_url else None
    html: str = route_map(instance, request.solution, geometry=geometry).get_root().render()
    return html
