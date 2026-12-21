"""The event loop: drivers carry out the current plan while orders arrive over time.

Each driver works through its plan stop by stop and follows the same rules as the
scheduler (:mod:`dispatchlab.feasibility.schedule`): it leaves as soon as service ends
and waits at a stop that is not ready yet. Breaks follow the problem's break policy,
decided with planned travel times:

* ``"flexible"``: each time the driver sets off, it places its remaining breaks on the
  rest of its plan as the scheduler would, from where and when it is, and takes those
  placed on the leg ahead. A break starts as early as it can on its leg: before setting
  off if its window is open, otherwise on the way (the driver pulls over) or, if the
  driver gets there first, at the next stop before service. If no placement keeps the
  plan on time, a break goes on the leg ahead only if postponing it would make it late.
* ``"earliest"``: the earliest-break policy, at the stop before setting off.

Actual travel times come from the scenario's :class:`~dispatchlab.sim.scenario.DelayModel`.

Commitment rules:

* The stop a driver is driving to, waiting at or serving is fixed; so is a break it has
  started or is waiting for, and so are the breaks it placed on the leg it is driving.
  Only the stops after it can be re-planned.
* An order that has been picked up stays on that driver until it is delivered.
* A driver whose plan runs out drives to its end depot. If it gets new work later, it
  starts from there; breaks it could have taken in full while idle, one after another,
  count as taken.

A :class:`Dispatcher` decides which orders to accept and what the remaining plan of
each driver is. It is called when orders are released (all orders released at the same
moment together) and on periodic ticks. Decisions take no simulated time.
"""

import heapq
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import IntEnum, StrEnum
from itertools import pairwise
from typing import Any, Protocol

from dispatchlab.feasibility import RouteEvaluator, break_start
from dispatchlab.feasibility.breaks import INF, Leg, fallback, place
from dispatchlab.feasibility.schedule import sorted_breaks
from dispatchlab.instance import Instance, NodeKind
from dispatchlab.models import Break, Solution
from dispatchlab.models.primitives import EPS
from dispatchlab.sim.scenario import DelayModel
from dispatchlab.solvers import build_solution


class Status(StrEnum):
    IDLE = "idle"
    """At a depot without work: before its first stop, or back at the end depot."""
    TRAVEL = "travel"
    WAIT = "wait"
    """At a stop that is not ready yet."""
    SERVE = "serve"
    BREAK = "break"
    """Waiting for or taking a break: at the stop where it last served (earliest policy),
    on the way to its next stop, or at that stop before service (flexible policy)."""


class _Kind(IntEnum):
    """Event kinds. At equal times, releases come first, then ticks, then driver events."""

    RELEASE = 0
    TICK = 1
    DRIVER = 2


@dataclass
class DriverState:
    index: int
    node: int
    """Where the driver is, or the stop it is committed to while travelling to it."""
    status: Status
    plan: list[int] = field(default_factory=list)
    """Planned stops after ``node``."""
    on_board: set[int] = field(default_factory=set)
    breaks_done: int = 0
    """Breaks started, waited for or rested, in order of window start."""
    leg_from: int = 0
    """Breaks done when the driver set off on its current leg."""
    leg_to: int = 0
    """Breaks to be done by the end of the current leg (flexible policy)."""
    departed: float = 0.0
    """When the driver set off on its current leg."""
    left: float = 0.0
    """Actual travel time still to drive on the current leg, while it is on a break."""
    pause: bool = False
    """Whether the travel event due next is a stop on the way for a break."""
    break_at: str = "stop"
    """Where the current break is: ``"stop"``, ``"road"`` or ``"arrival"``."""
    started: bool = False
    """Whether the driver has left its start depot."""
    prev: int = -1
    """The node it left, while travelling."""
    since: float = 0.0
    """When the current status began (departure time, while travelling; when it stopped
    to wait for or take a break, while on one)."""
    until: float = 0.0
    """When the current status ends, if the driver knows: service end or break end."""
    pending: bool = False
    """Whether an event for this driver is in the queue."""
    served: list[int] = field(default_factory=list)


