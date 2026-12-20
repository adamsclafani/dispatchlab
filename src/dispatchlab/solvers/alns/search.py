"""Adaptive Large Neighborhood Search (Ropke and Pisinger, 2006) for the PDPTW.

Each iteration removes some orders from the current solution with a destroy operator,
reinserts them with a repair operator, and accepts or rejects the result by simulated
annealing. Operators are drawn by roulette wheel; their weights adapt every segment to
how often they produced new best, improving or accepted solutions.
"""

import math
import random
import time
from collections.abc import Sequence
from dataclasses import dataclass, field

from dispatchlab.feasibility import IncrementalEvaluator
from dispatchlab.instance import Instance
from dispatchlab.models import Solution
from dispatchlab.solvers.alns.context import Context
from dispatchlab.solvers.alns.destroy import (
    DestroyOperator,
    RandomRemoval,
    RouteRemoval,
    ShawRemoval,
    WorstRemoval,
)
from dispatchlab.solvers.alns.repair import RegretInsertion, RepairOperator
from dispatchlab.solvers.alns.solution import Objective, Working
from dispatchlab.solvers.base import Solver
from dispatchlab.solvers.greedy import GreedyInsertion
from dispatchlab.solvers.localsearch import LocalSearch, SearchState

IMPROVEMENT = 1e-6
"""A cost must be lower by more than this to count as better."""


def default_destroy() -> list[DestroyOperator]:
    return [RandomRemoval(), WorstRemoval(), ShawRemoval(), RouteRemoval()]


def default_repair() -> list[RepairOperator]:
    return [RegretInsertion(k, noise=noise) for noise in (False, True) for k in (1, 2, 3)]


@dataclass
class OperatorStats:
    uses: int = 0
    new_best: int = 0
    improved: int = 0
    accepted: int = 0
    weight: float = 1.0
    """Weight at the end of the run."""


@dataclass(frozen=True)
class Snapshot:
    iteration: int
    seconds: float
    """Since the start of the run, construction included."""
    cost: float
    """Objective value."""
    distance: float
    vehicles: int
    unassigned: int


@dataclass
class AlnsStats:
    """What one ALNS run did, available as ``ALNS.last_stats`` after :meth:`ALNS.solve`."""

    iterations: int = 0
    seconds: float = 0.0
    stopped_by: str = ""
    """``time limit``, ``iteration limit`` or ``no improvement``."""
    initial: Snapshot | None = None
    best: Snapshot | None = None
    best_history: list[Snapshot] = field(default_factory=list)
    """The best solution each time it improved."""
    trace: list[tuple[int, float, float, float, float]] = field(default_factory=list)
    """Once per segment: (iteration, seconds, current cost, best cost, temperature)."""
    destroy: dict[str, OperatorStats] = field(default_factory=dict)
    repair: dict[str, OperatorStats] = field(default_factory=dict)


