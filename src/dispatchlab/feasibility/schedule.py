"""Timing simulation of a single route, shared by the checker and the solvers.

Schedule rules:

* The driver leaves the start depot at ``shift.start``.
* Arriving early at a stop means waiting until it is ready; service then starts.
  Starting service after the window closes is a ``TIME_WINDOW`` violation.
* The driver leaves a stop as soon as its service is done.
* Breaks are taken in order of window start. Where they go depends on the problem's
  ``break_policy``.

  ``"flexible"`` (the default): a break may go anywhere on a leg between two points of
  the route, including partway through the drive or while waiting at the next stop;
  see :mod:`dispatchlab.feasibility.breaks` for the timing of a leg. The route is
  feasible if some choice of legs keeps everything on time. The schedule reported is
  the one that gets the driver back to its end depot earliest, with ties going to the
  choice that takes breaks on the earliest legs. Breaks still pending at the end depot
  are allowed only if they can still start inside their windows after the return. If
  no choice works, the schedule follows the one that gets furthest along the route,
  and from the point where every choice fails a break is put on a leg only when
  postponing it past the next point would make it, or a break behind it, too late.

  ``"earliest"``: breaks are taken at the current stop (or depot) before departing:

  1. if the break window is already open, take the break now;
  2. otherwise, if postponing it to the next stop would make it, or a break behind it
     (breaks wait in turn), start after its window closes, wait here until the window
     opens and take it;
  3. otherwise postpone it.

  Breaks still pending when the driver reaches the end depot are not required: the
  shift is over.

  Under either policy, a break that starts after its window closes is a
  ``BREAK_MISSED`` violation. The model only accepts breaks that can be taken one after
  another inside their windows, so with ``"earliest"`` this cannot happen in a valid
  problem; with ``"flexible"`` it means no choice of legs keeps the breaks on time.
* Arriving at the end depot after ``shift.end`` is a ``SHIFT_END`` violation.
* Serving an order pinned to another driver (``Order.driver_id``) is a ``WRONG_DRIVER``
  violation, reported once per order: at its pickup, or at its delivery if the pickup
  is not on the route.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from dispatchlab.feasibility.breaks import INF, BreakSpec, BreakTable, advance
from dispatchlab.feasibility.violations import Violation, ViolationKind, clock, duration
from dispatchlab.instance import Instance, NodeKind
from dispatchlab.models import Driver
from dispatchlab.models.primitives import EPS


@dataclass(frozen=True, slots=True)
class Visit:
    """Timing at one stop. ``weight`` and ``volume`` are on board after service."""

    node: int
    arrival: float
    start: float
    departure: float
    weight: float
    volume: float


@dataclass(frozen=True, slots=True)
class BreakVisit:
    """A break taken after ``position`` stops (0 means after leaving the start depot)
    and before the next one. Under the flexible policy it may start while driving or
    while waiting at the next stop."""

    break_index: int
    position: int
    start: float
    end: float


@dataclass(frozen=True, slots=True)
class RouteSchedule:
    driver: int
    visits: tuple[Visit, ...]
    breaks: tuple[BreakVisit, ...]
    start_time: float
    end_arrival: float
    distance: float
    violations: tuple[Violation, ...]

    @property
    def feasible(self) -> bool:
        return not self.violations

    @property
    def duration(self) -> float:
        return self.end_arrival - self.start_time


def sorted_breaks(driver: Driver) -> tuple[BreakSpec, ...]:
    """A driver's breaks in the order they are taken: by window start, ties as declared."""
    ordered = sorted(driver.breaks, key=lambda b: b.window.start)
    return tuple((b.window.start, b.window.end, b.duration) for b in ordered)


def break_start(
    t: float, breaks: Sequence[BreakSpec], first: int, next_done: float
) -> float | None:
    """When break ``first`` of ``breaks`` starts under the earliest-break policy, or
    ``None`` to postpone it.

    ``breaks`` is in the order of :func:`sorted_breaks`, and ``first`` is the first one
    not taken yet. ``t`` is when the driver could leave the current stop and
    ``next_done`` when service at the next stop would end if it left now (the arrival,
    for an end depot). The break starts now if its window is open, at the window start if
    postponing it would make it or a break behind it too late (see :func:`can_postpone`),
    and is postponed otherwise. A start after the window end means it is missed.
    """
    window_start = breaks[first][0]
    if t >= window_start:
        return t
    if can_postpone(breaks, first, next_done):
        return None
    return window_start


