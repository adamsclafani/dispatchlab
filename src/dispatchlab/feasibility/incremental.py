"""Fast what-if feasibility checks for changes to a feasible route.

:class:`RouteState` caches the schedule of one feasible route: the departure time,
breaks taken, load and distance after every stop, and the latest arrival at every stop
that keeps the rest of the route on time. A change is described as a *splice*: keep the
path up to position ``i``, visit some new nodes, then continue with the original path
from position ``k``. Checking a splice costs time proportional to the new nodes only:

* the prefix is read from the cache;
* the new nodes are simulated with the same rules as :mod:`dispatchlab.feasibility.schedule`;
* the original suffix is joined in constant time once all breaks have been taken,
  because the cached latest arrival then says whether the suffix stays on time. While a
  break is still pending, the suffix is simulated stop by stop until the schedule
  matches the cached one again, after which the rest is known to be unchanged.

That is for drivers without breaks, and for the earliest-break policy. Under the
flexible policy, a driver with breaks gets a :class:`FlexibleRouteState`, which caches
labels (see :mod:`dispatchlab.feasibility.breaks`): for each position and each number of
breaks taken, the earliest time service there can end, and the latest time it may end
for the rest of the route to stay feasible. The join is then always constant time
(quadratic in the number of breaks).

Precedence is not checked here: the caller (a solver move) keeps each pickup before its
delivery on the same route. Everything else the scheduler checks (time windows,
capacity, breaks, the shift end and orders pinned to a driver) is checked, and the
result agrees with
:class:`~dispatchlab.feasibility.schedule.RouteEvaluator` (see the property tests).
"""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from dispatchlab.feasibility.breaks import (
    INF,
    BreakSpec,
    BreakTable,
    can_postpone,
    end_limits,
    latest,
    step,
)
from dispatchlab.feasibility.schedule import sorted_breaks
from dispatchlab.instance import Instance
from dispatchlab.models.primitives import EPS


@dataclass(frozen=True, slots=True)
class _DriverData:
    shift_start: float
    shift_end: float
    breaks: tuple[BreakSpec, ...]
    """In the order of :func:`~dispatchlab.feasibility.schedule.sorted_breaks`."""
    max_weight: float
    max_volume: float
    table: BreakTable | None
    """For flexible breaks; ``None`` without breaks or under the earliest policy."""


class IncrementalEvaluator:
    """Per-instance tables shared by every :class:`RouteState` of an instance."""

    def __init__(self, instance: Instance) -> None:
        idx = instance.nodes
        self.instance = instance
        self.dist: list[list[float]] = instance.matrix.distance.tolist()
        self.dur: list[list[float]] = instance.matrix.duration.tolist()
        self.ready = list(idx.ready)
        self.due = list(idx.due)
        self.service = list(idx.service)
        self.weight = list(idx.weight)
        self.volume = list(idx.volume)
        self.n_drivers = idx.n_drivers
        self.end_limit = 2 * idx.n_drivers
        self.pinned: list[int] | None = (
            list(idx.pinned) if any(pin >= 0 for pin in idx.pinned) else None
        )
        """Driver position each node is pinned to (-1: any), or ``None`` if none is."""
        flexible = idx.problem.break_policy == "flexible"
        drivers: list[_DriverData] = []
        for drv in idx.problem.drivers:
            cap = idx.problem.vehicle(drv.vehicle_id).capacity
            breaks = sorted_breaks(drv)
            drivers.append(
                _DriverData(
                    shift_start=drv.shift.start,
                    shift_end=drv.shift.end,
                    breaks=breaks,
                    max_weight=cap.weight_kg + EPS,
                    max_volume=cap.volume_m3 + EPS,
                    table=BreakTable(breaks) if flexible and breaks else None,
                )
            )
        self.drivers = tuple(drivers)

    def route(self, driver: int, route: Sequence[int]) -> "RouteState":
        """Cache the schedule of a route (stops only, without depots).

        Raises ``ValueError`` if the route is infeasible: splices are only defined
        relative to a feasible route.
        """
        if self.drivers[driver].table is not None:
            return FlexibleRouteState(self, driver, route)
        return RouteState(self, driver, route)

    def is_end(self, node: int) -> bool:
        return self.n_drivers <= node < 2 * self.n_drivers

    def allowed(self, driver: int, nodes: Sequence[int]) -> bool:
        """Whether ``driver`` may serve every node, given the orders pinned to drivers."""
        pinned = self.pinned
        return pinned is None or all(pinned[n] in (-1, driver) for n in nodes)


