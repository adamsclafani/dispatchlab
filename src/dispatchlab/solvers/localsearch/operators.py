"""Neighborhood operators for pickup and delivery routes.

Every operator keeps each order's pickup and delivery on one route with the pickup
first, and yields only moves that are feasible and whose distance change is below the
caller's :class:`Bound`. Positions are indices into ``RouteState.path``, which includes
the start depot at 0 and the end depot at the end.
"""

from collections.abc import Iterator
from typing import NamedTuple, Protocol

from dispatchlab.feasibility import RouteState
from dispatchlab.solvers.localsearch.state import Bound, Move, SearchState, order_positions


class Operator(Protocol):
    name: str

    def moves(self, state: SearchState, bound: Bound) -> Iterator[Move]:
        """Feasible moves with ``delta < bound.value`` at the time each is yielded.

        The caller may lower ``bound.value`` between moves.
        """
        ...


def _without(path: tuple[int, ...], a: int, b: int) -> list[int]:
    """The stops of ``path`` without positions ``a`` and ``b`` (``a < b``)."""
    return [*path[1:a], *path[a + 1 : b], *path[b + 1 : -1]]


def _inserted(route: list[int], p: int, d: int, i: int, j: int) -> tuple[int, ...]:
    return (*route[:i], p, *route[i:j], d, *route[j:])


class _Removal(NamedTuple):
    route: int
    pickup: int
    delivery: int
    delta: float
    rest: RouteState
    """The route without the order."""


def _removals(state: SearchState, r: int) -> list[_Removal]:
    """Every order of route ``r`` whose removal leaves the route feasible."""
    route = state.routes[r]
    path = route.path
    found = []
    for a, b in order_positions(route):
        if route.splice_feasible(a - 1, path[a + 1 : b], b + 1):
            delta = route.splice_delta(a - 1, path[a + 1 : b], b + 1)
            rest = state.evaluator.route(r, _without(path, a, b))
            found.append(_Removal(r, path[a], path[b], delta, rest))
    return found


class PairRelocate:
    """Move an order's pickup and delivery to new positions in any route.

    For each order and each route, every feasible insertion of the pair is a move,
    including other positions in its own route. The order's route must stay feasible
    without it, which always holds when travel times obey the triangle inequality and
    there are no breaks.
    """

    name = "relocate"

    def moves(self, state: SearchState, bound: Bound) -> Iterator[Move]:
        routes = state.routes
        for r in range(len(routes)):
            for x in _removals(state, r):
                p, d = x.pickup, x.delivery
                for s, other in enumerate(routes):
                    if s != r and not len(other) and not state.allow_new_routes:
                        continue
                    target = x.rest if s == r else other
                    if x.delta + target.pair_insertion_lower_bound(p, d) >= bound.value:
                        continue
                    for delta, i, j in target.pair_insertions(p, d, bound.value - x.delta):
                        if x.delta + delta >= bound.value:
                            continue  # the caller lowered the bound since this scan began
                        new = _inserted(target.route, p, d, i, j)
                        if s != r:
                            yield Move(
                                self.name, x.delta + delta, ((r, x.rest.path[1:-1]), (s, new))
                            )
                        elif new != routes[r].path[1:-1]:
                            yield Move(self.name, x.delta + delta, ((r, new),))


class PairSwap:
    """Exchange two orders between two routes, each inserted at its best position.

    One move per pair of orders on different routes: the cheapest feasible insertion
    of each order into the other route after the other order has left it. Both routes
    must stay feasible when their order is removed. A distance-only lower bound skips
    most pairs before any schedule is checked.
    """

    name = "swap"

    def moves(self, state: SearchState, bound: Bound) -> Iterator[Move]:
        removals = [_removals(state, r) for r in range(len(state.routes))]
        for r, here in enumerate(removals):
            for there in removals[r + 1 :]:
                for x in here:
                    for y in there:
                        removed = x.delta + y.delta
                        lb_x = y.rest.pair_insertion_lower_bound(x.pickup, x.delivery)
                        lb_y = x.rest.pair_insertion_lower_bound(y.pickup, y.delivery)
                        if removed + lb_x + lb_y >= bound.value:
                            continue
                        into_y = y.rest.best_pair_insertion(
                            x.pickup, x.delivery, bound.value - removed - lb_y
                        )
                        if into_y is None:
                            continue
                        into_x = x.rest.best_pair_insertion(
                            y.pickup, y.delivery, bound.value - removed - into_y[0]
                        )
                        if into_x is None:
                            continue
                        new_x = _inserted(x.rest.route, y.pickup, y.delivery, *into_x[1:])
                        new_y = _inserted(y.rest.route, x.pickup, x.delivery, *into_y[1:])
                        yield Move(
                            self.name,
                            removed + into_x[0] + into_y[0],
                            ((x.route, new_x), (y.route, new_y)),
                        )


