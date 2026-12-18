"""Independent validation of a complete solution against its problem."""

from collections import Counter
from dataclasses import dataclass

from dispatchlab.feasibility.schedule import RouteEvaluator, RouteSchedule
from dispatchlab.feasibility.violations import Violation, ViolationKind
from dispatchlab.instance import Instance
from dispatchlab.models import Route, Solution, StopKind


@dataclass(frozen=True, slots=True)
class Cost:
    """Solution cost. Distance in meters, duration in seconds (summed over used drivers)."""

    distance: float
    duration: float
    vehicles_used: int
    unassigned: int


@dataclass(frozen=True)
class FeasibilityReport:
    violations: tuple[Violation, ...]
    schedules: dict[str, RouteSchedule]
    """Timings for every route that was well formed enough to simulate, by driver ID."""
    cost: Cost

    @property
    def is_feasible(self) -> bool:
        return not self.violations

    def counts(self) -> Counter[ViolationKind]:
        return Counter(v.kind for v in self.violations)


def check_solution(instance: Instance, solution: Solution) -> FeasibilityReport:
    """Validate ``solution`` and explain every violation.

    Structural problems (unknown IDs, duplicated or missing stops, orders split across
    routes) are found first. Routes without unknown orders or duplicates are then
    simulated, which finds precedence, time-window, capacity, shift and break
    violations. Routes are not simulated if they contain unknown orders or duplicates,
    because their timings would be meaningless.
    """
    return _Checker(instance, solution).run()


class _Checker:
    def __init__(self, instance: Instance, solution: Solution) -> None:
        self.instance = instance
        self.idx = instance.nodes
        self.solution = solution
        self.violations: list[Violation] = []
        # Where each (order, stop kind) was seen first: (driver ID, stop index).
        self.where: dict[tuple[str, StopKind], tuple[str, int]] = {}
        self.unassigned: set[str] = set()

    def add(
        self,
        kind: ViolationKind,
        message: str,
        *,
        driver_id: str | None = None,
        order_id: str | None = None,
        stop_index: int | None = None,
    ) -> None:
        self.violations.append(Violation(kind, message, driver_id, order_id, stop_index))

    def run(self) -> FeasibilityReport:
        schedulable = [r for r in self.solution.routes if self.scan_route(r) and r.stops]
        self.scan_unassigned()
        self.account_for_orders()

        evaluator = RouteEvaluator(self.instance)
        schedules: dict[str, RouteSchedule] = {}
        for route in schedulable:
            nodes = [self.idx.node_for(stop) for stop in route.stops]
            schedule = evaluator.evaluate(self.idx.driver_pos[route.driver_id], nodes)
            schedules[route.driver_id] = schedule
            self.violations.extend(schedule.violations)

        cost = Cost(
            distance=sum(s.distance for s in schedules.values()),
            duration=sum(s.duration for s in schedules.values()),
            vehicles_used=len(schedules),
            unassigned=len(self.unassigned),
        )
        return FeasibilityReport(tuple(self.violations), schedules, cost)

    def scan_route(self, route: Route) -> bool:
        """Record the route's stops; return whether it is well formed enough to simulate."""
        ok = route.driver_id in self.idx.driver_pos
        if not ok:
            self.add(
                ViolationKind.UNKNOWN_DRIVER,
                f"route for unknown driver {route.driver_id!r}",
                driver_id=route.driver_id,
            )
        for k, stop in enumerate(route.stops):
            oid = stop.order_id
            if oid not in self.idx.order_pos:
                self.add(
                    ViolationKind.UNKNOWN_ORDER,
                    f"{route.driver_id}: stop {k + 1} refers to unknown order {oid!r}",
                    driver_id=route.driver_id,
                    order_id=oid,
                    stop_index=k,
                )
                ok = False
                continue
            key = (oid, stop.kind)
            if key in self.where:
                first_driver, first_k = self.where[key]
                self.add(
                    ViolationKind.DUPLICATE,
                    f"{oid} {stop.kind.value} appears twice: stop {first_k + 1} of "
                    f"{first_driver} and stop {k + 1} of {route.driver_id}",
                    driver_id=route.driver_id,
                    order_id=oid,
                    stop_index=k,
                )
                ok = False
                continue
            self.where[key] = (route.driver_id, k)
        return ok

    def scan_unassigned(self) -> None:
        for oid in self.solution.unassigned:
            if oid not in self.idx.order_pos:
                self.add(
                    ViolationKind.UNKNOWN_ORDER,
                    f"unassigned list names unknown order {oid!r}",
                    order_id=oid,
                )
            elif oid in self.unassigned:
                self.add(
                    ViolationKind.DUPLICATE,
                    f"{oid} is listed as unassigned more than once",
                    order_id=oid,
                )
            else:
                self.unassigned.add(oid)

    def account_for_orders(self) -> None:
        for order in self.idx.problem.orders:
            oid = order.id
            pickup = self.where.get((oid, StopKind.PICKUP))
            delivery = self.where.get((oid, StopKind.DELIVERY))
            if pickup is None and delivery is None:
                if oid not in self.unassigned:
                    self.add(
                        ViolationKind.UNACCOUNTED_ORDER,
                        f"{oid} is neither on a route nor listed as unassigned",
                        order_id=oid,
                    )
                continue
            if oid in self.unassigned:
                self.add(
                    ViolationKind.ASSIGNED_AND_UNASSIGNED,
                    f"{oid} is on a route and also listed as unassigned",
                    order_id=oid,
                )
            if pickup is not None and delivery is not None:
                if pickup[0] != delivery[0]:
                    self.add(
                        ViolationKind.SPLIT_ORDER,
                        f"{oid} is picked up by {pickup[0]} but delivered by {delivery[0]}",
                        driver_id=delivery[0],
                        order_id=oid,
                    )
            elif pickup is not None:
                self.add(
                    ViolationKind.INCOMPLETE_ORDER,
                    f"{oid} is picked up by {pickup[0]} but never delivered",
                    driver_id=pickup[0],
                    order_id=oid,
                )
            elif delivery is not None:
                self.add(
                    ViolationKind.INCOMPLETE_ORDER,
                    f"{oid} is delivered by {delivery[0]} but never picked up",
                    driver_id=delivery[0],
                    order_id=oid,
                )
