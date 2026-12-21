"""The residual problem: the work still open, as an ordinary :class:`Problem`.

Each driver starts where it is next free (see :class:`~dispatchlab.sim.engine.Commitment`)
at the time it is free, with the breaks it has not taken yet. Orders that are on board
are kept on their driver by a *stand-in pickup*: a pickup at the driver's start, due
exactly at its start time, with no service time, pinned to that driver
(``Order.driver_id``). Every solver therefore treats them as already loaded. Orders not
picked up yet keep their original data, so with nothing done yet the residual problem
is the original one.

Solvers count an empty route as free, which is right for a driver still at its start
depot but not for one that is out: it still has to drive home. Such a driver gets an
*anchor*, a pinned order of zero size picked up and delivered at its start at its start
time. Its route is then never empty, and the trip home is always counted.

Breaks the driver could have taken in full while idle, one after another, count as
taken, and so do the breaks it placed on the leg it is driving (flexible policy). The
residual driver owes the others. Their windows are moved to open no earlier than the
residual route starts, and a window that has closed is moved to open and close then:
the break is overdue, and starts at once (late). Under the earliest-break policy the
engine takes a break whose window has started as soon as the driver is free; a driver
with stand-ins or an anchor takes it before the residual route starts, so that those
come first, and for other drivers the moved window makes the scheduler take it at the
route's start, with the same result. Under the flexible policy such a break may still
go on any leg. A break that the ones before it push past its window end gets its window
end moved to when it starts, so the residual driver stays valid.

Delays can make the current plan miss windows. The orders in it are accepted, so they
must still be served: their deadlines (and the shift end, and break windows) are
relaxed to what the current plan achieves. Solvers may then improve the plan but never
make an accepted stop later than it already is.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from dispatchlab.feasibility import BreakVisit, RouteEvaluator, ViolationKind
from dispatchlab.instance import Instance
from dispatchlab.matrix import SubsetProvider
from dispatchlab.models import (
    Break,
    Driver,
    Order,
    Problem,
    Route,
    Solution,
    Stop,
    StopKind,
    TimeWindow,
)
from dispatchlab.models.primitives import EPS
from dispatchlab.sim.engine import Commitment, rested

MAX_RELAX_ROUNDS = 20


@dataclass
class _DriverStart:
    start: float
    breaks: list[Break]
    shift_end: float


@dataclass
class Residual:
    """A residual problem, the current plan in its terms, and the way back."""

    instance: Instance
    """Drivers are numbered as in the original problem."""
    orders: list[int]
    """Original order number of each residual order."""
    standins: frozenset[int]
    """Original orders whose residual pickup is a stand-in."""
    anchors: frozenset[str]
    """IDs of the anchor orders, which are not real orders."""
    plan: Solution
    """The current plan, feasible in :attr:`instance`; new orders unassigned."""
    relaxed: int
    """How many deadlines, shift ends and break windows were relaxed."""

    def to_plans(self, original: Instance, solution: Solution) -> dict[int, list[int]]:
        """Each driver's stops after its committed one, as original nodes."""
        idx = original.nodes
        plans: dict[int, list[int]] = {k: [] for k in range(idx.n_drivers)}
        for route in solution.routes:
            real = [s for s in route.stops if s.order_id not in self.anchors]
            plans[idx.driver_pos[route.driver_id]] = [
                idx.node_for(stop)
                for stop in real
                if not (
                    stop.kind is StopKind.PICKUP and idx.order_pos[stop.order_id] in self.standins
                )
            ]
        return plans

    def original_orders(self, residual_orders: Iterable[str]) -> list[int]:
        """Original order numbers for residual order IDs (the same IDs); anchors are left
        out."""
        idx = self.instance.nodes
        return sorted(
            self.orders[idx.order_pos[o]] for o in residual_orders if o not in self.anchors
        )


def build_residual(
    original: Instance, commitments: Sequence[Commitment], extra: Iterable[int] = ()
) -> Residual:
    """The residual problem for ``commitments`` (one per driver, in driver order).

    It holds the orders on board or in a plan, plus the ``extra`` orders (new or waiting
    ones), which start out unassigned in :attr:`Residual.plan`.
    """
    return _Builder(original, commitments, extra).build()