@dataclass(frozen=True)
class Commitment:
    """Where and when a driver is next free to follow a new plan, as the dispatcher sees
    it: with planned, not actual, travel times for the leg it is driving."""

    driver: int
    node: int
    free_at: float
    idle_since: float | None
    """For a driver without work, since when; ``None`` for a driver that is busy."""
    breaks_done: int
    on_board: tuple[int, ...]
    """Orders on board once it is free, by order number."""
    plan: tuple[int, ...]


@dataclass
class Decision:
    """A dispatcher's answer. ``plans`` maps drivers to their new stops after the
    committed one; drivers left out keep their plan."""

    plans: dict[int, list[int]] = field(default_factory=dict)
    accepted: list[int] = field(default_factory=list)
    rejected: list[int] = field(default_factory=list)
    info: dict[str, Any] | None = None
    """Fields for a ``plan`` log entry; ``None`` writes none."""


class Dispatcher(Protocol):
    def decide(self, sim: "Simulator", released: Sequence[int], trigger: str) -> Decision:
        """Called with the orders just released (``trigger == "release"``) or on a
        periodic tick (``trigger == "tick"``, ``released`` empty)."""
        ...


def rested(breaks: Sequence[Break], idle_since: float, now: float) -> int:
    """How many of ``breaks`` (pending, in order of window start) a driver idle from
    ``idle_since`` to ``now`` could have taken in full, one after another, each starting
    inside its window."""
    done = idle_since
    for n, brk in enumerate(breaks):
        start = max(done, brk.window.start)
        if start > brk.window.end + EPS or start + brk.duration > now + EPS:
            return n
        done = start + brk.duration
    return len(breaks)


