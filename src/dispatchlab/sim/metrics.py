"""Metrics of a simulated day, computed from its event log."""

from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from typing import Any

from dispatchlab.models import Problem
from dispatchlab.sim.dispatch import SolverRun


@dataclass(frozen=True)
class Metrics:
    """Times and distances in the problem's units (seconds and meters for city data)."""

    orders: int
    delivered: int
    rejected: int
    """Turned down when they were released."""
    missed: int
    """Never accepted nor rejected: they waited until the day ended (rejection off)."""
    on_time: int
    """Delivered orders whose pickup and delivery both started inside their windows."""
    total_lateness: float
    """Over all stops: how long after its window closed service started."""
    max_lateness: float
    late_breaks: int
    overtime: float
    """Total time drivers got back after their shift ended."""
    distance: float
    decisions: int
    solver_runs: int
    """Decisions that ran the solver (ALNS), not only insertion."""
    runtime_total: float
    """Wall-clock seconds spent deciding: the only number here that varies between runs."""
    runtime_max: float

    @property
    def on_time_rate(self) -> float:
        """Share of delivered orders that were on time (1 when none were delivered)."""
        return self.on_time / self.delivered if self.delivered else 1.0

    def as_dict(self) -> dict[str, Any]:
        return {**asdict(self), "on_time_rate": self.on_time_rate}


def compute_metrics(
    problem: Problem, log: Iterable[dict[str, Any]], runs: Sequence[SolverRun] = ()
) -> Metrics:
    late: dict[str, float] = {}
    delivered: set[str] = set()
    counts = {"reject": 0, "missed": 0, "break": 0}
    total = worst = overtime = distance = 0.0
    late_breaks = 0
    for e in log:
        event = e["event"]
        if event == "start":
            amount = e["late"]
            late[e["order"]] = max(late.get(e["order"], 0.0), amount)
            total += amount
            worst = max(worst, amount)
        elif event == "complete" and e["stop"] == "delivery":
            delivered.add(e["order"])
        elif event == "depart":
            distance += e["distance"]
        elif event == "arrive" and e["stop"] == "end depot":
            overtime += e["overtime"]
        elif event == "break" and e["late"] > 0:
            late_breaks += 1
        if event in counts:
            counts[event] += 1
    return Metrics(
        orders=len(problem.orders),
        delivered=len(delivered),
        rejected=counts["reject"],
        missed=counts["missed"],
        on_time=sum(1 for o in delivered if late.get(o, 0.0) == 0),
        total_lateness=total,
        max_lateness=worst,
        late_breaks=late_breaks,
        overtime=overtime,
        distance=distance,
        decisions=len(runs),
        solver_runs=sum(1 for r in runs if r.iterations),
        runtime_total=sum(r.seconds for r in runs),
        runtime_max=max((r.seconds for r in runs), default=0.0),
    )