class _Builder:
    def __init__(
        self, original: Instance, commitments: Sequence[Commitment], extra: Iterable[int]
    ) -> None:
        self.original = original
        self.idx = original.nodes
        self.commitments = commitments
        self.provider = SubsetProvider(self.idx.locations, original.matrix)
        self.anchored = [self._is_out(c) for c in commitments]
        self.starts = [self._start(c) for c in commitments]
        self.carrier = {o: c.driver for c in commitments for o in c.on_board}
        planned = {self.idx.order[n] for c in commitments for n in c.plan}
        self.orders = sorted(set(self.carrier) | planned | set(extra))
        self.unplanned = set(extra) - planned - set(self.carrier)
        self.due: dict[tuple[int, StopKind], float] = {}
        taken = {o.id for o in self.idx.problem.orders}
        self.anchor_ids: dict[int, str] = {}
        for c in commitments:
            if self.anchored[c.driver]:
                name = f"anchor:{self.idx.problem.drivers[c.driver].id}"
                while name in taken:
                    name += "'"
                self.anchor_ids[c.driver] = name

    def _is_out(self, c: Commitment) -> bool:
        """Whether the driver has left its start depot and is not at its end depot."""
        home = self.idx.problem.drivers[c.driver].return_location
        return c.node != self.idx.start(c.driver) and self.idx.locations[c.node] != home

    def _start(self, c: Commitment) -> _DriverStart:
        drv = self.idx.problem.drivers[c.driver]
        pending = sorted(drv.breaks, key=lambda b: b.window.start)[c.breaks_done :]
        s = c.free_at
        if c.idle_since is not None:
            del pending[: rested(pending, c.idle_since, s)]
        earliest = self.idx.problem.break_policy == "earliest"
        if earliest and (c.on_board or self.anchored[c.driver]):  # stand-ins come first
            while pending and pending[0].window.start <= s:
                s += pending.pop(0).duration
        # Moving windows to start (and, if closed, end) at the new shift start keeps them
        # inside the shift; under the earliest policy it also keeps taking a break whose
        # window has started at once, late if the window has closed. Breaks are taken one after
        # another, so one that those before it push past its window end is late too: its
        # window end moves to when it starts. Like the moves above, this describes the
        # driver's state and is not counted as relaxing the plan.
        moved: list[Break] = []
        done = s
        for b in pending:
            opens = max(s, b.window.start)
            closes = max(opens, b.window.end)
            start = max(done, opens)
            if start > closes + EPS:
                closes = start
            if (opens, closes) == (b.window.start, b.window.end):
                moved.append(b)
            else:
                moved.append(Break(window=TimeWindow(start=opens, end=closes), duration=b.duration))
            done = start + b.duration
        shift_end = max(drv.shift.end, s, *(b.window.end for b in moved))
        return _DriverStart(s, moved, shift_end)

    def _driver(self, k: int) -> Driver:
        drv = self.idx.problem.drivers[k]
        start, c = self.starts[k], self.commitments[k]
        same = (
            c.node == self.idx.start(k)
            and start.start == drv.shift.start
            and start.shift_end == drv.shift.end
            and tuple(start.breaks) == tuple(sorted(drv.breaks, key=lambda b: b.window.start))
        )
        if same:
            return drv
        return Driver(
            id=drv.id,
            vehicle_id=drv.vehicle_id,
            start_location=self.idx.locations[c.node],
            end_location=drv.return_location,
            shift=TimeWindow(start=start.start, end=start.shift_end),
            breaks=tuple(start.breaks),
        )

    def _order(self, o: int) -> Order:
        order = self.idx.problem.orders[o]
        update: dict[str, object] = {}
        pickup_end = self.due.get((o, StopKind.PICKUP))
        delivery_end = self.due.get((o, StopKind.DELIVERY), order.delivery_window.end)
        if o in self.carrier:
            k = self.carrier[o]
            s = self.starts[k].start
            update = {
                "pickup": self.idx.locations[self.commitments[k].node],
                "pickup_window": {"start": s, "end": s},
                "pickup_service_time": 0.0,
                "release_time": 0.0,
                "driver_id": self.idx.problem.drivers[k].id,
            }
            delivery_end = max(delivery_end, s)
        elif pickup_end is not None:
            update["pickup_window"] = {"start": order.pickup_window.start, "end": pickup_end}
        if delivery_end != order.delivery_window.end:
            update["delivery_window"] = {
                "start": order.delivery_window.start,
                "end": delivery_end,
            }
        if not update:
            return order
        return Order.model_validate({**order.model_dump(), **update})

    def _anchor(self, k: int) -> Order:
        where = self.idx.locations[self.commitments[k].node]
        s = self.starts[k].start
        window = TimeWindow(start=s, end=s)
        return Order(
            id=self.anchor_ids[k],
            pickup=where,
            delivery=where,
            pickup_window=window,
            delivery_window=window,
            driver_id=self.idx.problem.drivers[k].id,
        )

    def _instance(self) -> Instance:
        anchors = [self._anchor(k) for k in sorted(self.anchor_ids)]
        problem = Problem(
            name=self.idx.problem.name,
            orders=(*(self._order(o) for o in self.orders), *anchors),
            vehicles=self.idx.problem.vehicles,
            drivers=tuple(self._driver(k) for k in range(self.idx.n_drivers)),
            break_policy=self.idx.problem.break_policy,
        )
        return Instance.build(problem, self.provider)

    def _plan(self) -> Solution:
        problem = self.idx.problem
        routes = []
        for c in self.commitments:
            standins = [
                Stop(order_id=problem.orders[o].id, kind=StopKind.PICKUP) for o in c.on_board
            ]
            stops = [*standins, *(self.idx.stop_for(n) for n in c.plan)]
            if c.driver in self.anchor_ids:
                name = self.anchor_ids[c.driver]
                anchor = [Stop(order_id=name, kind=kind) for kind in StopKind]
                stops = [*anchor, *stops]
            if stops:
                routes.append(Route(driver_id=problem.drivers[c.driver].id, stops=tuple(stops)))
        unassigned = tuple(problem.orders[o].id for o in self.orders if o in self.unplanned)
        return Solution(routes=tuple(routes), unassigned=unassigned)

    def build(self) -> Residual:
        plan = self._plan()
        relaxed = 0
        for round_ in range(MAX_RELAX_ROUNDS):
            instance = self._instance()
            changes = self._relax(instance, plan, generous=round_ >= MAX_RELAX_ROUNDS // 2)
            if not changes:
                return Residual(
                    instance=instance,
                    orders=self.orders,
                    standins=frozenset(self.carrier),
                    anchors=frozenset(self.anchor_ids.values()),
                    plan=plan,
                    relaxed=relaxed,
                )
            relaxed += changes
        raise RuntimeError("could not make the current plan feasible by relaxing it")

    def _relax(self, instance: Instance, plan: Solution, *, generous: bool) -> int:
        """Relax what the current plan violates; return the number of changes.

        Moving a break's window end can change when the lookahead takes it, so this runs
        until nothing is violated. In the later rounds (``generous``), a missed break may
        be postponed up to the shift end, which always ends the loop.
        """
        idx = instance.nodes
        evaluator = RouteEvaluator(instance)
        changes = 0
        for route in plan.routes:
            k = idx.driver_pos[route.driver_id]
            schedule = evaluator.evaluate(k, [idx.node_for(s) for s in route.stops])
            start = self.starts[k]
            for v in schedule.violations:
                changes += 1
                if v.kind is ViolationKind.TIME_WINDOW:
                    assert v.stop_index is not None
                    stop = route.stops[v.stop_index]
                    o = self.orders[idx.order_pos[stop.order_id]]
                    self.due[o, stop.kind] = schedule.visits[v.stop_index].start
                elif v.kind is ViolationKind.SHIFT_END:
                    start.shift_end = schedule.end_arrival
                elif v.kind is ViolationKind.BREAK_MISSED:
                    breaks = instance.problem.drivers[k].breaks
                    self._relax_breaks(start, breaks, schedule.breaks, generous=generous)
                else:  # pragma: no cover - loads, order and pins are never changed
                    raise RuntimeError(f"current plan is infeasible: {v.message}")
        return changes

    @staticmethod
    def _relax_breaks(
        start: _DriverStart,
        breaks: Sequence[Break],
        taken: Sequence[BreakVisit],
        *,
        generous: bool,
    ) -> None:
        """Move the window end of each missed break to when the plan takes it."""
        for visit in taken:
            brk = breaks[visit.break_index]  # numbered as in the residual driver
            if visit.start > brk.window.end + EPS:
                end = start.shift_end if generous else visit.start
                start.shift_end = max(start.shift_end, end)
                window = TimeWindow(start=brk.window.start, end=end)
                start.breaks[start.breaks.index(brk)] = Break(window=window, duration=brk.duration)
