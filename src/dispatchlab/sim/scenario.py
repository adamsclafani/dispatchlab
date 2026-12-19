"""Simulation scenarios: a problem plus a model of how travel times differ from the plan."""

import json
import math
import random
from pathlib import Path
from typing import Annotated, Any, Self

from pydantic import Field, model_validator

from dispatchlab.models import Problem
from dispatchlab.models.primitives import DomainModel

NonNegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class DelayModel(DomainModel):
    """Random differences between planned and actual travel times.

    A leg's actual time is its planned time times a log-normal factor with mean 1 and
    log standard deviation ``spread``. With probability ``incident_rate`` an incident
    adds a uniform number of minutes from ``incident_minutes`` (in time units of the
    problem, so 60 * minutes for planar benchmarks too). Legs of zero length are never
    delayed.

    The draws for a leg depend only on the seed and the leg's two node numbers in the
    original problem, never on the order in which legs are driven. Every policy run on
    the same scenario and seed therefore meets the same delay on the same leg, which
    keeps policy comparisons fair (common random numbers).
    """

    spread: NonNegative = 0.0
    incident_rate: Annotated[float, Field(ge=0, le=1)] = 0.0
    incident_minutes: tuple[NonNegative, NonNegative] = (10.0, 30.0)

    @model_validator(mode="after")
    def _check_range(self) -> Self:
        low, high = self.incident_minutes
        if high < low:
            raise ValueError("incident_minutes must be (low, high) with low <= high")
        return self

    @property
    def is_exact(self) -> bool:
        """True when travel always takes exactly the planned time."""
        return self.spread == 0 and self.incident_rate == 0

    def travel_time(self, planned: float, seed: int, origin: int, destination: int) -> float:
        """Actual travel time of the leg ``origin -> destination`` (original node numbers)."""
        if self.is_exact or planned <= 0:
            return planned
        rnd = random.Random(f"{seed}:{origin}:{destination}")
        factor = math.exp(rnd.gauss(-(self.spread**2) / 2, self.spread)) if self.spread else 1.0
        actual = planned * factor
        if rnd.random() < self.incident_rate:
            actual += 60 * rnd.uniform(*self.incident_minutes)
        return actual


class Scenario(DomainModel):
    """What the simulator replays: the problem, with release times, and the delays."""

    problem: Problem
    delays: DelayModel = DelayModel()

    @classmethod
    def from_json_file(cls, path: str | Path) -> Self:
        """Read a scenario, or a plain problem file (which then has no delays)."""
        raw: Any = json.loads(Path(path).read_bytes())
        if isinstance(raw, dict) and "orders" in raw:
            raw = {"problem": raw}
        return cls.model_validate(raw)

    def to_json_file(self, path: str | Path) -> None:
        Path(path).write_text(self.model_dump_json(indent=2) + "\n", encoding="utf-8")