def can_postpone(breaks: Sequence[BreakSpec], first: int, done: float) -> bool:
    """Whether break ``first`` can wait for the next stop, where service ends at ``done``.

    Breaks are taken in order, so the breaks behind it wait too. Taken in turn from
    ``done``, each must start inside its window. A break whose window opens at or after
    the time it is reached starts at its window start either way, and so does every
    break after it, so the check stops there.
    """
    for k in range(first, len(breaks)):
        window_start, window_end, length = breaks[k]
        if done <= window_start:
            return True
        if done > window_end + EPS:
            return False
        done += length
    return True


class _InfeasibleError(Exception):
    """Raised internally to stop at the first violation in fail-fast mode."""


class RouteEvaluator:
    """Simulates routes of an :class:`Instance`.

    Routes are given as node sequences without depots. The evaluator assumes each node
    appears at most once; the checker enforces that before calling it. A delivery whose
    pickup is not on the route at all is tolerated here (the checker reports it), and so
    is a pickup without its delivery.
    """

    def __init__(self, instance: Instance) -> None:
        self.instance = instance
        # Nested lists make scalar lookups in a Python loop much faster than numpy.
        self.dist: list[list[float]] = instance.matrix.distance.tolist()
        self.dur: list[list[float]] = instance.matrix.duration.tolist()
        flexible = instance.problem.break_policy == "flexible"
        self.tables: list[BreakTable | None] = [
            BreakTable(sorted_breaks(d)) if flexible and d.breaks else None
            for d in instance.problem.drivers
        ]
        """Per driver, the table for flexible breaks, or ``None`` when the driver has no
        breaks or the policy is earliest (the two policies agree without breaks)."""

    def _run(self, driver: int, route: Sequence[int], *, fail_fast: bool) -> "_RouteRun":
        if self.tables[driver] is None:
            return _RouteRun(self, driver, route, fail_fast=fail_fast)
        return _FlexibleRun(self, driver, route, fail_fast=fail_fast)

    def evaluate(self, driver: int, route: Sequence[int]) -> RouteSchedule:
        return self._run(driver, route, fail_fast=False).run()

    def service_end(self, t: float, here: int, node: int) -> float:
        """When service at ``node`` ends (the arrival, for an end depot) if the driver
        leaves ``here`` at ``t``, with the matrix travel time and no break on the way."""
        idx = self.instance.nodes
        arrival = t + self.dur[here][node]
        if idx.kind[node] is NodeKind.END:
            return arrival
        return max(arrival, idx.ready[node]) + idx.service[node]

    def is_feasible(self, driver: int, route: Sequence[int]) -> bool:
        try:
            self._run(driver, route, fail_fast=True).run()
        except _InfeasibleError:
            return False
        return True