class RouteState:
    """Cached schedule of one feasible route. Positions index ``path``, depots included.

    ``path[0]`` is the start depot and ``path[-1]`` the end depot. Build it with
    :meth:`IncrementalEvaluator.route`.
    """

    __slots__ = (
        "breaks_taken",
        "cum_dist",
        "depart",
        "driver",
        "ev",
        "latest",
        "load_volume",
        "load_weight",
        "path",
    )

    def __init__(self, ev: IncrementalEvaluator, driver: int, route: Sequence[int]) -> None:
        self.ev = ev
        self.driver = driver
        drv = ev.drivers[driver]
        if not ev.allowed(driver, route):
            raise ValueError(
                f"route for driver {driver} is infeasible: it serves an order pinned to "
                "another driver"
            )
        path = [driver, *route, ev.n_drivers + driver]
        self.path: tuple[int, ...] = tuple(path)
        n = len(path)

        # Forward pass: the state after service at each position, before any break.
        depart = [drv.shift_start] * n
        taken = [0] * n
        weight = [0.0] * n
        volume = [0.0] * n
        cum = [0.0] * n
        t, b, w, v = drv.shift_start, 0, 0.0, 0.0
        # An empty route is not driven, so it is feasible even if driving straight back
        # to the depot would miss a break; its end state is never used as a prefix.
        for m in range(1, n if route else 1):
            node, prev = path[m], path[m - 1]
            step = _step(ev, drv, t, b, prev, node)
            if step is None:
                raise ValueError(f"route for driver {driver} is infeasible at position {m}")
            t, b = step
            w += ev.weight[node]
            v += ev.volume[node]
            if w > drv.max_weight or v > drv.max_volume:
                raise ValueError(f"route for driver {driver} is over capacity at position {m}")
            depart[m], taken[m], weight[m], volume[m] = t, b, w, v
            cum[m] = cum[m - 1] + ev.dist[prev][node]
        if not route:
            cum[1] = ev.dist[path[0]][path[1]]
        self.depart, self.breaks_taken = depart, taken
        self.load_weight, self.load_volume, self.cum_dist = weight, volume, cum

        # Backward pass: latest arrival at each position that keeps the rest of the route
        # on time when no break is pending.
        latest = [drv.shift_end] * n
        for m in range(n - 2, 0, -1):
            node, nxt = path[m], path[m + 1]
            latest[m] = min(ev.due[node], latest[m + 1] - ev.dur[node][nxt] - ev.service[node])
        self.latest = latest

    @property
    def route(self) -> list[int]:
        """The stops, without depots."""
        return list(self.path[1:-1])

    @property
    def distance(self) -> float:
        """Route distance as the checker counts it: 0 for a route without stops."""
        return self.cum_dist[-1] if len(self.path) > 2 else 0.0

    def __len__(self) -> int:
        """Number of stops."""
        return len(self.path) - 2

    def splice_delta(self, i: int, middle: Sequence[int], k: int) -> float:
        """Distance change of :meth:`splice_feasible`'s splice, without checking it."""
        path, dist = self.path, self.ev.dist
        if i == 0 and k == len(path) - 1 and not middle:
            return -self.distance  # the route becomes empty and is no longer counted
        here = path[i]
        added = 0.0
        for node in middle:
            added += dist[here][node]
            here = node
        added += dist[here][path[k]]
        new = self.cum_dist[i] + added + self.cum_dist[-1] - self.cum_dist[k]
        return new - self.distance

    def splice_feasible(self, i: int, middle: Sequence[int], k: int) -> bool:
        """Whether ``path[:i + 1] + middle + path[k:]`` is feasible, given ``0 <= i < k``.

        ``middle`` must not contain depots, and the caller is responsible for precedence
        and for keeping each order's two stops together. The stops before ``path[k]`` are
        then the same set as before, so the load on the original suffix is unchanged.
        """
        ev, path = self.ev, self.path
        if i == 0 and k == len(path) - 1 and not middle:
            return True  # an empty route is not driven, so it is always feasible
        if ev.pinned is not None and not ev.allowed(self.driver, middle):
            return False
        drv = ev.drivers[self.driver]
        t, b = self.depart[i], self.breaks_taken[i]
        w, v = self.load_weight[i], self.load_volume[i]
        here = path[i]
        for node in middle:
            step = _step(ev, drv, t, b, here, node)
            if step is None:
                return False
            t, b = step
            w += ev.weight[node]
            v += ev.volume[node]
            if w > drv.max_weight or v > drv.max_volume:
                return False
            here = node
        return self._join(t, b, here, k)

    def _join(self, t: float, b: int, here: int, k: int) -> bool:
        """Whether the original suffix from position ``k`` stays on time after ``here``.

        ``t`` is when service at ``here`` ends and ``b`` the number of breaks taken.
        """
        ev, path = self.ev, self.path
        drv = ev.drivers[self.driver]
        last = len(path) - 1
        n_breaks = len(drv.breaks)
        for m in range(k, last + 1):
            node = path[m]
            if b == n_breaks:
                return t + ev.dur[here][node] <= self.latest[m] + EPS
            step = _step(ev, drv, t, b, here, node)
            if step is None:
                return False
            t, b = step
            if m == last or (t == self.depart[m] and b == self.breaks_taken[m]):
                return True  # the rest of the schedule is the cached, feasible one
            here = node
        return True  # pragma: no cover - the loop always returns at m == last

    def pair_insertions(
        self, pickup: int, delivery: int, max_delta: float = float("inf")
    ) -> Iterator[tuple[float, int, int]]:
        """Feasible insertions of an order, as ``(delta, i, j)`` with ``i <= j``.

        The pickup goes right after ``path[i]`` and the delivery right after ``path[j]``,
        so the stops become ``route[:i] + [pickup] + route[i:j] + [delivery] + route[j:]``
        (the numbering used by :func:`dispatchlab.solvers.greedy.insertion_candidates`).
        Only insertions with ``delta < max_delta`` are checked and yielded. All
        insertions of an order cost O(L^2) steps in total for a route of L stops.
        """
        if not self._may_serve(pickup):
            return iter(())
        return self._insertions(pickup, delivery, [max_delta])

    def best_pair_insertion(
        self, pickup: int, delivery: int, max_delta: float = float("inf")
    ) -> tuple[float, int, int] | None:
        """The cheapest feasible insertion with ``delta < max_delta``, or ``None``.

        Ties go to the smallest ``(i, j)``. Cheaper than taking the minimum of
        :meth:`pair_insertions` because the bound tightens as better insertions appear.
        """
        if not self._may_serve(pickup):
            return None
        bound = [max_delta]
        best = None
        for best in self._insertions(pickup, delivery, bound):
            bound[0] = best[0]
        return best

    def _may_serve(self, node: int) -> bool:
        pinned = self.ev.pinned
        return pinned is None or pinned[node] in (-1, self.driver)

    def pair_insertion_lower_bound(self, pickup: int, delivery: int) -> float:
        """A lower bound on the delta of any insertion of the order, feasible or not.

        It is the cheapest insertion by distance alone, found in O(L), minus a small
        margin for rounding, so it can rule out a route before :meth:`pair_insertions`.
        """
        path, dist = self.path, self.ev.dist
        last = len(path) - 1
        best = float("inf")
        best_delivery_after = float("inf")  # cheapest delivery slot j > i, built backward
        for i in range(last - 1, -1, -1):
            a, b = path[i], path[i + 1]
            ab = dist[a][b]
            together = dist[a][pickup] + dist[pickup][delivery] + dist[delivery][b] - ab
            apart = dist[a][pickup] + dist[pickup][b] - ab + best_delivery_after
            best = min(best, together, apart)
            best_delivery_after = min(
                best_delivery_after, dist[a][delivery] + dist[delivery][b] - ab
            )
        # An empty route is not counted until it has stops, so it costs the whole trip.
        empty_bonus = self.cum_dist[-1] if last == 1 else 0.0
        return best + empty_bonus - 1e-6

    def _insertions(
        self, pickup: int, delivery: int, bound: list[float]
    ) -> Iterator[tuple[float, int, int]]:
        """Feasible insertions with ``delta < bound[0]``, read again for every candidate.

        Walks are cut short by distance alone: once the pickup's detour plus the cheapest
        delivery detour still ahead cannot beat the bound, no later position can.
        """
        ev, path, dist = self.ev, self.path, self.ev.dist
        drv = ev.drivers[self.driver]
        last = len(path) - 1
        wp, vp = ev.weight[pickup], ev.volume[pickup]
        base = self.distance
        prefix = self.cum_dist
        total = prefix[-1]
        dist_p, dist_d = dist[pickup], dist[delivery]
        # cheapest[j]: least extra distance of the delivery right after path[j'], j' >= j.
        cheapest = [_INF] * (last + 1)
        for j in range(last - 1, -1, -1):
            a, b = path[j], path[j + 1]
            cheapest[j] = min(cheapest[j + 1], dist[a][delivery] + dist_d[b] - dist[a][b])
        for i in range(last):
            a, after = path[i], path[i + 1]
            detour = dist[a][pickup] + dist_p[after] - dist[a][after]  # pickup alone
            limit = bound[0] + _SLACK
            together = dist[a][pickup] + dist_p[delivery] + dist_d[after] - dist[a][after]
            if together + total - base >= limit and detour + cheapest[i + 1] >= limit:
                continue
            w, v = self.load_weight[i] + wp, self.load_volume[i] + vp
            if w > drv.max_weight or v > drv.max_volume:
                continue
            step = _step(ev, drv, self.depart[i], self.breaks_taken[i], a, pickup)
            if step is None:
                continue
            t, b = step
            here = pickup
            # Distance of path[:i+1] + [pickup] + path[i+1:j+1], extended as j grows.
            head = prefix[i] + dist[a][pickup]
            for j in range(i, last):
                if j > i and detour + cheapest[j] >= bound[0] + _SLACK:
                    break  # no delivery position from here on can beat the bound
                nxt = path[j + 1]
                delta = head + dist[here][delivery] + dist_d[nxt] + total
                delta -= prefix[j + 1] + base
                if delta < bound[0]:
                    step = _step(ev, drv, t, b, here, delivery)
                    if step is not None and self._join(step[0], step[1], delivery, j + 1):
                        yield delta, i, j
                if j + 1 == last:
                    break
                # Carry the pickup past path[j + 1]. If that fails, so does every later j.
                if (
                    self.load_weight[j + 1] + wp > drv.max_weight
                    or self.load_volume[j + 1] + vp > drv.max_volume
                ):
                    break
                step = _step(ev, drv, t, b, here, nxt)
                if step is None:
                    break
                t, b = step
                head += dist[here][nxt]
                here = nxt


