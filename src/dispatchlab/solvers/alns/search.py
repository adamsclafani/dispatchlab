"""Adaptive Large Neighborhood Search (Ropke and Pisinger, 2006) for the PDPTW.

Each iteration removes some orders from the current solution with a destroy operator,
reinserts them with a repair operator, and accepts or rejects the result by simulated
annealing. Operators are drawn by roulette wheel; their weights adapt every segment to
how often they produced new best, improving or accepted solutions.
"""

import math
import random
import time
from collections.abc import Callable, Sequence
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
class FleetStats:
    """What the fleet-minimization stage did."""

    attempts: int = 0
    """Routes removed to search for a home for their orders."""
    removed: int = 0
    """Attempts that succeeded, each saving a vehicle."""
    iterations: int = 0
    seconds: float = 0.0
    """Since the start of the run, construction included."""
    stopped_by: str = ""
    """``budget``, ``one vehicle`` or ``every route failed``."""


@dataclass(frozen=True)
class Reheat:
    """A restart of the temperature schedule from the best solution."""

    iteration: int
    reason: str
    """``vehicle saved`` or ``no improvement``."""
    temperature: float
    """The new start temperature."""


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
    """Once per segment: (iteration, seconds, current cost, best cost, temperature).
    Entries up to ``fleet.iterations`` belong to the fleet stage, whose costs are those
    of the partial solution being searched."""
    fleet: FleetStats | None = None
    """The fleet-minimization stage, under the hierarchical objective."""
    reheats: list[Reheat] = field(default_factory=list)
    """Restarts of the temperature schedule, under the hierarchical objective."""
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

    Under the hierarchical objective the run starts with a fleet-minimization stage
    (Ropke and Pisinger, 2006): it removes the route with the fewest orders, caps the
    fleet at the vehicles left, and searches until the removed orders fit again, then
    repeats. An attempt fails after ``fleet_patience`` iterations without fewer
    unassigned orders; the next one then removes another route, chosen at random,
    until every route has failed. The stage gets at most ``fleet_share`` of
    the time limit and of ``max_iterations``; the rest goes to the usual search, which
    starts from the stage's result with a fresh temperature schedule.

    Also under the hierarchical objective, the search reheats: it restarts the
    temperature schedule from the best solution when that solution saves a vehicle
    (``reheat_on_vehicle``; in the fleet stage, before the attempt after a success) and,
    in the distance stage, after ``reheat_after`` iterations without a new best or
    reheat (off by default). A saved vehicle usually leaves long routes, and a cold
    search rarely shortens them. A reheat after a saved vehicle cools over the usual
    horizon; one after no improvement cools over ``reheat_after`` iterations, so the
    search settles again before the next.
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
        fleet_share: float = 0.5,
        fleet_patience: int = 1000,
        reheat_on_vehicle: bool = False,
        reheat_after: int | None = None,
        construction: Solver | None = None,
        name: str | None = None,
    ) -> None:
        if not 0.0 <= fleet_share <= 1.0:
            raise ValueError("fleet_share must be between 0 and 1")
        if reheat_after is not None and reheat_after < 1:
            raise ValueError("reheat_after must be at least 1")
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
        self.fleet_share = fleet_share
        self.fleet_patience = fleet_patience
        self.reheat_on_vehicle = reheat_on_vehicle
        self.reheat_after = reheat_after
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
        self.in_fleet_stage = False
        if alns.hierarchical and alns.fleet_share > 0:
            self.fleet_stage()

        self.start_cooling(self.best, self.horizon_from(alns.max_iterations))
        reheat_on_vehicle = alns.hierarchical and alns.reheat_on_vehicle
        reheat_after = alns.reheat_after if alns.hierarchical else None
        vehicles = self.best.vehicles
        since_best = since_reheat = 0
        while (reason := self.stop_reason(self.iteration, since_best)) is None:
            since_best += 1
            since_reheat += 1
            if self.iterate() == "new_best":
                since_best = since_reheat = 0
                if reheat_on_vehicle and self.best.vehicles < vehicles:
                    self.reheat("vehicle saved", alns.max_iterations)
                vehicles = self.best.vehicles
            elif reheat_after is not None and since_reheat >= reheat_after:
                self.reheat("no improvement", alns.max_iterations, reheat_after)
                since_reheat = 0

        stats.stopped_by = reason
        for weights, ops in ((self.destroy, stats.destroy), (self.repair, stats.repair)):
            for name, w in zip(weights.names, weights.weights, strict=True):
                ops[name].weight = w
        stats.iterations = self.iteration
        stats.seconds = time.perf_counter() - self.started
        return self.best.to_solution()

    def fleet_stage(self) -> None:
        """Remove one route at a time and search until its orders fit in the rest.

        Each success replaces the best solution, which has a vehicle fewer and as many
        unassigned orders as before. After a failure the next attempt removes another
        route of the same solution. The stage ends when every route has failed, at its
        share of the budget, or when one vehicle is left.
        """
        alns = self.alns
        fleet_iterations = (
            None if alns.max_iterations is None else int(alns.fleet_share * alns.max_iterations)
        )
        fleet_deadline = (
            None if self.limit is None else self.started + alns.fleet_share * self.limit
        )

        def over_budget() -> bool:
            if fleet_iterations is not None and self.iteration >= fleet_iterations:
                return True
            if fleet_deadline is not None and time.perf_counter() >= fleet_deadline:
                return True
            return self.stop_reason(self.iteration, 0) is not None

        fleet = self.stats.fleet = FleetStats()
        complete, complete_cost = self.best, self.best_cost
        self.start_cooling(complete, fleet_iterations or alns.cooling_iterations)
        self.in_fleet_stage = True
        saved = False
        tried: set[int] = set()
        while True:
            if complete.vehicles <= 1:
                fleet.stopped_by = "one vehicle"
                break
            if over_budget():
                fleet.stopped_by = "budget"
                break
            r = self.route_to_remove(complete, tried)
            if r is None:
                fleet.stopped_by = "every route failed"
                break
            if saved and alns.reheat_on_vehicle:
                self.best, self.best_cost = complete, complete_cost
                self.reheat("vehicle saved", fleet_iterations)
            tried.add(r)
            fleet.attempts += 1
            saved = self.attempt(complete, r, over_budget)
            if saved:
                complete, complete_cost = self.record_best(self.best, self.best_cost)
                tried = set()
                fleet.removed += 1
        fleet.iterations = self.iteration
        fleet.seconds = time.perf_counter() - self.started
        self.in_fleet_stage = False
        self.ctx.max_vehicles = None
        self.best = self.current = complete
        self.best_cost = self.current_cost = complete_cost
        self.destroy = _Weights(self.destroy.names, alns.reaction)
        self.repair = _Weights(self.repair.names, alns.reaction)

    def attempt(self, complete: Working, r: int, over_budget: Callable[[], bool]) -> bool:
        """Remove route ``r`` of ``complete`` and search with the fleet capped at the
        vehicles left until its orders fit; whether they did. The attempt gives up after
        ``fleet_patience`` iterations without fewer unassigned orders, or when
        ``over_budget()``. ``self.best`` is the attempt's best solution."""
        idx = self.instance.nodes
        target = len(complete.unassigned)
        partial = complete.copy()
        partial.remove(idx.order[n] for n in complete.routes[r].path[1:-1] if not n & 1)
        self.ctx.max_vehicles = partial.vehicles
        self.best = self.current = partial
        self.best_cost = self.current_cost = partial.cost(self.objective)
        lowest, since = len(partial.unassigned), 0
        while len(self.best.unassigned) > target:
            if since >= self.alns.fleet_patience or over_budget():
                return False
            self.iterate()
            if len(self.best.unassigned) < lowest:
                lowest, since = len(self.best.unassigned), 0
            else:
                since += 1
        return True

    def route_to_remove(self, sol: Working, tried: set[int]) -> int | None:
        """The route with the fewest stops, ties broken at random; after a failed
        attempt, a random route not tried yet, or None when every route was tried."""
        sizes = {r: len(route) for r, route in enumerate(sol.routes) if len(route)}
        if not tried:
            fewest = min(sizes.values())
            return self.rng.choice([r for r, n in sizes.items() if n == fewest])
        left = [r for r in sizes if r not in tried]
        return self.rng.choice(left) if left else None

    def start_cooling(self, sol: Working, horizon: int) -> None:
        """Start a temperature schedule from ``sol`` that cools over ``horizon`` iterations."""
        self.horizon = self.iteration + horizon
        self.cooling = self.alns.end_ratio ** (1 / horizon) if horizon > 0 else 1.0
        self.temperature = self.alns.start_worse * sol.distance / math.log(2) or 1e-9

    def horizon_from(self, end: int | None) -> int:
        """Iterations to cool over: up to ``end`` (an iteration count) when given,
        otherwise ``cooling_iterations``."""
        return self.alns.cooling_iterations if end is None else end - self.iteration

    def reheat(self, reason: str, end: int | None, horizon: int | None = None) -> None:
        """Restart the temperature schedule from the best solution and record it. The
        schedule cools over ``horizon`` iterations when given, but never past ``end``."""
        self.current, self.current_cost = self.best, self.best_cost
        left = self.horizon_from(end)
        self.start_cooling(self.best, left if horizon is None else min(horizon, left))
        self.stats.reheats.append(Reheat(self.iteration, reason, self.temperature))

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
            if not self.in_fleet_stage:  # fleet-stage bests are partial until they succeed
                candidate, cost = self.record_best(candidate, cost)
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

    def record_best(self, candidate: Working, cost: float) -> tuple[Working, float]:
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