class TwoOpt:
    """Reverse a segment of one route.

    A reversal that would put a delivery before its pickup, which happens exactly when
    the segment holds both stops of an order, is skipped.
    """

    name = "2opt"

    def moves(self, state: SearchState, bound: Bound) -> Iterator[Move]:
        for r, route in enumerate(state.routes):
            path = route.path
            last = len(path) - 1
            for a in range(1, last - 1):
                pickups: set[int] = set()
                for b in range(a, last):
                    node = path[b]
                    if node & 1:
                        if node ^ 1 in pickups:
                            break  # this and every longer segment holds a whole order
                    else:
                        pickups.add(node)
                    if b == a:
                        continue
                    reversed_ = path[b : a - 1 : -1]
                    delta = route.splice_delta(a - 1, reversed_, b + 1)
                    if delta < bound.value and route.splice_feasible(a - 1, reversed_, b + 1):
                        yield Move(
                            self.name, delta, ((r, (*path[1:a], *reversed_, *path[b + 1 : -1])),)
                        )


def complete_segments(route: RouteState, max_stops: int) -> list[tuple[int, int]]:
    """Segments ``path[a:b + 1]`` of 1 to ``max_stops`` stops that hold whole orders only."""
    path = route.path
    last = len(path) - 1
    out = []
    for a in range(1, last):
        open_pickups: set[int] = set()
        for b in range(a, min(a + max_stops, last)):
            node = path[b]
            if not node & 1:
                open_pickups.add(node)
            elif node ^ 1 in open_pickups:
                open_pickups.remove(node ^ 1)
            else:
                break  # its pickup is before the segment, so every longer one is split too
            if not open_pickups:
                out.append((a, b))
    return out


class CrossExchange:
    """Swap a segment of one route with a segment of another.

    Each segment holds whole orders only (both stops of every order in it), so pairs stay
    together, and keeps its direction. One of the two segments may be empty, which moves
    a block of orders to the other route. Segments have at most ``max_stops`` stops.
    """

    name = "cross"

    def __init__(self, max_stops: int = 6) -> None:
        self.max_stops = max_stops

    def moves(self, state: SearchState, bound: Bound) -> Iterator[Move]:
        routes = state.routes
        # (a, b) is path[a:b + 1]; an empty segment before path[a] is (a, a - 1).
        segments = [
            [(a, a - 1) for a in range(1, len(route.path))]
            + complete_segments(route, self.max_stops)
            for route in routes
        ]
        for r, first in enumerate(routes):
            for s in range(r + 1, len(routes)):
                second = routes[s]
                for a1, b1 in segments[r]:
                    seg1 = first.path[a1 : b1 + 1]
                    for a2, b2 in segments[s]:
                        if not seg1 and a2 > b2:
                            continue
                        seg2 = second.path[a2 : b2 + 1]
                        if not state.allow_new_routes and (
                            (seg2 and not len(first)) or (seg1 and not len(second))
                        ):
                            continue
                        delta = first.splice_delta(a1 - 1, seg2, b1 + 1)
                        delta += second.splice_delta(a2 - 1, seg1, b2 + 1)
                        if (
                            delta < bound.value
                            and first.splice_feasible(a1 - 1, seg2, b1 + 1)
                            and second.splice_feasible(a2 - 1, seg1, b2 + 1)
                        ):
                            new1 = (*first.path[1:a1], *seg2, *first.path[b1 + 1 : -1])
                            new2 = (*second.path[1:a2], *seg1, *second.path[b2 + 1 : -1])
                            yield Move(self.name, delta, ((r, new1), (s, new2)))


class StopRelocate:
    """Move a single stop to another position in its own route.

    A pickup stays before its delivery and a delivery after its pickup.
    """

    name = "stop"

    def moves(self, state: SearchState, bound: Bound) -> Iterator[Move]:
        for r, route in enumerate(state.routes):
            path = route.path
            last = len(path) - 1
            position = {node: m for m, node in enumerate(path)}
            for a in range(1, last):
                x = path[a]
                partner = position[x ^ 1]
                is_delivery = x & 1
                # Later: x goes right after path[c]. A pickup must stay before its delivery.
                for c in range(a + 1, last if is_delivery else partner):
                    middle = (*path[a + 1 : c + 1], x)
                    yield from self._move(r, route, a - 1, middle, c + 1, bound)
                # Earlier: x goes right before path[c]. A delivery must stay after its pickup.
                for c in range(partner + 1 if is_delivery else 1, a):
                    middle = (x, *path[c:a])
                    yield from self._move(r, route, c - 1, middle, a + 1, bound)

    def _move(  # noqa: PLR0917 - internal helper
        self, r: int, route: RouteState, i: int, middle: tuple[int, ...], k: int, bound: Bound
    ) -> Iterator[Move]:
        delta = route.splice_delta(i, middle, k)
        if delta < bound.value and route.splice_feasible(i, middle, k):
            path = route.path
            yield Move(self.name, delta, ((r, (*path[1 : i + 1], *middle, *path[k:-1])),))