class _RouteRun:
    """State of one route simulation. See the module docstring for the rules."""

    def __init__(
        self, evaluator: RouteEvaluator, driver: int, route: Sequence[int], *, fail_fast: bool
    ) -> None:
        self.evaluator = evaluator
        self.idx = evaluator.instance.nodes
        self.dist, self.dur = evaluator.dist, evaluator.dur
        self.driver = driver
        self.drv = self.idx.problem.drivers[driver]
        self.cap = self.idx.problem.vehicle(self.drv.vehicle_id).capacity
        self.route = route
        self.fail_fast = fail_fast

        self.position = {node: k for k, node in enumerate(route)}
        self.break_numbers = sorted(range(len(self.drv.breaks)), key=self._break_start)
        """Declared break numbers in the order they are taken."""
        self.break_specs = sorted_breaks(self.drv)
        self.taken = 0
        self.breaks: list[BreakVisit] = []
        self.visits: list[Visit] = []
        self.violations: list[Violation] = []
        self.on_board: set[int] = set()
        self.t = self.drv.shift.start
        self.here = self.idx.start(driver)
        self.weight = self.volume = self.distance = 0.0

    def _break_start(self, b: int) -> float:
        return self.drv.breaks[b].window.start

    def violate(
        self,
        kind: ViolationKind,
        message: str,
        *,
        order_id: str | None = None,
        stop_index: int | None = None,
        amount: float | None = None,
    ) -> None:
        drv_id = self.drv.id
        self.violations.append(
            Violation(kind, f"{drv_id}: {message}", drv_id, order_id, stop_index, amount)
        )
        if self.fail_fast:
            raise _InfeasibleError

    def run(self) -> RouteSchedule:
        for k, node in enumerate(self.route):
            self.serve(k, node)
        self.finish()
        return RouteSchedule(
            driver=self.driver,
            visits=tuple(self.visits),
            breaks=tuple(self.breaks),
            start_time=self.drv.shift.start,
            end_arrival=self.t,
            distance=self.distance,
            violations=tuple(self.violations),
        )

    def leg(self, nxt: int, served: int) -> tuple[float, float]:
        """Drive from the current point to ``nxt``, taking breaks on the way.

        ``served`` is the number of stops served so far. Returns when the driver reaches
        ``nxt`` and when it is ready for service there (later, after a break taken while
        waiting there).
        """
        self.take_breaks(nxt, served)
        arrival = self.t + self.dur[self.here][nxt]
        return arrival, arrival

    def take_breaks(self, nxt: int, served: int) -> None:
        """Take every pending break the earliest-break policy says to take before leaving."""
        while self.taken < len(self.break_specs):
            number = self.break_numbers[self.taken]
            brk = self.drv.breaks[number]
            b = brk.window.end
            next_done = self.evaluator.service_end(self.t, self.here, nxt)
            start = break_start(self.t, self.break_specs, self.taken, next_done)
            if start is None:
                return
            if start > b + EPS:
                self.violate(
                    ViolationKind.BREAK_MISSED,
                    f"break {number + 1} can start at {clock(start)} at the earliest, "
                    f"{duration(start - b)} after its window closes at {clock(b)}",
                    amount=start - b,
                )
            self.taken += 1
            self.breaks.append(BreakVisit(number, served, start, start + brk.duration))
            self.t = start + brk.duration

    def serve(self, k: int, node: int) -> None:
        idx = self.idx
        order = idx.order[node]
        order_id = idx.problem.orders[order].id
        if idx.kind[node] is NodeKind.DELIVERY and self.position.get(node ^ 1, -1) > k:
            self.violate(
                ViolationKind.PRECEDENCE,
                f"{order_id} is delivered (stop {k + 1}) before it is picked up "
                f"(stop {self.position[node ^ 1] + 1})",
                order_id=order_id,
                stop_index=k,
            )
        pin = idx.pinned[node]
        if pin not in (-1, self.driver) and (
            idx.kind[node] is NodeKind.PICKUP or (node ^ 1) not in self.position
        ):
            self.violate(
                ViolationKind.WRONG_DRIVER,
                f"serves {order_id}, which only {idx.problem.drivers[pin].id} may serve",
                order_id=order_id,
                stop_index=k,
            )

        arrival, ready = self.leg(node, k)
        start = max(ready, idx.ready[node])
        late = start - idx.due[node]
        if late > EPS:
            self.violate(
                ViolationKind.TIME_WINDOW,
                f"starts {idx.describe(node)} at {clock(start)}, {duration(late)} "
                f"after the window closes at {clock(idx.due[node])}",
                order_id=order_id,
                stop_index=k,
                amount=late,
            )
        self.distance += self.dist[self.here][node]
        self.update_load(k, node, order, order_id)
        self.t = start + idx.service[node]
        self.visits.append(Visit(node, arrival, start, self.t, self.weight, self.volume))
        self.here = node

    def update_load(self, k: int, node: int, order: int, order_id: str) -> None:
        idx, cap = self.idx, self.cap
        if idx.kind[node] is NodeKind.PICKUP:
            self.on_board.add(order)
        elif order in self.on_board:
            self.on_board.discard(order)
        else:
            return  # delivery without a preceding pickup on this route: nothing to unload
        self.weight += idx.weight[node]
        self.volume += idx.volume[node]
        label = idx.describe(node)
        if self.weight > cap.weight_kg + EPS:
            self.violate(
                ViolationKind.CAPACITY_WEIGHT,
                f"carries {self.weight:g} kg after {label}, over the {cap.weight_kg:g} kg capacity",
                order_id=order_id,
                stop_index=k,
                amount=self.weight - cap.weight_kg,
            )
        if self.volume > cap.volume_m3 + EPS:
            self.violate(
                ViolationKind.CAPACITY_VOLUME,
                f"carries {self.volume:g} m3 after {label}, over the {cap.volume_m3:g} m3 capacity",
                order_id=order_id,
                stop_index=k,
                amount=self.volume - cap.volume_m3,
            )

    def finish(self) -> None:
        end = self.idx.end(self.driver)
        _, self.t = self.leg(end, len(self.route))
        self.distance += self.dist[self.here][end]
        self.here = end
        late = self.t - self.drv.shift.end
        if late > EPS:
            self.violate(
                ViolationKind.SHIFT_END,
                f"returns to the depot at {clock(self.t)}, {duration(late)} after the shift "
                f"ends at {clock(self.drv.shift.end)}",
                amount=late,
            )