_INF = float("inf")
_SLACK = 1e-7
"""Pruning by distance only skips candidates at least this much above the bound, so
rounding differences between the two ways of summing a delta never skip a real one."""


def _step(  # noqa: PLR0917 - hot path, positional arguments are cheaper
    ev: IncrementalEvaluator, drv: _DriverData, t: float, b: int, here: int, node: int
) -> tuple[float, int] | None:
    """Travel from ``here`` (served, leaving at ``t`` with ``b`` breaks taken) to ``node``.

    Returns the time service at ``node`` ends (or the arrival, for an end depot) and the
    breaks taken by then, or ``None`` if a window, break or the shift end is violated.
    This mirrors ``_RouteRun.serve`` and ``_RouteRun.finish`` in fail-fast mode, with
    :func:`~dispatchlab.feasibility.schedule.break_start` inlined for speed (the check of
    the breaks behind the first pending one only runs when there are any).
    """
    is_end = ev.n_drivers <= node < ev.end_limit
    breaks = drv.breaks
    if b < len(breaks):
        dur_here = ev.dur[here]
        while b < len(breaks):
            a, close, length = breaks[b]
            if t >= a:
                start = t
            else:
                arrival = t + dur_here[node]
                if not is_end:
                    ready = ev.ready[node]
                    arrival = (ready if ready > arrival else arrival) + ev.service[node]
                # Done at the next stop in time: postpone, unless a break behind it
                # would then be too late.
                if arrival <= close + EPS and (
                    b + 1 == len(breaks) or can_postpone(breaks, b, arrival)
                ):
                    break
                start = a
            if start > close + EPS:
                return None
            b += 1
            t = start + length
    arrival = t + ev.dur[here][node]
    if is_end:
        return (arrival, b) if arrival <= drv.shift_end + EPS else None
    ready = ev.ready[node]
    start = ready if ready > arrival else arrival
    if start > ev.due[node] + EPS:
        return None
    return start + ev.service[node], b


