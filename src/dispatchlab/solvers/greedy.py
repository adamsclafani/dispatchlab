"""Cheapest feasible insertion: the baseline construction heuristic."""

from collections.abc import Sequence

from dispatchlab.feasibility import IncrementalEvaluator
from dispatchlab.instance import Instance
from dispatchlab.models import Solution
from dispatchlab.solvers.base import build_solution

Candidate = tuple[float, int, int, int]
"""(added distance, driver, pickup position, delivery position)."""


def insertion_candidates(
    dist: list[list[float]], path: Sequence[int], pickup: int, delivery: int
) -> list[tuple[float, int, int]]:
    """Every way to insert a pickup and delivery pair into a route, with its added distance.

    ``path`` is the route including its start and end depots. A candidate
    ``(delta, i, j)`` means the route (without depots) becomes
    ``route[:i] + [pickup] + route[i:j] + [delivery] + route[j:]``, so ``i <= j``.
    """
    seq = path
    n_slots = len(path) - 1
    out: list[tuple[float, int, int]] = []
    for i in range(n_slots):
        a, b = seq[i], seq[i + 1]
        out.append(
            (dist[a][pickup] + dist[pickup][delivery] + dist[delivery][b] - dist[a][b], i, i)
        )
        add_pickup = dist[a][pickup] + dist[pickup][b] - dist[a][b]
        for j in range(i + 1, n_slots):
            c, e = seq[j], seq[j + 1]
            out.append((add_pickup + dist[c][delivery] + dist[delivery][e] - dist[c][e], i, j))
    return out


class GreedyInsertion:
    """Insert orders one at a time at the position that adds the least distance.

    Orders are taken in order of pickup window start (then delivery window end, then ID).
    For each order, every driver and every pair of positions is considered, cheapest
    first, and the first insertion that keeps the route feasible is applied. Orders with
    no feasible insertion are left unassigned.

    The result is deterministic: ``seed`` is accepted for interface compatibility and
    ignored, as is ``time_limit``. Each order costs O(D * L^2) candidates. Feasibility is
    checked incrementally against each route's cached schedule, so a candidate costs
    O(j - i) for the stops between its pickup and delivery instead of a full simulation.
    """

    name = "greedy"
    uses_seed = False

    def solve(
        self, instance: Instance, *, seed: int = 0, time_limit: float | None = None
    ) -> Solution:
        idx = instance.nodes
        evaluator = IncrementalEvaluator(instance)
        states = [evaluator.route(r, []) for r in range(idx.n_drivers)]
        unassigned: list[int] = []

        def priority(o: int) -> tuple[float, float, str]:
            return (idx.ready[idx.pickup(o)], idx.due[idx.delivery(o)], idx.problem.orders[o].id)

        for o in sorted(range(idx.n_orders), key=priority):
            p, d = idx.pickup(o), idx.delivery(o)
            candidates: list[Candidate] = [
                (delta, r, i, j)
                for r in range(idx.n_drivers)
                for delta, i, j in insertion_candidates(evaluator.dist, states[r].path, p, d)
            ]
            candidates.sort()
            for _, r, i, j in candidates:
                state = states[r]
                # Path positions: the pickup follows path[i], the delivery follows path[j].
                if state.splice_feasible(i, [p, *state.path[i + 1 : j + 1], d], j + 1):
                    route = state.route
                    states[r] = evaluator.route(r, [*route[:i], p, *route[i:j], d, *route[j:]])
                    break
            else:
                unassigned.append(o)

        return build_solution(instance, [s.route for s in states], unassigned)
