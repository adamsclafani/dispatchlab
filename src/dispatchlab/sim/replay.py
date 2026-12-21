"""A simulated day rebuilt from its event log, for replay: where each driver is, what it
plans to do next and what has happened to each order, at any time of the day.

Only the log and the problem's locations are used, so a day can be replayed without
rerunning it. Drivers move in a straight line at constant speed over each stretch of
driving; the log gives when each leg starts and ends and when the driver stopped on
the way:

* depart, break, arrive: a break on the road (``"at": "road"``). The driver pulls over
  when the break starts and drives on when it ends; the leg's driving time is the time
  between departure and arrival without its breaks.
* arrive, break, start: a break at the stop, before service.
* complete, break, depart: a break at the stop before setting off (earliest policy).
* depart, break, arrive at the end depot, with ``"at": "arrival"``: a break taken at the
  depot. The driver got there at the break's ``since``; ``arrive`` records check-in
  once the break is over.

Logs written before break events had ``at`` and ``since`` replay too: a break during a
leg counts as on the road, except breaks that end right as the driver checks in at the
end depot, which count as taken there from their start.
"""

from bisect import bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from dispatchlab.models import Problem
from dispatchlab.models.primitives import EPS

Point = tuple[float, float]
"""A location's coordinates: ``(lat, lon)``, or ``(x, y)`` on a plane."""

DriverStatus = Literal["idle", "driving", "waiting", "serving", "break"]
StopStatus = Literal["hidden", "open", "planned", "next", "done", "rejected", "missed"]
"""What has happened to a stop: not released yet; released but in no plan; planned for
a driver; the stop a driver is driving to, waiting at or serving; served; rejected;
missed (never fitted)."""

Event = Mapping[str, Any]

_DRIVER_EVENTS = {"depart", "arrive", "start", "complete", "break", "rest"}


@dataclass(frozen=True)
class Place:
    label: str
    """``o004 pickup``, ``d01 start depot`` or ``d01 end depot``."""
    point: Point


@dataclass(frozen=True)
class Keyframe:
    """A driver at time ``t``. Between two keyframes the driver moves in a straight
    line at constant speed; it stands still when both are at the same point."""

    t: float
    point: Point
    status: DriverStatus
    """From ``t`` until the next keyframe."""
    place: int
    """The place the driver is at or, while driving or on a break on the road, is
    driving to."""


@dataclass(frozen=True)
class StopState:
    t: float
    status: StopStatus
    driver: str | None
    """The driver it is planned for, committed to or served by."""


@dataclass
class DriverTrack:
    id: str
    start: int
    """Its start depot, as a place."""
    end: int
    """Its end depot, as a place."""
    keyframes: list[Keyframe] = field(default_factory=list)
    plans: list[tuple[float, tuple[int, ...]]] = field(default_factory=list)
    """From each time on, the stops planned after the one it is committed to."""

    def at(self, t: float) -> Keyframe:
        """Where the driver is at ``t`` and what it is doing."""
        frames = self.keyframes
        i = max(0, bisect_right([f.t for f in frames], t) - 1)
        frame = frames[i]
        if i + 1 < len(frames) and frames[i + 1].t > frame.t and t > frame.t:
            nxt = frames[i + 1]
            s = min(1.0, (t - frame.t) / (nxt.t - frame.t))
            return Keyframe(t, _lerp(frame.point, nxt.point, s), frame.status, frame.place)
        return Keyframe(t, frame.point, frame.status, frame.place)

    def plan_at(self, t: float) -> tuple[int, ...]:
        i = bisect_right([p[0] for p in self.plans], t) - 1
        return self.plans[i][1] if i >= 0 else ()


@dataclass(frozen=True)
class DecisionPoint:
    """A ``plan`` event, with the orders accepted and rejected at the same decision."""

    t: float
    trigger: str
    info: dict[str, Any]
    """The ``plan`` event's other fields: solver, iterations, orders, ..."""
    accepted: tuple[str, ...]
    rejected: tuple[str, ...]