class FlexibleRouteState(RouteState):
    """Cached schedule of one feasible route of a driver with flexible breaks.

    ``labels[m][b]`` is the earliest time service at position ``m`` can end with ``b``
    breaks taken (``inf`` if it cannot), and ``late[m][b]`` the latest it may end for the
    rest of the route to stay feasible (``-inf`` if none). ``depart[m]`` is the earliest
    label, as an estimate of when service ends there.
    """

    __slots__ = ("labels", "late", "table")

    def __init__(self, ev: IncrementalEvaluator, driver: int, route: Sequence[int]) -> None:
        self.ev = ev
        self.driver = driver
        drv = ev.drivers[driver]
        assert drv.table is not None
        table = self.table = drv.table
        if not ev.allowed(driver, route):
            raise ValueError(
                f"route for driver {driver} is infeasible: it serves an order pinned to "
                "another driver"
            )
        path = [driver, *route, ev.n_drivers + driver]
        self.path = tuple(path)
        n = len(path)
        last = n - 1

        start = [drv.shift_start] + [INF] * table.n
        labels = [start] * n
        weight = [0.0] * n
        volume = [0.0] * n
        cum = [0.0] * n
        w = v = 0.0
        # An empty route is not driven (see RouteState); its end labels are never used.
        for m in range(1, n if route else 1):
            node, prev = path[m], path[m - 1]
            new = self._advance(labels[m - 1], prev, node, m == last)
            if new is None:
                raise ValueError(f"route for driver {driver} is infeasible at position {m}")
            w += ev.weight[node]
            v += ev.volume[node]
            if w > drv.max_weight or v > drv.max_volume:
                raise ValueError(f"route for driver {driver} is over capacity at position {m}")
            labels[m], weight[m], volume[m] = new, w, v
            cum[m] = cum[m - 1] + ev.dist[prev][node]
        if not route:
            cum[1] = ev.dist[path[0]][path[1]]
        self.labels = labels
        self.depart = [min(lab) for lab in labels]
        self.load_weight, self.load_volume, self.cum_dist = weight, volume, cum

        late = [end_limits(table, drv.shift_end)] * n
        for m in range(last - 1, 0, -1):
            node, nxt = path[m], path[m + 1]
            late[m] = latest(
                table,
                late[m + 1],
                ev.dur[node][nxt],
                ev.ready[nxt],
                ev.due[nxt],
                ev.service[nxt],
                to_end=m + 1 == last,
            )
        self.late = late

    def _advance(
        self, labels: Sequence[float], here: int, node: int, to_end: bool = False
    ) -> list[float] | None:
        """Labels at ``node`` after leaving ``here``, or ``None`` if none is feasible."""
        ev = self.ev
        if to_end:
            shift_end = ev.drivers[self.driver].shift_end
            return step(self.table, labels, ev.dur[here][node], 0.0, 0.0, 0.0, shift_end)
        return step(
            self.table,
            labels,
            ev.dur[here][node],
            ev.ready[node],
            ev.due[node],
            ev.service[node],
            None,
        )

    def _join_labels(self, labels: Sequence[float], here: int, k: int) -> bool:
        """Whether the original suffix from position ``k`` stays on time after ``here``,
        where service ends as ``labels`` say."""
        new = self._advance(labels, here, self.path[k], k == len(self.path) - 1)
        if new is None:
            return False
        for x, y in zip(new, self.late[k], strict=True):  # noqa: SIM110 - no generator
            if x <= y + EPS:
                return True
        return False

    def splice_feasible(self, i: int, middle: Sequence[int], k: int) -> bool:
        ev, path = self.ev, self.path
        if i == 0 and k == len(path) - 1 and not middle:
            return True  # an empty route is not driven, so it is always feasible
        if ev.pinned is not None and not ev.allowed(self.driver, middle):
            return False
        drv = ev.drivers[self.driver]
        labels: Sequence[float] = self.labels[i]
        w, v = self.load_weight[i], self.load_volume[i]
        here = path[i]
        for node in middle:
            new = self._advance(labels, here, node)
            if new is None:
                return False
            w += ev.weight[node]
            v += ev.volume[node]
            if w > drv.max_weight or v > drv.max_volume:
                return False
            labels, here = new, node
        return self._join_labels(labels, here, k)

    def _insertions(
        self, pickup: int, delivery: int, bound: list[float]
    ) -> Iterator[tuple[float, int, int]]:
        ev, path, dist = self.ev, self.path, self.ev.dist
        table, dur, ready, due, service = self.table, ev.dur, ev.ready, ev.due, ev.service
        drv = ev.drivers[self.driver]
        last = len(path) - 1
        wp, vp = ev.weight[pickup], ev.volume[pickup]
        base = self.distance
        prefix = self.cum_dist
        total = prefix[-1]
        dist_p, dist_d = dist[pickup], dist[delivery]
        p_ready, p_due, p_service = ready[pickup], due[pickup], service[pickup]
        d_ready, d_due, d_service = ready[delivery], due[delivery], service[delivery]
        cheapest = [_INF] * (last + 1)
        for j in range(last - 1, -1, -1):
            a, b = path[j], path[j + 1]
            cheapest[j] = min(cheapest[j + 1], dist[a][delivery] + dist_d[b] - dist[a][b])
        for i in range(last):
            a, after = path[i], path[i + 1]
            detour = dist[a][pickup] + dist_p[after] - dist[a][after]
            limit = bound[0] + _SLACK
            together = dist[a][pickup] + dist_p[delivery] + dist_d[after] - dist[a][after]
            if together + total - base >= limit and detour + cheapest[i + 1] >= limit:
                continue
            w, v = self.load_weight[i] + wp, self.load_volume[i] + vp
            if w > drv.max_weight or v > drv.max_volume:
                continue
            labels = step(table, self.labels[i], dur[a][pickup], p_ready, p_due, p_service, None)
            if labels is None:
                continue
            here = pickup
            head = prefix[i] + dist[a][pickup]
            for j in range(i, last):
                if j > i and detour + cheapest[j] >= bound[0] + _SLACK:
                    break
                nxt = path[j + 1]
                delta = head + dist[here][delivery] + dist_d[nxt] + total
                delta -= prefix[j + 1] + base
                if delta < bound[0]:
                    done = step(table, labels, dur[here][delivery], d_ready, d_due, d_service, None)
                    if done is not None and self._join_labels(done, delivery, j + 1):
                        yield delta, i, j
                if j + 1 == last:
                    break
                if (
                    self.load_weight[j + 1] + wp > drv.max_weight
                    or self.load_volume[j + 1] + vp > drv.max_volume
                ):
                    break
                carried = step(
                    table, labels, dur[here][nxt], ready[nxt], due[nxt], service[nxt], None
                )
                if carried is None:
                    break
                labels = carried
                head += dist[here][nxt]
                here = nxt
