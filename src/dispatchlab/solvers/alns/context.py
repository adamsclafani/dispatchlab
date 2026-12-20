"""Per-run data shared by the ALNS operators."""

import random
from dataclasses import dataclass, field

from dispatchlab.feasibility import IncrementalEvaluator
from dispatchlab.instance import Instance
from dispatchlab.solvers.alns.solution import Objective


@dataclass
class Context:
    """The instance, objective and random source of one ALNS run."""

    ev: IncrementalEvaluator
    objective: Objective
    rng: random.Random
    noise: float = 0.025
    """Noise added to insertion costs by noisy repairs, as a fraction of the longest leg."""
    max_vehicles: int | None = None
    """Repairs open no route beyond this many vehicles; None for no cap."""
    max_dist: float = field(init=False)
    group: tuple[int, ...] = field(init=False)
    """For each driver, the first driver identical to it (same depots, shift, breaks and
    capacity). Their empty routes are interchangeable, so repairs try only one."""

    def __post_init__(self) -> None:
        instance = self.ev.instance
        self.max_dist = float(instance.matrix.distance.max()) if instance.nodes.size else 0.0
        self.group = driver_groups(instance)

    @property
    def instance(self) -> Instance:
        return self.ev.instance


def driver_groups(instance: Instance) -> tuple[int, ...]:
    problem = instance.problem
    first: dict[object, int] = {}
    out = []
    for r, drv in enumerate(problem.drivers):
        signature = (
            drv.start_location,
            drv.return_location,
            drv.shift,
            drv.breaks,
            problem.vehicle(drv.vehicle_id).capacity,
        )
        out.append(first.setdefault(signature, r))
    return tuple(out)
