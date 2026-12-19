"""Serializable form of a :class:`FeasibilityReport`, for the API, maps and JSON output.

The report itself works with integer nodes; these models name stops by order ID and
kind so they can be read without the instance. Units follow docs/conventions.md.
"""

from dispatchlab.feasibility.checker import FeasibilityReport
from dispatchlab.feasibility.schedule import RouteSchedule
from dispatchlab.feasibility.violations import ViolationKind
from dispatchlab.instance import Instance
from dispatchlab.models import Identifier, StopKind, TimeWindow
from dispatchlab.models.primitives import DomainModel


class CostSummary(DomainModel):
    distance: float
    """Total distance of the used routes, in meters (instance units for x/y problems)."""
    duration: float
    """Total time on the road of the used routes, in seconds, including waits and breaks."""
    vehicles_used: int
    unassigned: int


class ViolationSummary(DomainModel):
    kind: ViolationKind
    message: str
    driver_id: str | None = None
    order_id: str | None = None
    stop_index: int | None = None
    """Zero-based position of the stop in its route."""
    amount: float | None = None
    """Size of the violation: seconds for time-based kinds, kg or m3 for capacity."""


class VisitSummary(DomainModel):
    order_id: Identifier
    kind: StopKind
    arrival: float
    start: float
    """When service starts; later than the arrival if the driver waits."""
    departure: float
    window: TimeWindow
    """When service may start. A pickup's window starts no earlier than its release time."""
    weight_kg: float
    """On board after service."""
    volume_m3: float


class BreakSummary(DomainModel):
    break_index: int
    """Position of the break in the driver's ``breaks``."""
    after_stop: int
    """Number of stops served before the break; 0 means at the start depot."""
    start: float
    end: float


class ScheduleSummary(DomainModel):
    driver_id: Identifier
    start_time: float
    end_arrival: float
    """Arrival at the end depot."""
    distance: float
    visits: tuple[VisitSummary, ...]
    breaks: tuple[BreakSummary, ...]


class ReportSummary(DomainModel):
    """Feasibility, cost, every violation, and the timings of each route that could be
    simulated."""

    feasible: bool
    cost: CostSummary
    violations: tuple[ViolationSummary, ...]
    schedules: tuple[ScheduleSummary, ...]


def summarize(instance: Instance, report: FeasibilityReport) -> ReportSummary:
    """Convert ``report``, produced by checking a solution of ``instance``."""
    cost = report.cost
    return ReportSummary(
        feasible=report.is_feasible,
        cost=CostSummary(
            distance=cost.distance,
            duration=cost.duration,
            vehicles_used=cost.vehicles_used,
            unassigned=cost.unassigned,
        ),
        violations=tuple(
            ViolationSummary(
                kind=v.kind,
                message=v.message,
                driver_id=v.driver_id,
                order_id=v.order_id,
                stop_index=v.stop_index,
                amount=v.amount,
            )
            for v in report.violations
        ),
        schedules=tuple(
            _schedule(instance, driver_id, s) for driver_id, s in report.schedules.items()
        ),
    )


def _schedule(instance: Instance, driver_id: str, schedule: RouteSchedule) -> ScheduleSummary:
    idx = instance.nodes
    visits = []
    for v in schedule.visits:
        stop = idx.stop_for(v.node)
        visits.append(
            VisitSummary(
                order_id=stop.order_id,
                kind=stop.kind,
                arrival=v.arrival,
                start=v.start,
                departure=v.departure,
                window=TimeWindow(start=idx.ready[v.node], end=idx.due[v.node]),
                weight_kg=v.weight,
                volume_m3=v.volume,
            )
        )
    return ScheduleSummary(
        driver_id=driver_id,
        start_time=schedule.start_time,
        end_arrival=schedule.end_arrival,
        distance=schedule.distance,
        visits=tuple(visits),
        breaks=tuple(
            BreakSummary(break_index=b.break_index, after_stop=b.position, start=b.start, end=b.end)
            for b in schedule.breaks
        ),
    )
