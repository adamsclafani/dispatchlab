"""The solution being improved by local search, and the moves that change it."""

from collections.abc import Sequence
from dataclasses import dataclass

from dispatchlab.feasibility import IncrementalEvaluator, RouteState
from dispatchlab.instance import Instance
from dispatchlab.models import Solution
from dispatchlab.solvers.base import build_solution


@dataclass(frozen=True, slots=True)
class Move:
    """A feasible change to one or two routes.

    ``routes`` gives the complete new stop list of every route the move changes, by
    driver position. ``delta`` is the change in total distance.
    """

    operator: str
    delta: float
    routes: tuple[tuple[int, tuple[int, ...]], ...]


class Bound:
    """Moves are only wanted if their delta is below ``value``.

    Operators read the bound while they search, so best-improvement can lower it each
    time a better move turns up and skip checking anything that cannot beat it.
    """

    __slots__ = ("value",)

    def __init__(self, value: float) -> None:
        self.value = value


class SearchState:
    """Feasible routes for every driver, each with its cached schedule.

    Orders that are on no route are unassigned. Moves only rearrange assigned orders,
    so the unassigned set never changes. With ``allow_new_routes`` false, no move puts
    stops on an empty route, so the number of vehicles used never grows. ``evaluator``
    reuses the tables of an existing :class:`IncrementalEvaluator` for ``instance``.
    """

    def __init__(
        self,
        instance: Instance,
        routes: Sequence[Sequence[int]],
        *,
        allow_new_routes: bool = True,
        evaluator: IncrementalEvaluator | None = None,
    ) -> None:
        self.instance = instance
        self.allow_new_routes = allow_new_routes
        self.evaluator = evaluator if evaluator is not None else IncrementalEvaluator(instance)
        self.routes: list[RouteState] = [
            self.evaluator.route(r, route) for r, route in enumerate(routes)
        ]
        idx = instance.nodes
        on_routes = {idx.order[n] for route in routes for n in route}
        self.unassigned = frozenset(range(idx.n_orders)) - on_routes

    @classmethod
    def from_solution(cls, instance: Instance, solution: Solution) -> "SearchState":
        """Load a solution. Raises ``ValueError`` if one of its routes is infeasible."""
        idx = instance.nodes
        routes: list[list[int]] = [[] for _ in range(idx.n_drivers)]
        for route in solution.routes:
            routes[idx.driver_pos[route.driver_id]] = [idx.node_for(s) for s in route.stops]
        return cls(instance, routes)

    @property
    def distance(self) -> float:
        return sum(r.distance for r in self.routes)

    def apply(self, move: Move) -> None:
        for r, stops in move.routes:
            self.routes[r] = self.evaluator.route(r, stops)

    def to_solution(self) -> Solution:
        return build_solution(self.instance, [r.route for r in self.routes], self.unassigned)


def order_positions(route: RouteState) -> list[tuple[int, int]]:
    """``(pickup position, delivery position)`` in ``route.path`` for each of its orders."""
    seen: dict[int, int] = {}
    out: list[tuple[int, int]] = []
    for m in range(1, len(route.path) - 1):
        node = route.path[m]
        if node & 1:  # deliveries are odd: see dispatchlab.instance
            out.append((seen[node ^ 1], m))
        else:
            seen[node] = m
    return out
