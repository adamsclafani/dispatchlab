"""Repair operators: insert unassigned orders back into the routes.

All repairs keep a table of each pending order's cheapest feasible insertion into each
candidate route. After an insertion only the changed route is evaluated again, so a
repair of q orders over R routes costs O(q * R) route scans up front and O(q) per step.
"""

from typing import NamedTuple, Protocol

from dispatchlab.solvers.alns.context import Context
from dispatchlab.solvers.alns.solution import Working


class Insertion(NamedTuple):
    cost: float
    """Distance added, plus the vehicle cost when the route was empty, plus any noise."""
    route: int
    i: int
    j: int


class RepairOperator(Protocol):
    name: str

    def __call__(self, sol: Working, ctx: Context) -> None:
        """Insert as many unassigned orders of ``sol`` as possible, in place."""
        ...


def at_cap(sol: Working, ctx: Context) -> bool:
    """Whether ``sol`` uses as many vehicles as ``ctx.max_vehicles`` allows."""
    return ctx.max_vehicles is not None and sol.vehicles >= ctx.max_vehicles


def candidate_routes(sol: Working, ctx: Context) -> list[int]:
    """Every non-empty route, and one empty route per group of identical drivers.

    Empty routes are left out when the fleet is at ``ctx.max_vehicles``.
    """
    seen: set[int] = set()
    out = []
    capped = at_cap(sol, ctx)
    for r, route in enumerate(sol.routes):
        if len(route):
            out.append(r)
        elif not capped and ctx.group[r] not in seen:
            seen.add(ctx.group[r])
            out.append(r)
    return out


def _best(sol: Working, ctx: Context, order: int, r: int, noisy: bool) -> Insertion | None:
    idx = ctx.instance.nodes
    route = sol.routes[r]
    found = route.best_pair_insertion(idx.pickup(order), idx.delivery(order))
    if found is None:
        return None
    cost = found[0] + (0.0 if len(route) else ctx.objective.vehicle_cost)
    if noisy:
        amount = ctx.noise * ctx.max_dist
        cost = max(0.0, cost + ctx.rng.uniform(-amount, amount))
    return Insertion(cost, r, found[1], found[2])


def _opened(
    sol: Working, ctx: Context, r: int, pending: list[int], table: dict[int, dict[int, Insertion]]
) -> list[int]:
    """After route ``r`` was opened: the empty route that becomes a candidate, if any.

    That is the next empty route of the same group, unless the fleet is now at its cap,
    in which case every empty-route option is dropped from ``table`` instead.
    """
    if at_cap(sol, ctx):
        for o in pending:
            options = table[o]
            for e in [e for e in options if not len(sol.routes[e])]:
                del options[e]
        return []
    group = ctx.group[r]
    empty = (e for e, route in enumerate(sol.routes) if not len(route) and ctx.group[e] == group)
    spare = next(empty, None)
    return [] if spare is None else [spare]


class RegretInsertion:
    """Regret-k insertion; k = 1 is plain greedy insertion.

    Each step inserts the order with the largest regret: the sum of how much worse its
    2nd to k-th best routes are than its best one. Orders that fit in fewer than k
    routes go first, fewest options first, since waiting may leave them nowhere to go.
    Greedy (k = 1) inserts the cheapest insertion of all. With ``noise``, every cost is
    perturbed by up to ``Context.noise`` times the longest leg, to diversify the search.
    """

    def __init__(self, k: int = 1, *, noise: bool = False) -> None:
        if k < 1:
            raise ValueError("k must be at least 1")
        self.k = k
        self.noise = noise
        base = "greedy" if k == 1 else f"regret{k}"
        self.name = f"{base}+noise" if noise else base

    def __call__(self, sol: Working, ctx: Context) -> None:
        pending = sorted(sol.unassigned)
        routes = candidate_routes(sol, ctx)
        table: dict[int, dict[int, Insertion]] = {}
        for o in pending:
            table[o] = {}
            for r in routes:
                if (ins := _best(sol, ctx, o, r, self.noise)) is not None:
                    table[o][r] = ins
        while pending:
            choice = self._choose(pending, table)
            if choice is None:
                return  # nothing left fits anywhere
            order, ins = choice
            was_empty = not len(sol.routes[ins.route])
            sol.insert(order, ins.route, ins.i, ins.j)
            pending.remove(order)
            del table[order]
            changed = [ins.route]
            if was_empty:
                changed += _opened(sol, ctx, ins.route, pending, table)
            for o in pending:
                options = table[o]
                for r in changed:
                    if (new := _best(sol, ctx, o, r, self.noise)) is not None:
                        options[r] = new
                    else:
                        options.pop(r, None)

    def _choose(
        self, pending: list[int], table: dict[int, dict[int, Insertion]]
    ) -> tuple[int, Insertion] | None:
        best_key: tuple[float, ...] | None = None
        best: tuple[int, Insertion] | None = None
        for o in pending:
            options = sorted(table[o].values())
            if not options:
                continue
            first = options[0]
            if self.k == 1:
                key: tuple[float, ...] = (first.cost, o)
            elif len(options) < self.k:
                key = (0, len(options), 0.0, first.cost, o)
            else:
                regret = sum(options[h].cost - first.cost for h in range(1, self.k))
                key = (1, 0, -regret, first.cost, o)
            if best_key is None or key < best_key:
                best_key, best = key, (o, first)
        return best
