"""Construction heuristics, local search, ALNS and the OR-Tools adapter."""

from collections.abc import Callable

from dispatchlab.solvers.alns import ALNS
from dispatchlab.solvers.base import Given, Solver, build_solution
from dispatchlab.solvers.greedy import GreedyInsertion, insert_orders
from dispatchlab.solvers.localsearch.search import LocalSearch, Mode
from dispatchlab.solvers.ortools import OrTools

SOLVERS: dict[str, Callable[[], Solver]] = {
    GreedyInsertion.name: GreedyInsertion,
    "ls": LocalSearch,
    "ls-best": lambda: LocalSearch(mode=Mode.BEST),
    "alns": ALNS,
    "alns-vehicles": lambda: ALNS(hierarchical=True),
    "ortools": OrTools,
    "ortools-vehicles": lambda: OrTools(hierarchical=True),
}
"""Solver factories by name, as used by the CLI."""


def get_solver(name: str) -> Solver:
    try:
        return SOLVERS[name]()
    except KeyError:
        known = ", ".join(sorted(SOLVERS))
        raise ValueError(f"unknown solver {name!r}; choose from: {known}") from None


__all__ = [
    "ALNS",
    "SOLVERS",
    "Given",
    "GreedyInsertion",
    "LocalSearch",
    "OrTools",
    "Solver",
    "build_solution",
    "get_solver",
    "insert_orders",
]