class ALNS:
    """Adaptive Large Neighborhood Search.

    The run starts from a construction (greedy insertion by default), optionally
    improved by local search, and stops at the first of ``time_limit``,
    ``max_iterations`` and ``max_no_improvement`` (iterations without a new best). With
    none of them set, it stops after 1000 iterations without improvement.

    Simulated annealing accepts a worse solution with probability ``exp(-delta / T)``.
    ``T`` starts where a solution ``start_worse`` (5%) longer than the initial one is
    accepted half the time and falls geometrically to ``end_ratio`` of that over
    ``cooling_iterations`` (or ``max_iterations`` when set), then stays there. The
    schedule depends on the iteration count, not on the clock, so a run is
    deterministic for a fixed seed: with a time limit only the stopping point varies.

    ``local_search`` runs M3 local search on every new best solution. Under the
    hierarchical objective it is not allowed to open new routes.
    """

    def __init__(
        self,
        *,
        hierarchical: bool = False,
        destroy: Sequence[DestroyOperator] | None = None,
        repair: Sequence[RepairOperator] | None = None,
        time_limit: float | None = None,
        max_iterations: int | None = None,
        max_no_improvement: int | None = None,
        segment: int = 100,
        reaction: float = 0.1,
        scores: tuple[float, float, float] = (33.0, 9.0, 13.0),
        start_worse: float = 0.05,
        end_ratio: float = 0.01,
        cooling_iterations: int = 2000,
        removal: tuple[int, float, int] = (4, 0.4, 100),
        noise: float = 0.025,
        local_search: bool = True,
        construction: Solver | None = None,
        name: str | None = None,
    ) -> None:
        self.hierarchical = hierarchical
        self.destroy = list(destroy) if destroy is not None else default_destroy()
        self.repair = list(repair) if repair is not None else default_repair()
        if not self.destroy or not self.repair:
            raise ValueError("ALNS needs at least one destroy and one repair operator")
        self.time_limit = time_limit
        self.max_iterations = max_iterations
        self.max_no_improvement = max_no_improvement
        self.segment = segment
        self.reaction = reaction
        self.scores = scores
        self.start_worse = start_worse
        self.end_ratio = end_ratio
        self.cooling_iterations = cooling_iterations
        self.removal = removal
        self.noise = noise
        self.local_search = local_search
        self.construction = construction if construction is not None else GreedyInsertion()
        self.name = name or ("alns-vehicles" if hierarchical else "alns")
        self.last_stats: AlnsStats | None = None

    def improve(self, sol: Working) -> Working:
        """Run local search on ``sol``; under the hierarchical objective, no new routes."""
        state = SearchState(
            sol.ev.instance,
            [route.route for route in sol.routes],
            allow_new_routes=not self.hierarchical,
            evaluator=sol.ev,
        )
        LocalSearch().improve(state)
        return Working(sol.ev, state.routes, sol.unassigned)

    def solve(
        self, instance: Instance, *, seed: int = 0, time_limit: float | None = None
    ) -> Solution:
        limits = [t for t in (time_limit, self.time_limit) if t is not None]
        run = _Run(self, instance, seed, min(limits) if limits else None)
        self.last_stats = run.stats
        return run.run()


class _Weights:
    """Roulette-wheel weights of one operator family, adapted once per segment."""

    def __init__(self, names: Sequence[str], reaction: float) -> None:
        self.names = list(names)
        self.reaction = reaction
        self.weights = [1.0] * len(names)
        self.score = [0.0] * len(names)
        self.uses = [0] * len(names)

    def draw(self, rng: random.Random) -> int:
        return rng.choices(range(len(self.weights)), self.weights)[0]

    def reward(self, k: int, score: float) -> None:
        self.score[k] += score
        self.uses[k] += 1

    def adapt(self) -> None:
        """Blend each weight with its average score over the segment, then reset."""
        for k, n in enumerate(self.uses):
            if n:
                self.weights[k] *= 1 - self.reaction
                self.weights[k] += self.reaction * self.score[k] / n
            # A weight never drops to zero, so every operator keeps being tried.
            self.weights[k] = max(self.weights[k], 0.01)
            self.score[k], self.uses[k] = 0.0, 0


