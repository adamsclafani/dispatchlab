"""The ALNS objective and the working solution that destroy and repair operators change."""

from collections.abc import Iterable
from dataclasses import dataclass

from dispatchlab.feasibility import IncrementalEvaluator, RouteState
from dispatchlab.instance import Instance
from dispatchlab.models import Solution
from dispatchlab.solvers.base import build_solution


@dataclass(frozen=True)
class Objective:
    """Total distance plus a cost per vehicle used and a penalty per unassigned order.

    Build it with :meth:`for_instance`, which picks weights large enough to make the
    objective lexicographic: fewer unassigned orders always wins, then (with the
    hierarchical option) fewer vehicles, then less distance.
    """

    unassigned_penalty: float
    vehicle_cost: float = 0.0

    @classmethod
    def for_instance(
        cls,
        instance: Instance,
        *,
        hierarchical: bool = False,
        unassigned_penalty: float | None = None,
    ) -> "Objective":
        """Weights for ``instance``.

        ``hierarchical`` minimizes vehicles before distance, as the Li & Lim benchmark
        ranks solutions. ``unassigned_penalty`` overrides the default penalty, which is
        larger than any difference the rest of the objective can make.
        """
        bound = distance_bound(instance)
        vehicle_cost = bound if hierarchical else 0.0
        if unassigned_penalty is None:
            # More than all vehicle costs plus any distance: one order always matters more.
            unassigned_penalty = (instance.nodes.n_drivers + 2) * bound
        return cls(unassigned_penalty=unassigned_penalty, vehicle_cost=vehicle_cost)

    def __call__(self, distance: float, vehicles: int, unassigned: int) -> float:
        return distance + self.vehicle_cost * vehicles + self.unassigned_penalty * unassigned


def distance_bound(instance: Instance) -> float:
    """More than the total distance of any solution.

    A solution has at most ``2N + D`` legs (two stops per order plus one return per
    driver), and no leg is longer than the longest entry of the matrix.
    """
    idx = instance.nodes
    longest = float(instance.matrix.distance.max()) if idx.size else 0.0
    return (2 * idx.n_orders + idx.n_drivers) * longest + 1.0


class Working:
    """Routes with cached schedules plus the set of unassigned orders.

    Copies share :class:`RouteState` objects, which are never modified, so a copy costs
    O(drivers). Every route is feasible at all times.
    """

    __slots__ = ("ev", "routes", "unassigned")

    def __init__(
        self, ev: IncrementalEvaluator, routes: list[RouteState], unassigned: Iterable[int]
    ) -> None:
        self.ev = ev
        self.routes = routes
        self.unassigned = set(unassigned)

    @classmethod
    def from_solution(cls, ev: IncrementalEvaluator, solution: Solution) -> "Working":
        idx = ev.instance.nodes
        stops: list[list[int]] = [[] for _ in range(idx.n_drivers)]
        for route in solution.routes:
            stops[idx.driver_pos[route.driver_id]] = [idx.node_for(s) for s in route.stops]
        assigned = {idx.order[n] for route in stops for n in route}
        return cls(
            ev,
            [ev.route(r, route) for r, route in enumerate(stops)],
            set(range(idx.n_orders)) - assigned,
        )

    def copy(self) -> "Working":
        return Working(self.ev, list(self.routes), self.unassigned)

    @property
    def distance(self) -> float:
        return sum(r.distance for r in self.routes)

    @property
    def vehicles(self) -> int:
        return sum(1 for r in self.routes if len(r))

    def cost(self, objective: Objective) -> float:
        return objective(self.distance, self.vehicles, len(self.unassigned))

    def key(self) -> int:
        """A hash of the routes, to recognize solutions seen before."""
        return hash(tuple(r.path for r in self.routes))

    def order_route(self) -> dict[int, int]:
        """The route of every assigned order."""
        order = self.ev.instance.nodes.order
        return {order[n]: r for r, route in enumerate(self.routes) for n in route.path[1:-1]}

    def remove(self, orders: Iterable[int]) -> None:
        """Unassign ``orders``.

        If what is left of a route is infeasible (possible with breaks, where an earlier
        arrival can change when a break is taken), the whole route is emptied.
        """
        idx = self.ev.instance.nodes
        by_route: dict[int, set[int]] = {}
        where = self.order_route()
        for o in orders:
            by_route.setdefault(where[o], set()).update((idx.pickup(o), idx.delivery(o)))
        for r, nodes in by_route.items():
            route = self.routes[r]
            rest = [n for n in route.path[1:-1] if n not in nodes]
            removed = nodes
            try:
                self.routes[r] = self.ev.route(r, rest)
            except ValueError:
                removed = set(route.path[1:-1])
                self.routes[r] = self.ev.route(r, [])
            self.unassigned.update(idx.order[n] for n in removed)

    def insert(self, order: int, r: int, i: int, j: int) -> None:
        """Insert ``order`` into route ``r`` (positions as in ``RouteState.pair_insertions``)."""
        idx = self.ev.instance.nodes
        p, d = idx.pickup(order), idx.delivery(order)
        route = self.routes[r].route
        self.routes[r] = self.ev.route(r, [*route[:i], p, *route[i:j], d, *route[j:]])
        self.unassigned.discard(order)

    def to_solution(self) -> Solution:
        return build_solution(self.ev.instance, [r.route for r in self.routes], self.unassigned)