@dataclass(frozen=True)
class OrderEvent:
    t: float
    event: Literal["release", "accept", "reject", "missed"]
    order: str
    driver: str | None = None


@dataclass
class Replay:
    start: float
    """The time of the first event."""
    end: float
    """The time of the last event."""
    places: list[Place]
    """Each order's pickup and delivery (order ``o`` at ``2 o`` and ``2 o + 1``), then
    each driver's start and end depots."""
    drivers: list[DriverTrack]
    stops: list[list[StopState]]
    """For each pickup and delivery, by place, its states from the start on."""
    decisions: list[DecisionPoint]
    events: list[OrderEvent]

    def stop_at(self, place: int, t: float) -> StopState:
        states = self.stops[place]
        return states[max(0, bisect_right([s.t for s in states], t) - 1)]


def build_replay(problem: Problem, log: Sequence[Event]) -> Replay:
    """Rebuild the day ``log`` records (as written by the simulator, or read back with
    :func:`dispatchlab.sim.read_log`) on ``problem``.

    Raises ``ValueError`` for a log that does not belong to the problem or is not in
    time order.
    """
    return _Builder(problem, log).build()


def _lerp(a: Point, b: Point, s: float) -> Point:
    return (a[0] + (b[0] - a[0]) * s, a[1] + (b[1] - a[1]) * s)


