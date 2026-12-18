"""Destroy operators: choose assigned orders to remove from the current solution.

Each operator returns the orders to remove; the search removes them and repairs. The
randomized selections follow Ropke and Pisinger (2006): from a list sorted best first,
the next pick is at index ``floor(y ** p * len)`` for a uniform ``y`` in [0, 1), so a
larger ``p`` sticks closer to the top of the list.
"""

import random
from typing import Protocol

from dispatchlab.solvers.alns.context import Context
from dispatchlab.solvers.alns.solution import Working
from dispatchlab.solvers.localsearch.state import order_positions


class DestroyOperator(Protocol):
    name: str

    def __call__(self, sol: Working, ctx: Context, q: int) -> list[int]:
        """Up to ``q`` distinct assigned orders of ``sol`` to remove."""
        ...


def _pick(rng: random.Random, n: int, p: float) -> int:
    return int(rng.random() ** p * n)


class RandomRemoval:
    """Remove ``q`` assigned orders chosen uniformly at random."""

    name = "random"

    def __call__(self, sol: Working, ctx: Context, q: int) -> list[int]:
        assigned = sorted(sol.order_route())
        return ctx.rng.sample(assigned, min(q, len(assigned)))


class WorstRemoval:
    """Remove orders whose removal saves the most distance, with some randomness."""

    name = "worst"

    def __init__(self, p: float = 3.0) -> None:
        self.p = p

    def __call__(self, sol: Working, ctx: Context, q: int) -> list[int]:
        order = ctx.instance.nodes.order
        savings: list[tuple[float, int]] = []
        for route in sol.routes:
            path = route.path
            for a, b in order_positions(route):
                delta = route.splice_delta(a - 1, path[a + 1 : b], b + 1)
                savings.append((delta, order[path[a]]))  # most negative saves the most
        savings.sort()
        chosen: list[int] = []
        while savings and len(chosen) < q:
            chosen.append(savings.pop(_pick(ctx.rng, len(savings), self.p))[1])
        return chosen


class ShawRemoval:
    """Remove related orders: close in space, served at similar times, similar loads.

    Relatedness of orders ``i`` and ``j`` (lower is more related) is

    ``phi * (d(p_i, p_j) + d(d_i, d_j)) + chi * (|t(p_i) - t(p_j)| + |t(d_i) - t(d_j)|)
    + psi * |w_i - w_j|``

    with distances, service start times and weights each scaled to [0, 1] over the
    instance. The first order is random; each next one is related to a random order
    already chosen.
    """

    name = "shaw"

    def __init__(
        self, p: float = 6.0, phi: float = 9.0, chi: float = 3.0, psi: float = 2.0
    ) -> None:
        self.p, self.phi, self.chi, self.psi = p, phi, chi, psi

    def __call__(self, sol: Working, ctx: Context, q: int) -> list[int]:
        idx = ctx.instance.nodes
        ev = ctx.ev
        start: dict[int, float] = {}
        for route in sol.routes:
            for m in range(1, len(route.path) - 1):
                node = route.path[m]
                start[node] = route.depart[m] - ev.service[node]
        if not start or q <= 0:
            return []
        assigned = sorted({idx.order[n] for n in start})
        dist = ev.dist
        span = (max(start.values()) - min(start.values())) or 1.0
        heaviest = max(abs(ev.weight[idx.pickup(o)]) for o in assigned) or 1.0
        reach = ctx.max_dist or 1.0

        def relatedness(i: int, j: int) -> float:
            pi, di, pj, dj = idx.pickup(i), idx.delivery(i), idx.pickup(j), idx.delivery(j)
            space = (dist[pi][pj] + dist[di][dj]) / reach
            time = (abs(start[pi] - start[pj]) + abs(start[di] - start[dj])) / span
            load = abs(ev.weight[pi] - ev.weight[pj]) / heaviest
            return self.phi * space + self.chi * time + self.psi * load

        rng = ctx.rng
        remaining = list(assigned)
        chosen = [remaining.pop(rng.randrange(len(remaining)))]
        while remaining and len(chosen) < q:
            anchor = rng.choice(chosen)
            remaining.sort(key=lambda o: (relatedness(anchor, o), o))
            chosen.append(remaining.pop(_pick(rng, len(remaining), self.p)))
        return chosen


class RouteRemoval:
    """Remove every order of one random non-empty route, regardless of ``q``.

    Repairing then has to fit the orders into the other routes, which is how ALNS
    gets rid of vehicles when the objective rewards it.
    """

    name = "route"

    def __call__(self, sol: Working, ctx: Context, q: int) -> list[int]:
        used = [route for route in sol.routes if len(route)]
        if not used:
            return []
        order = ctx.instance.nodes.order
        route = ctx.rng.choice(used)
        return [order[n] for n in route.path[1:-1] if not n & 1]
