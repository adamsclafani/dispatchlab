"""The solver protocol and helpers shared by all solvers."""

from collections.abc import Iterable, Sequence
from typing import Protocol

from dispatchlab.instance import Instance
from dispatchlab.models import Route, Solution


class Solver(Protocol):
    """Anything that turns an :class:`Instance` into a :class:`Solution`."""

    name: str

    def solve(
        self, instance: Instance, *, seed: int = 0, time_limit: float | None = None
    ) -> Solution:
        """Solve ``instance``. ``time_limit`` is in seconds of wall-clock time."""
        ...


def build_solution(
    instance: Instance, routes: Sequence[Sequence[int]], unassigned: Iterable[int]
) -> Solution:
    """Convert internal node routes (one per driver, by position) to a :class:`Solution`.

    Empty routes are left out. Unassigned orders are listed in problem order.
    """
    idx = instance.nodes
    return Solution(
        routes=tuple(
            Route(driver_id=idx.problem.drivers[d].id, stops=tuple(map(idx.stop_for, nodes)))
            for d, nodes in enumerate(routes)
            if nodes
        ),
        unassigned=tuple(idx.problem.orders[o].id for o in sorted(unassigned)),
    )