class _Builder:
    def __init__(self, problem: Problem, log: Sequence[Event]) -> None:
        if not log:
            raise ValueError("the log is empty")
        self.problem = problem
        self.log = log
        self.places: list[Place] = []
        self.stop_index: dict[tuple[str, str], int] = {}
        for order in problem.orders:
            for kind, loc in (("pickup", order.pickup), ("delivery", order.delivery)):
                self.stop_index[order.id, kind] = len(self.places)
                self.places.append(Place(f"{order.id} {kind}", loc.coords()))
        self.drivers: dict[str, DriverTrack] = {}
        for d in problem.drivers:
            start = len(self.places)
            self.places.append(Place(f"{d.id} start depot", d.start_location.coords()))
            self.places.append(Place(f"{d.id} end depot", d.return_location.coords()))
            self.drivers[d.id] = DriverTrack(d.id, start, start + 1)
        self.start = float(log[0]["t"])
        self.end = float(log[-1]["t"])
        self.decisions: list[DecisionPoint] = []
        self.events: list[OrderEvent] = []
        self.stops: list[list[StopState]] = []
        self.current: dict[str, tuple[int, ...]] = {}
        self.rejected: list[str] = []
        """Orders rejected since the last decision."""

    def build(self) -> Replay:
        self._check_times()
        stops = self._plans_and_stops()
        by_driver: dict[str, list[Event]] = {d: [] for d in self.drivers}
        for e in self.log:
            if e["event"] in _DRIVER_EVENTS:
                by_driver[self._driver(e)].append(e)
        for d, track in self.drivers.items():
            self._track(track, by_driver[d])
        return Replay(
            start=self.start,
            end=self.end,
            places=self.places,
            drivers=list(self.drivers.values()),
            stops=stops,
            decisions=self.decisions,
            events=self.events,
        )

    def _check_times(self) -> None:
        last = self.start
        for n, e in enumerate(self.log, start=1):
            if "t" not in e or "event" not in e:
                raise ValueError(f"log line {n} has no time or event")
            if e["t"] < last:
                raise ValueError(f"log line {n} goes back in time")
            last = e["t"]

    def _driver(self, e: Event) -> str:
        d = e.get("driver")
        if d not in self.drivers:
            raise ValueError(f"the log mentions a driver the problem does not have: {d!r}")
        return str(d)

    def _stop(self, order: Any, kind: Any) -> int:
        try:
            return self.stop_index[order, kind]
        except KeyError:
            raise ValueError(
                f"the log mentions a stop the problem does not have: {order} {kind}"
            ) from None

    def _label(self, label: str) -> int:
        order, _, kind = label.rpartition(" ")
        return self._stop(order, kind)

    def _target(self, e: Event) -> int:
        """The place a driver event is about."""
        if e["stop"] == "end depot":
            return self.drivers[self._driver(e)].end
        return self._stop(e.get("order"), e["stop"])

    # --- plans, stops and decisions, in log order -----------------------------------

    def _plans_and_stops(self) -> list[list[StopState]]:
        self.stops = [[StopState(self.start, "hidden", None)] for _ in self.stop_index]
        self.current = dict.fromkeys(self.drivers, ())
        for track in self.drivers.values():
            track.plans.append((self.start, ()))
        self.rejected = []
        handlers = {
            "release": self._on_release,
            "reject": self._on_reject,
            "missed": self._on_missed,
            "accept": self._on_accept,
            "plan": self._on_plan,
            "depart": self._on_depart,
            "complete": self._on_complete,
        }
        for e in self.log:
            if handler := handlers.get(e["event"]):
                handler(float(e["t"]), e)
        return self.stops

    def _mark(self, place: int, t: float, status: StopStatus, driver: str | None = None) -> None:
        states = self.stops[place]
        if (states[-1].status, states[-1].driver) == (status, driver):
            return
        state = StopState(t, status, driver)
        if states[-1].t == t:
            states[-1] = state
        else:
            states.append(state)

    def _mark_order(self, order: str, t: float, status: StopStatus) -> None:
        for kind in ("pickup", "delivery"):
            self._mark(self._stop(order, kind), t, status)

    def _set_plan(self, d: str, t: float, plan: tuple[int, ...]) -> None:
        if plan == self.current[d]:
            return
        self.current[d] = plan
        plans = self.drivers[d].plans
        if plans[-1][0] == t:
            plans[-1] = (t, plan)
        else:
            plans.append((t, plan))

    def _on_release(self, t: float, e: Event) -> None:
        self.events.append(OrderEvent(t, "release", e["order"]))
        self._mark_order(e["order"], t, "open")

    def _on_reject(self, t: float, e: Event) -> None:
        self.events.append(OrderEvent(t, "reject", e["order"]))
        self.rejected.append(e["order"])
        self._mark_order(e["order"], t, "rejected")

    def _on_missed(self, t: float, e: Event) -> None:
        self.events.append(OrderEvent(t, "missed", e["order"]))
        self._mark_order(e["order"], t, "missed")

    def _on_accept(self, t: float, e: Event) -> None:
        self._stop(e["order"], "pickup")
        self.events.append(OrderEvent(t, "accept", e["order"], e.get("driver")))
        if self.decisions and (last := self.decisions[-1]).t == t:
            accepted = (*last.accepted, e["order"])
            self.decisions[-1] = DecisionPoint(t, last.trigger, last.info, accepted, last.rejected)

    def _on_plan(self, t: float, e: Event) -> None:
        routes: dict[str, list[str]] = e.get("routes", {})
        if unknown := sorted(set(routes) - set(self.drivers)):
            raise ValueError(f"a plan mentions drivers the problem does not have: {unknown}")
        planned: dict[int, str] = {}
        for d in self.drivers:
            plan = tuple(self._label(label) for label in routes.get(d, []))
            self._set_plan(d, t, plan)
            planned.update(dict.fromkeys(plan, d))
        for p, states in enumerate(self.stops):
            if states[-1].status in ("open", "planned"):
                if p in planned:
                    self._mark(p, t, "planned", planned[p])
                else:
                    self._mark(p, t, "open")
        info = {k: v for k, v in e.items() if k not in ("t", "event", "trigger", "routes")}
        trigger = str(e.get("trigger", ""))
        self.decisions.append(DecisionPoint(t, trigger, info, (), tuple(self.rejected)))
        self.rejected.clear()

    def _on_depart(self, t: float, e: Event) -> None:
        d, target = self._driver(e), self._target(e)
        if target < len(self.stops):
            plan = self.current[d]
            if target in plan:  # always its first stop in a log from the engine
                self._set_plan(d, t, plan[plan.index(target) + 1 :])
            self._mark(target, t, "next", d)

    def _on_complete(self, t: float, e: Event) -> None:
        self._mark(self._target(e), t, "done", self._driver(e))

    # --- driver movements -----------------------------------------------------------

    def _track(self, track: DriverTrack, events: list[Event]) -> None:
        frames = track.keyframes
        here = track.start

        def add(t: float, point: Point, status: DriverStatus, place: int) -> None:
            frames.append(Keyframe(t, point, status, place))

        add(self.start, self.places[here].point, "idle", here)
        i = 0
        while i < len(events):
            e = events[i]
            event, t = e["event"], float(e["t"])
            point = self.places[here].point
            if event == "depart":
                i = self._leg(track, events, i, here)
                here = frames[-1].place
                continue
            if event == "arrive":
                raise ValueError(f"{track.id} arrives without departing (log time {t})")
            if event == "break":
                add(t, point, "break", here)
                add(float(e["end"]), point, "waiting", here)
            elif event == "start":
                add(t, point, "serving", here)
            elif event == "complete":
                add(t, point, "waiting", here)
            i += 1

    def _leg(self, track: DriverTrack, events: list[Event], i: int, here: int) -> int:
        """Add the keyframes of the leg that starts with ``events[i]``, a departure;
        return the index of the first event after its arrival."""
        depart = events[i]
        t0 = float(depart["t"])
        target = self._target(depart)
        j = i + 1
        while j < len(events) and events[j]["event"] == "break":
            j += 1
        if j == len(events) or events[j]["event"] != "arrive":
            raise ValueError(f"{track.id} departs at {t0} and does not arrive")
        arrive = events[j]
        if self._target(arrive) != target:
            raise ValueError(f"{track.id} departs for one stop and arrives at another")
        breaks = events[i + 1 : j]
        at_end = target == track.end
        on_arrival = self._on_arrival(breaks, float(arrive["t"])) if at_end else 0
        road = breaks[: len(breaks) - on_arrival]
        if on_arrival:
            first = breaks[len(road)]
            arrived = float(first.get("since", first["t"]))
        else:
            arrived = float(arrive["t"])

        a, b = self.places[here].point, self.places[target].point
        moving = arrived - t0 - sum(float(x["end"]) - float(x["t"]) for x in road)
        frames = track.keyframes
        frames.append(Keyframe(t0, a, "driving", target))
        driven, last = 0.0, t0
        for x in road:
            driven += float(x["t"]) - last
            point = _lerp(a, b, min(1.0, driven / moving)) if moving > EPS else b
            frames.append(Keyframe(float(x["t"]), point, "break", target))
            last = float(x["end"])
            frames.append(Keyframe(last, point, "driving", target))
        frames.append(Keyframe(arrived, b, "waiting", target))
        for x in breaks[len(road) :]:
            frames.append(Keyframe(float(x["t"]), b, "break", target))
            frames.append(Keyframe(float(x["end"]), b, "waiting", target))
        if at_end:
            frames.append(Keyframe(float(arrive["t"]), b, "idle", target))
        return j + 1

    @staticmethod
    def _on_arrival(breaks: Sequence[Event], check_in: float) -> int:
        """How many of the last ``breaks`` of a leg to the end depot the driver took
        there."""
        if any("at" in x for x in breaks):
            return sum(x.get("at") == "arrival" for x in breaks)
        # An older log: breaks that run up to check-in, one after another.
        n, end = 0, check_in
        for x in reversed(breaks):
            if abs(float(x["end"]) - end) > EPS:
                break
            n, end = n + 1, float(x["t"])
        return n
