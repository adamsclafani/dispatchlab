"""Value types shared across the domain model.

Conventions (see docs/conventions.md):

* Time is measured in seconds from the start of the planning horizon (t = 0).
* Distances are in meters, weights in kilograms, volumes in cubic meters. Planar
  problems (x/y coordinates) use whatever unit their coordinates are in.
* All models are immutable; solvers keep their own mutable working state.
"""

from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

EPS = 1e-6
"""Tolerance for floating-point comparisons of times and loads."""

Seconds = Annotated[float, Field(ge=0, allow_inf_nan=False)]
"""A non-negative duration or instant, in seconds relative to the horizon start."""

Identifier = Annotated[str, Field(min_length=1)]
"""A non-empty identifier, unique within its collection."""


class DomainModel(BaseModel):
    """Base class for all dispatchlab models: immutable and strict about unknown fields."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class Location(DomainModel):
    """A point on the earth in WGS84 decimal degrees."""

    lat: Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
    lon: Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]

    def coords(self) -> tuple[float, float]:
        return (self.lat, self.lon)


class PlanarLocation(DomainModel):
    """A point on a flat plane, in arbitrary units.

    Academic benchmarks such as Li & Lim use planar coordinates with Euclidean
    distances. A problem uses either :class:`Location` or :class:`PlanarLocation`
    throughout, never a mix.
    """

    x: Annotated[float, Field(allow_inf_nan=False)]
    y: Annotated[float, Field(allow_inf_nan=False)]

    def coords(self) -> tuple[float, float]:
        return (self.x, self.y)


AnyLocation = Location | PlanarLocation
"""Either kind of location. In JSON, ``{"lat", "lon"}`` or ``{"x", "y"}``."""


class TimeWindow(DomainModel):
    """A closed interval ``[start, end]`` during which service may begin."""

    start: Seconds
    end: Seconds

    @model_validator(mode="after")
    def _check_bounds(self) -> Self:
        if self.end < self.start:
            raise ValueError(f"time window ends ({self.end}) before it starts ({self.start})")
        return self

    @property
    def width(self) -> float:
        return self.end - self.start

    def contains(self, t: float) -> bool:
        return self.start <= t <= self.end

    def contains_window(self, other: "TimeWindow") -> bool:
        return self.start <= other.start and other.end <= self.end


class Load(DomainModel):
    """A two-dimensional quantity: used both for order sizes and vehicle capacities."""

    weight_kg: Annotated[float, Field(ge=0, allow_inf_nan=False)] = 0.0
    volume_m3: Annotated[float, Field(ge=0, allow_inf_nan=False)] = 0.0

    def __add__(self, other: "Load") -> "Load":
        return Load(
            weight_kg=self.weight_kg + other.weight_kg,
            volume_m3=self.volume_m3 + other.volume_m3,
        )

    def fits_within(self, capacity: "Load") -> bool:
        return self.weight_kg <= capacity.weight_kg and self.volume_m3 <= capacity.volume_m3