class _FlexibleRun(_RouteRun):
    """A route under the flexible break policy, for a driver with breaks.

    :meth:`place` chooses the legs of the breaks before the route is walked; past the
    point where every choice fails, :meth:`fallback` chooses leg by leg.
    """

    def __init__(
        self, evaluator: RouteEvaluator, driver: int, route: Sequence[int], *, fail_fast: bool
    ) -> None:
        super().__init__(evaluator, driver, route, fail_fast=fail_fast)
        table = evaluator.tables[driver]
        assert table is not None
        self.table = table
        self.plan, self.placed = self.place()
        if fail_fast and not self.placed:
            raise _InfeasibleError

    def place(self) -> tuple[list[int], bool]:
        """Breaks taken by the end of each leg, and whether the whole route is placed.

        Leg ``g`` goes from the point after ``g`` stops to the next one. If every choice
        fails at some point, only the legs before the last point some choice reaches are
        planned.
        """
        idx, dur, table = self.idx, self.dur, self.table
        path = [idx.start(self.driver), *self.route, idx.end(self.driver)]
        last = len(path) - 1
        labels = [self.t] + [INF] * table.n
        preds: list[list[int]] = []
        for m in range(1, last + 1):
            prev, node = path[m - 1], path[m]
            if m == last:
                new, pred = advance(
                    table, labels, dur[prev][node], 0.0, 0.0, 0.0, self.drv.shift.end
                )
            else:
                new, pred = advance(
                    table,
                    labels,
                    dur[prev][node],
                    idx.ready[node],
                    idx.due[node],
                    idx.service[node],
                    None,
                )
            if min(new) == INF:
                break
            labels = new
            preds.append(pred)
        reached = len(preds)
        e = min(range(table.n, -1, -1), key=labels.__getitem__)  # ties: the most breaks
        plan = [0] * reached
        for m in range(reached, 0, -1):
            plan[m - 1] = e
            e = preds[m - 1][e]
        return plan, reached == last

    def leg(self, nxt: int, served: int) -> tuple[float, float]:
        table, b = self.table, self.taken
        e = self.plan[served] if served < len(self.plan) else self.fallback(nxt, b)
        t, travel = self.t, self.dur[self.here][nxt]
        for k, start in zip(range(b, e), table.starts(t, b, e), strict=True):
            number = self.break_numbers[k]
            brk = self.drv.breaks[number]
            close = brk.window.end
            if start > close + EPS:
                self.violate(
                    ViolationKind.BREAK_MISSED,
                    f"break {number + 1} can start at {clock(start)} at the earliest, "
                    f"{duration(start - close)} after its window closes at {clock(close)}",
                    amount=start - close,
                )
            self.breaks.append(BreakVisit(number, served, start, start + brk.duration))
        self.taken = e
        return table.arrival(t, travel, b, e), table.ready(t, travel, b, e)

    def fallback(self, nxt: int, b: int) -> int:
        """Breaks taken by the end of the leg to ``nxt`` once every choice has failed: a
        break goes on this leg only if postponing it past ``nxt`` would make it, or a
        break behind it, start too late."""
        idx, table = self.idx, self.table
        t, travel = self.t, self.dur[self.here][nxt]
        e = b
        while e < table.n:
            done = table.ready(t, travel, b, e)
            if idx.kind[nxt] is not NodeKind.END:
                done = max(done, idx.ready[nxt]) + idx.service[nxt]
            if can_postpone(self.break_specs, e, done):
                break
            e += 1
        return e
