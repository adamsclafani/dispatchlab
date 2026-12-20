"""Request and response bodies. Problems and solutions use the core models unchanged."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field

from dispatchlab.feasibility.export import ReportSummary
from dispatchlab.models import Problem, Solution
from dispatchlab.models.primitives import DomainModel

SolverName = Literal[
    "greedy", "ls", "ls-best", "alns", "alns-vehicles", "ortools", "ortools-vehicles"
]
"""The names in :data:`dispatchlab.solvers.SOLVERS`, spelled out for the OpenAPI schema."""


class TravelOptions(DomainModel):
    """How travel is estimated for lat/lon problems. Problems with x/y coordinates use
    Euclidean distance with travel time equal to distance and ignore these."""

    matrix: Literal["haversine", "osrm"] = "haversine"
    """``haversine``: straight-line distance with the speed and detour below. ``osrm``:
    road distances and times from the server's OSRM server, if it has one."""
    speed_kmh: Annotated[float, Field(gt=0, allow_inf_nan=False)] = 25.0
    """Average speed for ``haversine``."""
    detour_factor: Annotated[float, Field(ge=1, allow_inf_nan=False)] = 1.3
    """Road distance divided by straight-line distance, for ``haversine``."""


class CheckRequest(DomainModel):
    problem: Problem
    solution: Solution
    travel: TravelOptions = TravelOptions()


class MapRequest(DomainModel):
    problem: Problem
    solution: Solution
    travel: TravelOptions = TravelOptions()


class SolveRequest(DomainModel):
    problem: Problem
    solver: SolverName = "alns"
    seed: Annotated[int, Field(ge=0)] = 0
    time_limit: Annotated[float | None, Field(gt=0, allow_inf_nan=False)] = None
    """Seconds. Without it the server's default applies; see ``GET /version``."""
    travel: TravelOptions = TravelOptions()


class SolveResponse(DomainModel):
    solver: str
    seed: int
    time_limit: float
    runtime: float
    """Wall-clock seconds spent solving, without building the travel matrix."""
    solution: Solution
    report: ReportSummary


class Health(DomainModel):
    status: Literal["ok"] = "ok"


class SolverInfo(DomainModel):
    name: str
    available: bool
    """False when the solver needs an optional dependency that is not installed."""


class Limits(DomainModel):
    max_body_bytes: int
    max_orders: int
    max_drivers: int
    default_time_limit: float
    max_time_limit: float
    solve_timeout: float
    max_job_time_limit: float


class VersionInfo(DomainModel):
    version: str
    python: str
    solvers: tuple[SolverInfo, ...]
    limits: Limits
    maps: bool
    """Whether ``POST /map`` is available (the server has the ``viz`` extra)."""
    osrm: bool
    """Whether maps follow the roads through an OSRM server."""


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class JobInfo(DomainModel):
    id: str
    status: JobStatus
    submitted_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    result: SolveResponse | None = None
    """Set when the job is done."""
    error: str | None = None
    """Set when the job failed."""


class ErrorItem(DomainModel):
    loc: tuple[str | int, ...]
    """Where the problem is, e.g. ``["body", "problem", "orders", 0, "pickup_window"]``."""
    msg: str
    type: str


class ValidationErrorResponse(DomainModel):
    """The body of every 422 response."""

    detail: tuple[ErrorItem, ...]


class ErrorResponse(DomainModel):
    """The body of other error responses, such as 404, 413, 429, 501, 502 and 504."""

    detail: str
