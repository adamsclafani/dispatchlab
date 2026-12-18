"""The local search driver: variable neighborhood descent on top of a construction."""

import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from dispatchlab.instance import Instance
from dispatchlab.models import Solution
from dispatchlab.solvers.base import Solver
from dispatchlab.solvers.greedy import GreedyInsertion
from dispatchlab.solvers.localsearch.operators import (
    CrossExchange,
    Operator,
    PairRelocate,
    PairSwap,
    StopRelocate,
    TwoOpt,
)
from dispatchlab.solvers.localsearch.state import Bound, Move, SearchState

OPERATORS: dict[str, Callable[[], Operator]] = {
    TwoOpt.name: TwoOpt,
    StopRelocate.name: StopRelocate,
    PairRelocate.name: PairRelocate,
    CrossExchange.name: CrossExchange,
    PairSwap.name: PairSwap,
}
"""Operator factories by name."""

DEFAULT_OPERATORS = ("2opt", "stop", "relocate", "cross", "swap")
"""Cheap intra-route neighborhoods first, then the larger inter-route ones."""

MIN_IMPROVEMENT = 1e-6
"""A move must shorten the total distance by more than this to be applied."""


class Mode(StrEnum):
    FIRST = "first"
    """Apply the first improving move an operator finds."""
    BEST = "best"
    """Scan the whole neighborhood and apply its best move."""


@dataclass
class SearchStats:
    """What one run of :meth:`LocalSearch.improve` did."""

    initial_distance: float
    final_distance: float = 0.0
    iterations: int = 0
    moves: Counter[str] = field(default_factory=Counter)
    """Moves applied, by operator name."""
    stopped_by: str = "local optimum"
    """``local optimum``, ``time limit`` or ``iteration limit``."""


class LocalSearch:
    """Improve a construction's solution with neighborhood moves until none helps.

    The search is a variable neighborhood descent. Operators are tried in the given
    order; the first one that finds an improving move has it applied, and the search
    starts again from the first operator. It stops when no operator improves the total
    distance (a local optimum for all of them), or at the iteration or time limit.

    The time limit covers the construction too. It is checked between moves, so one
    neighborhood scan can run past it. The result is deterministic: ``seed`` is only
    passed on to the construction.
    """

    uses_seed = False
    """The result does not depend on the seed, so benchmarks run it once."""

    def __init__(
        self,
        operators: Sequence[str | Operator] = DEFAULT_OPERATORS,
        *,
        mode: Mode | str = Mode.FIRST,
        max_iterations: int | None = None,
        time_limit: float | None = None,
        construction: Solver | None = None,
        name: str | None = None,
    ) -> None:
        self.operators = [self._operator(op) for op in operators]
        if not self.operators:
            raise ValueError("local search needs at least one operator")
        self.mode = Mode(mode)
        self.max_iterations = max_iterations
        self.time_limit = time_limit
        self.construction = construction if construction is not None else GreedyInsertion()
        self.name = name or ("ls" if self.mode is Mode.FIRST else f"ls-{self.mode.value}")

    @staticmethod
    def _operator(op: str | Operator) -> Operator:
        if not isinstance(op, str):
            return op
        try:
            return OPERATORS[op]()
        except KeyError:
            known = ", ".join(OPERATORS)
            raise ValueError(f"unknown operator {op!r}; choose from: {known}") from None

    def solve(
        self, instance: Instance, *, seed: int = 0, time_limit: float | None = None
    ) -> Solution:
        started = time.perf_counter()
        limits = [t for t in (time_limit, self.time_limit) if t is not None]
        limit = min(limits) if limits else None
        solution = self.construction.solve(instance, seed=seed, time_limit=limit)
        state = SearchState.from_solution(instance, solution)
        self.improve(state, deadline=None if limit is None else started + limit)
        return state.to_solution()

    def improve(self, state: SearchState, *, deadline: float | None = None) -> SearchStats:
        """Apply improving moves to ``state`` in place. ``deadline`` is a perf_counter time."""
        stats = SearchStats(initial_distance=state.distance)
        k = 0
        while k < len(self.operators):
            if self.max_iterations is not None and stats.iterations >= self.max_iterations:
                stats.stopped_by = "iteration limit"
                break
            if deadline is not None and time.perf_counter() >= deadline:
                stats.stopped_by = "time limit"
                break
            operator = self.operators[k]
            move = self._find(operator, state)
            if move is None:
                k += 1
                continue
            state.apply(move)
            stats.iterations += 1
            stats.moves[operator.name] += 1
            k = 0
        stats.final_distance = state.distance
        return stats

    def _find(self, operator: Operator, state: SearchState) -> Move | None:
        bound = Bound(-MIN_IMPROVEMENT)
        if self.mode is Mode.FIRST:
            return next(operator.moves(state, bound), None)
        best = None
        for move in operator.moves(state, bound):
            best = move
            bound.value = move.delta  # later moves must beat it
        return best