class _Run:
    """The state of one ALNS run."""

    def __init__(self, alns: ALNS, instance: Instance, seed: int, limit: float | None) -> None:
        self.alns = alns
        self.started = time.perf_counter()
        self.deadline = None if limit is None else self.started + limit
        self.limit = limit
        self.max_no_improvement = alns.max_no_improvement
        if limit is None and alns.max_iterations is None and self.max_no_improvement is None:
            self.max_no_improvement = 1000
        self.instance = instance
        self.seed = seed
        ev = IncrementalEvaluator(instance)
        self.objective = Objective.for_instance(instance, hierarchical=alns.hierarchical)
        self.ctx = Context(ev, self.objective, random.Random(seed), noise=alns.noise)
        self.rng = self.ctx.rng
        self.destroy = _Weights([op.name for op in alns.destroy], alns.reaction)
        self.repair = _Weights([op.name for op in alns.repair], alns.reaction)
        self.stats = AlnsStats(
            destroy={op.name: OperatorStats() for op in alns.destroy},
            repair={op.name: OperatorStats() for op in alns.repair},
        )
        n = instance.nodes.n_orders
        q_min, q_fraction, q_cap = alns.removal
        self.q_low = min(q_min, n)
        self.q_high = max(self.q_low, min(q_cap, int(q_fraction * n)))

    def snapshot(self, sol: Working, iteration: int) -> Snapshot:
        return Snapshot(
            iteration,
            time.perf_counter() - self.started,
            sol.cost(self.objective),
            sol.distance,
            sol.vehicles,
            len(sol.unassigned),
        )

    def stop_reason(self, iteration: int, since_best: int) -> str | None:
        alns = self.alns
        if alns.max_iterations is not None and iteration >= alns.max_iterations:
            return "iteration limit"
        if self.max_no_improvement is not None and since_best >= self.max_no_improvement:
            return "no improvement"
        if self.deadline is not None and time.perf_counter() >= self.deadline:
            return "time limit"
        if self.instance.nodes.n_orders == 0:
            return "no improvement"
        return None

    def run(self) -> Solution:
        alns, stats, objective = self.alns, self.stats, self.objective
        start = alns.construction.solve(self.instance, seed=self.seed, time_limit=self.limit)
        current = Working.from_solution(self.ctx.ev, start)
        if alns.local_search:
            current = alns.improve(current)
        self.best = self.current = current
        self.best_cost = self.current_cost = current.cost(objective)
        stats.initial = stats.best = self.snapshot(current, 0)
        stats.best_history.append(stats.best)
        self.seen = {current.key()}
        self.iteration = 0

        horizon = alns.max_iterations or alns.cooling_iterations
        self.start_cooling(current, horizon)
        since_best = 0
        while (reason := self.stop_reason(self.iteration, since_best)) is None:
            since_best += 1
            if self.iterate() == "new_best":
                since_best = 0

        stats.stopped_by = reason
        for weights, ops in ((self.destroy, stats.destroy), (self.repair, stats.repair)):
            for name, w in zip(weights.names, weights.weights, strict=True):
                ops[name].weight = w
        stats.iterations = self.iteration
        stats.seconds = time.perf_counter() - self.started
        return self.best.to_solution()

    def start_cooling(self, sol: Working, horizon: int) -> None:
        """Start a temperature schedule from ``sol`` that cools over ``horizon`` iterations."""
        self.horizon = self.iteration + horizon
        self.cooling = self.alns.end_ratio ** (1 / horizon) if horizon > 0 else 1.0
        self.temperature = self.alns.start_worse * sol.distance / math.log(2) or 1e-9

    def iterate(self) -> str | None:
        """One destroy, repair and acceptance step; return the outcome as :meth:`accept`."""
        alns, stats, rng = self.alns, self.stats, self.rng
        self.iteration += 1
        d, r = self.destroy.draw(rng), self.repair.draw(rng)
        candidate = self.current.copy()
        q = rng.randint(self.q_low, self.q_high)
        candidate.remove(alns.destroy[d](candidate, self.ctx, q))
        alns.repair[r](candidate, self.ctx)
        cost = candidate.cost(self.objective)
        outcome = self.accept(cost)
        score = self.score(outcome, candidate)
        if outcome == "new_best":
            candidate, cost = self.new_best(candidate, cost)
            self.best, self.best_cost = candidate, cost
        if outcome is not None:
            self.current, self.current_cost = candidate, cost
        for weights, k, ops in (
            (self.destroy, d, stats.destroy),
            (self.repair, r, stats.repair),
        ):
            weights.reward(k, score)
            op = ops[weights.names[k]]
            op.uses += 1
            if outcome is not None:
                setattr(op, outcome, getattr(op, outcome) + 1)
        if self.iteration % alns.segment == 0:
            self.destroy.adapt()
            self.repair.adapt()
            elapsed = time.perf_counter() - self.started
            stats.trace.append(
                (self.iteration, elapsed, self.current_cost, self.best_cost, self.temperature)
            )
        if self.iteration < self.horizon:
            self.temperature *= self.cooling
        return outcome

    def accept(self, cost: float) -> str | None:
        """Judge a candidate of ``cost``: ``new_best``, ``improved``, ``accepted`` or None."""
        if cost < self.best_cost - IMPROVEMENT:
            return "new_best"
        if cost < self.current_cost - IMPROVEMENT:
            return "improved"
        if self.rng.random() < math.exp(-(cost - self.current_cost) / self.temperature):
            return "accepted"
        return None

    def new_best(self, candidate: Working, cost: float) -> tuple[Working, float]:
        """Polish a new best solution by local search and record it."""
        if self.alns.local_search:
            candidate = self.alns.improve(candidate)
            cost = candidate.cost(self.objective)
        self.stats.best = self.snapshot(candidate, self.iteration)
        self.stats.best_history.append(self.stats.best)
        return candidate, cost

    def score(self, outcome: str | None, candidate: Working) -> float:
        """Segment score: new best always counts; the others only for unseen solutions."""
        key = candidate.key()
        new = key not in self.seen
        self.seen.add(key)
        if outcome == "new_best":
            return self.alns.scores[0]
        if outcome is None or not new:
            return 0.0
        return self.alns.scores[1] if outcome == "improved" else self.alns.scores[2]
