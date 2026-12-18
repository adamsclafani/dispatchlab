"""Neighborhood operators for pickup and delivery routes.

Every operator keeps each order's pickup and delivery on one route with the pickup
first, and yields only moves that are feasible and whose distance change is below the
caller's :class:`Bound`. Positions are indices into ``RouteState.path``, which includes
the start depot at 0 and the end depot at the end.
"""

from collections.abc import Iterator
from typing import Protocol

from dispatchlab.solvers.localsearch.state import Bound, Move, SearchState, order_positions


class Operator(Protocol):
    name: str

    def moves(self, state: SearchState, bound: Bound) -> Iterator[Move]:
        """Feasible moves with ``delta < bound.value``, reading the bound as it goes."""
        ...


def _without(path: tuple[int, ...], a: int, b: int) -> list[int]:
    """The stops of ``path`` without positions ``a`` and ``b`` (``a < b``)."""
    return [*path[1:a], *path[a + 1 : b], *path[b + 1 : -1]]


def _inserted(route: list[int], p: int, d: int, i: int, j: int) -> tuple[int, ...]:
    return (*route[:i], p, *route[i:j], d, *route[j:])


class PairRelocate:
    """Move an order's pickup and delivery to the best positions in any route.

    For each order and each route, every feasible insertion of the pair is a move,
    including other positions in its own route.
    """

    name = "relocate"

    def moves(self, state: SearchState, bound: Bound) -> Iterator[Move]:
        routes = state.routes
        for r, source in enumerate(routes):
            for a, b in order_positions(source):
                path = source.path
                p, d = path[a], path[b]
                if not source.splice_feasible(a - 1, path[a + 1 : b], b + 1):
                    continue
                removal = source.splice_delta(a - 1, path[a + 1 : b], b + 1)
                rest = _without(path, a, b)
                for s, other in enumerate(routes):
                    target = state.evaluator.route(r, rest) if s == r else other
                    for delta, i, j in target.pair_insertions(p, d, bound.value - removal):
                        new = _inserted(target.route, p, d, i, j)
                        if s == r:
                            if new != path[1:-1]:
                                yield Move(self.name, removal + delta, ((r, new),))
                        else:
                            yield Move(self.name, removal + delta, ((r, tuple(rest)), (s, new)))