class Simulator:
    """Replays one scenario. Build it, then call :meth:`run` once."""

    def __init__(
        self,
        instance: Instance,
        dispatcher: Dispatcher,
        *,
        delays: DelayModel | None = None,
        seed: int = 0,
        tick: float | None = None,
    ) -> None:
        if tick is not None and tick <= 0:
            raise ValueError("the tick period must be positive")
        self.instance = instance
        self.nodes = instance.nodes
        self.evaluator = RouteEvaluator(instance)
        self.dispatcher = dispatcher
        self.delays = delays or DelayModel()
        self.seed = seed
        self.tick = tick
        self.now = 0.0
        self.log: list[dict[str, Any]] = []
        self.distance = 0.0
        problem = instance.problem
        self.breaks = [sorted(d.breaks, key=lambda b: b.window.start) for d in problem.drivers]
        self.break_specs = [sorted_breaks(d) for d in problem.drivers]
        self.tables = self.evaluator.tables
        """Per driver, the flexible break table, or ``None`` (earliest policy, or no
        breaks: the two policies agree then)."""
        self.drivers = [
            DriverState(index=k, node=self.nodes.start(k), status=Status.IDLE, since=d.shift.start)
            for k, d in enumerate(problem.drivers)
        ]
        self.accepted: set[int] = set()
        self.rejected: set[int] = set()
        self.released: set[int] = set()
        self._queue: list[tuple[float, int, int, int]] = []
        self._seq = 0
        self._ran = False

    # --- the event loop -----------------------------------------------------------

    def run(self) -> None:
        if self._ran:
            raise RuntimeError("a Simulator runs only once")
        self._ran = True
        for o, order in enumerate(self.nodes.problem.orders):
            self._push(order.release_time, _Kind.RELEASE, o)
        for drv in self.drivers:
            self._wake(drv, self.nodes.problem.drivers[drv.index].shift.start)
        if self.tick is not None:
            self._push(self.tick, _Kind.TICK, -1)
        while self._queue:
            t, kind, _, who = heapq.heappop(self._queue)
            self.now = t
            if kind == _Kind.RELEASE:
                batch = [who]
                while self._queue and self._queue[0][:2] == (t, _Kind.RELEASE):
                    batch.append(heapq.heappop(self._queue)[3])
                self._release(batch)
            elif kind == _Kind.TICK:
                self._decide([], "tick")
                if any(kind != _Kind.TICK for _, kind, _, _ in self._queue):
                    assert self.tick is not None
                    self._push(t + self.tick, _Kind.TICK, -1)
            else:
                drv = self.drivers[who]
                drv.pending = False
                self._advance(drv)
        missed = sorted(self.released - self.accepted - self.rejected)
        for o in missed:
            self._record("missed", order=self.nodes.problem.orders[o].id)
        self._check_finished()

    def _push(self, t: float, kind: _Kind, who: int) -> None:
        heapq.heappush(self._queue, (t, kind, self._seq, who))
        self._seq += 1

    def _wake(self, drv: DriverState, t: float) -> None:
        if drv.pending:
            raise RuntimeError(f"driver {drv.index} already has an event")
        drv.pending = True
        self._push(t, _Kind.DRIVER, drv.index)

    def _record(self, event: str, **fields: Any) -> None:
        self.log.append({"t": self.now, "event": event, **fields})

    # --- decisions ----------------------------------------------------------------

    def _release(self, orders: list[int]) -> None:
        for o in orders:
            self.released.add(o)
            self._record("release", order=self.nodes.problem.orders[o].id)
        self._decide(orders, "release")

    def _decide(self, released: Sequence[int], trigger: str) -> None:
        decision = self.dispatcher.decide(self, released, trigger)
        orders = self.nodes.problem.orders
        for o in decision.accepted:
            self.accepted.add(o)
        for o in decision.rejected:
            self.rejected.add(o)
            self._record("reject", order=orders[o].id)
        for k, plan in decision.plans.items():
            self._check_plan(self.drivers[k], plan)
        for k, plan in decision.plans.items():
            self.drivers[k].plan = list(plan)
        self._check_accepted()
        if decision.info is not None:
            routes = {
                self.nodes.problem.drivers[d.index].id: [self.nodes.describe(n) for n in d.plan]
                for d in self.drivers
                if d.plan
            }
            self._record("plan", trigger=trigger, **decision.info, routes=routes)
        for o in decision.accepted:
            self._record("accept", order=orders[o].id, driver=self._planned_driver(o))
        for drv in self.drivers:
            shift_start = self.nodes.problem.drivers[drv.index].shift.start
            if drv.status is Status.IDLE and drv.plan and not drv.pending:
                self._wake(drv, max(self.now, shift_start))

    def _planned_driver(self, order: int) -> str | None:
        pickup, delivery = self.nodes.pickup(order), self.nodes.delivery(order)
        for drv in self.drivers:
            if pickup in drv.plan or delivery in drv.plan or drv.node in (pickup, delivery):
                return self.nodes.problem.drivers[drv.index].id
        return None

    def _check_plan(self, drv: DriverState, plan: list[int]) -> None:
        """Refuse plans that break a commitment rule; see the module docstring."""
        idx = self.nodes
        who = idx.problem.drivers[drv.index].id
        taken = {n for d in self.drivers for n in d.served}
        taken.update(d.node for d in self.drivers if d.status is not Status.IDLE)
        carried = set(self.commitment(drv.index).on_board)
        if len(set(plan)) != len(plan):
            raise RuntimeError(f"plan for {who} repeats a stop")
        for node in plan:
            kind = idx.kind[node]
            if kind not in (NodeKind.PICKUP, NodeKind.DELIVERY):
                raise RuntimeError(f"plan for {who} contains a depot")
            if node in taken:
                raise RuntimeError(f"plan for {who} repeats {idx.describe(node)}")
            if kind is NodeKind.PICKUP:
                carried.add(idx.order[node])
            elif idx.order[node] not in carried:
                raise RuntimeError(
                    f"plan for {who} delivers {idx.describe(node)} without carrying it"
                )
            else:
                carried.discard(idx.order[node])
        if carried:
            raise RuntimeError(f"plan for {who} leaves orders on board: {sorted(carried)}")

    def _check_accepted(self) -> None:
        """Refuse a decision that leaves an accepted order out of every plan."""
        idx = self.nodes
        kept: set[int] = set()
        for drv in self.drivers:
            kept.update(idx.order[n] for n in drv.plan)
            kept.update(self.commitment(drv.index).on_board)
            if drv.status is not Status.IDLE and idx.order[drv.node] >= 0:
                kept.add(idx.order[drv.node])
        delivered = {
            idx.order[n] for d in self.drivers for n in d.served if idx.kind[n] is NodeKind.DELIVERY
        }
        if dropped := sorted(self.accepted - delivered - kept):
            names = [idx.problem.orders[o].id for o in dropped]
            raise RuntimeError(f"accepted orders left out of every plan: {names}")

    # --- driver state machine -----------------------------------------------------

    def _advance(self, drv: DriverState) -> None:
        if drv.status is Status.TRAVEL:
            self._arrive(drv)
        elif drv.status is Status.WAIT:
            self._start_service(drv)
        elif drv.status is Status.SERVE:
            self._complete(drv)
        elif drv.status is Status.BREAK:
            self._break_event(drv)
        else:
            self._ready(drv, resumed=True)

    def _ready(self, drv: DriverState, *, resumed: bool = False) -> None:
        """The driver is free at ``drv.node``: take a break or set off to the next stop.

        ``resumed`` means it was idle until now.
        """
        idx, t = self.nodes, self.now
        k = drv.index
        here = drv.node
        if drv.plan:
            nxt = drv.plan[0]
        elif drv.started and idx.kind[here] is not NodeKind.END:
            nxt = idx.end(k)
        else:
            self._go_idle(drv)
            return
        if resumed:
            self._rest(drv)
        if self.tables[k] is not None:
            self._depart(drv, here, nxt, self._leg_breaks(drv, here))
            return
        breaks = self.break_specs[k]
        if drv.breaks_done < len(breaks):
            length = breaks[drv.breaks_done][2]
            next_done = self.evaluator.service_end(t, here, nxt)
            start = break_start(t, breaks, drv.breaks_done, next_done)
            if start is not None:
                drv.breaks_done += 1
                drv.status, drv.since, drv.until = Status.BREAK, t, start + length
                drv.break_at = "stop"
                self._wake(drv, start)
                return
        self._depart(drv, here, nxt, drv.breaks_done)

    def _leg_breaks(self, drv: DriverState, here: int) -> int:
        """Breaks to be done by the end of the leg from ``here``, under the flexible policy."""
        idx, k = self.nodes, drv.index
        table = self.tables[k]
        assert table is not None
        dur = self.evaluator.dur
        path = [here, *drv.plan, idx.end(k)]
        legs: list[Leg] = [
            (dur[a][b], idx.ready[b], idx.due[b], idx.service[b]) for a, b in pairwise(path)
        ]
        labels = [INF] * (table.n + 1)
        labels[drv.breaks_done] = self.now
        shift_end = idx.problem.drivers[k].shift.end
        if plan := place(table, labels, legs, shift_end):
            return plan[0]
        return fallback(table, self.now, drv.breaks_done, legs[0], to_end=len(legs) == 1)

    def _depart(self, drv: DriverState, here: int, nxt: int, leg_to: int) -> None:
        t = self.now
        if drv.plan:
            drv.plan.pop(0)
        planned = self.instance.matrix.duration[here, nxt]
        travel = self.delays.travel_time(float(planned), self.seed, here, nxt)
        leg = float(self.instance.matrix.distance[here, nxt])
        self.distance += leg
        drv.status, drv.prev, drv.node, drv.since = Status.TRAVEL, here, nxt, t
        drv.departed, drv.leg_from, drv.leg_to, drv.left = t, drv.breaks_done, leg_to, travel
        drv.started = True
        self._record("depart", driver=self._id(drv), **self._where(nxt), distance=leg)
        self._drive(drv)

    def _drive(self, drv: DriverState) -> None:
        """Drive on from now: to the next break placed on this leg, if it starts on the
        way, or else to the end of the leg."""
        drv.status = Status.TRAVEL
        if drv.breaks_done < drv.leg_to:
            start = max(self.now, self.break_specs[drv.index][drv.breaks_done][0])
            if drv.left > start - self.now:
                drv.left -= start - self.now
                drv.pause = True
                self._wake(drv, start)
                return
        self._wake(drv, self.now + drv.left)
        drv.left = 0.0

    def _take_break(self, drv: DriverState, where: str) -> None:
        """Start, or wait for, the next break placed on the current leg."""
        _, _, length = self.break_specs[drv.index][drv.breaks_done]
        start = max(self.now, self.break_specs[drv.index][drv.breaks_done][0])
        drv.breaks_done += 1
        drv.status, drv.since, drv.until = Status.BREAK, self.now, start + length
        drv.break_at = where
        self._wake(drv, start)

    def _rest(self, drv: DriverState) -> None:
        """Count breaks the driver could have taken while idle as taken."""
        pending = self.breaks[drv.index][drv.breaks_done :]
        for _ in range(rested(pending, drv.since, self.now)):
            drv.breaks_done += 1
            self._record("rest", driver=self._id(drv), since=drv.since)

    def _go_idle(self, drv: DriverState) -> None:
        if drv.status is not Status.IDLE:
            drv.status, drv.since = Status.IDLE, self.now

    def _break_event(self, drv: DriverState) -> None:
        if self.now < drv.until:  # the break starts now
            window = self.breaks[drv.index][drv.breaks_done - 1].window
            late = max(0.0, self.now - window.end)
            self._record(
                "break",
                driver=self._id(drv),
                at=drv.break_at,
                since=drv.since,
                end=drv.until,
                late=late,
            )
            self._wake(drv, drv.until)
        elif drv.break_at == "road":  # the break is over
            self._drive(drv)
        elif drv.break_at == "arrival":
            self._settle(drv)
        else:
            self._ready(drv)

    def _arrive(self, drv: DriverState) -> None:
        if drv.pause:  # pull over for a break
            drv.pause = False
            self._take_break(drv, "road")
            return
        if self.nodes.kind[drv.node] is not NodeKind.END:
            self._record("arrive", driver=self._id(drv), **self._where(drv.node))
        self._settle(drv)

    def _settle(self, drv: DriverState) -> None:
        """At the end of a leg: take the breaks placed on it that are left, then wait for
        the stop to be ready, or check in at the end depot."""
        if drv.breaks_done < drv.leg_to:
            self._take_break(drv, "arrival")
            return
        idx, node = self.nodes, drv.node
        if idx.kind[node] is NodeKind.END:
            shift_end = idx.problem.drivers[drv.index].shift.end
            self._record(
                "arrive",
                driver=self._id(drv),
                **self._where(node),
                overtime=max(0.0, self.now - shift_end),
            )
            drv.status, drv.since = Status.IDLE, self.now
            if drv.plan:
                self._ready(drv)
            return
        start = max(self.now, idx.ready[node])
        drv.status, drv.since = Status.WAIT, self.now
        self._wake(drv, start)

    def _start_service(self, drv: DriverState) -> None:
        node = drv.node
        late = max(0.0, self.now - self.nodes.due[node])
        self._record("start", driver=self._id(drv), **self._where(node), late=late)
        drv.status, drv.since = Status.SERVE, self.now
        drv.until = self.now + self.nodes.service[node]
        self._wake(drv, drv.until)

    def _complete(self, drv: DriverState) -> None:
        idx, node = self.nodes, drv.node
        if idx.kind[node] is NodeKind.PICKUP:
            drv.on_board.add(idx.order[node])
        else:
            drv.on_board.discard(idx.order[node])
        drv.served.append(node)
        self._record("complete", driver=self._id(drv), **self._where(node))
        self._ready(drv)

    def _id(self, drv: DriverState) -> str:
        return self.nodes.problem.drivers[drv.index].id

    def _where(self, node: int) -> dict[str, str]:
        kind = self.nodes.kind[node]
        if kind is NodeKind.END:
            return {"stop": "end depot"}
        stop = self.nodes.stop_for(node)
        return {"order": stop.order_id, "stop": stop.kind.value}

    def _check_finished(self) -> None:
        for drv in self.drivers:
            if drv.plan or drv.on_board:
                raise RuntimeError(f"{self._id(drv)} ended with work left")

    # --- views for dispatchers and reports ----------------------------------------

    def commitment(self, k: int) -> Commitment:
        """Where and when driver ``k`` is next free; see :class:`Commitment`."""
        drv, idx = self.drivers[k], self.nodes
        node, on_board = drv.node, set(drv.on_board)
        idle_since = None
        status = drv.status
        if status is Status.IDLE:
            shift_start = idx.problem.drivers[k].shift.start
            free = max(self.now, shift_start)
            idle_since = max(drv.since, shift_start)
        elif status is Status.BREAK and drv.break_at == "stop":
            free = drv.until
        elif status in (Status.TRAVEL, Status.BREAK) and idx.kind[node] is NodeKind.END:
            free = idle_since = self._planned_arrival(drv)
        else:
            if status in (Status.TRAVEL, Status.BREAK):
                start = max(self._planned_arrival(drv), idx.ready[node])
            elif status is Status.WAIT:
                start = max(self.now, idx.ready[node])
            else:
                start = drv.since
            free = start + idx.service[node]
            if idx.kind[node] is NodeKind.PICKUP:
                on_board.add(idx.order[node])
            else:
                on_board.discard(idx.order[node])
        return Commitment(
            driver=k,
            node=node,
            free_at=free,
            idle_since=idle_since,
            breaks_done=max(drv.breaks_done, drv.leg_to),
            on_board=tuple(sorted(on_board)),
            plan=tuple(drv.plan),
        )

    def _planned_arrival(self, drv: DriverState) -> float:
        """When the driver is ready for service at the end of its current leg, with the
        planned travel time and the breaks placed on the leg; no earlier than it can be,
        given the breaks it still has to take there."""
        planned = float(self.instance.matrix.duration[drv.prev, drv.node])
        table = self.tables[drv.index]
        if table is None or drv.leg_to == drv.leg_from:
            return max(self.now, drv.departed + planned)
        expected = table.ready(drv.departed, planned, drv.leg_from, drv.leg_to)
        specs = self.break_specs[drv.index]
        pending = sum(specs[b][2] for b in range(drv.breaks_done, drv.leg_to))
        free = drv.until if drv.status is Status.BREAK else self.now
        return max(expected, free + pending)

    def executed(self) -> Solution:
        """The stops actually served, as a solution; unserved orders are unassigned."""
        idx = self.nodes
        routes = [d.served for d in self.drivers]
        served = {idx.order[n] for route in routes for n in route}
        return build_solution(self.instance, routes, set(range(idx.n_orders)) - served)


class FixedPlan:
    """Carry out one plan without re-planning: a dispatcher for tests and what-if runs.

    At the first decision every order of ``plan`` is accepted and the routes are given to
    the drivers; orders not in the plan are rejected when released.
    """

    def __init__(self, plan: Solution) -> None:
        self.plan = plan
        self._given = False

    def decide(self, sim: Simulator, released: Sequence[int], trigger: str) -> Decision:
        idx = sim.nodes
        in_plan = {idx.order_pos[o] for o in self.plan.assigned_order_ids()}
        decision = Decision(rejected=[o for o in released if o not in in_plan])
        if not self._given:
            self._given = True
            decision.accepted = sorted(in_plan)
            for route in self.plan.routes:
                decision.plans[idx.driver_pos[route.driver_id]] = [
                    idx.node_for(s) for s in route.stops
                ]
            decision.info = {"solver": "fixed"}
        return decision
