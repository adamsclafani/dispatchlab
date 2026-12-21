"""The things being dispatched (orders) and the resources doing it (drivers, vehicles)."""

from typing import Annotated, Self

from pydantic import Field, model_validator

from dispatchlab.models.primitives import (
    EPS,
    AnyLocation,
    DomainModel,
    Identifier,
    Load,
    Seconds,
    TimeWindow,
)


class Order(DomainModel):
    """A paired pickup and delivery that must be served by the same vehicle, pickup first."""

    id: Identifier
    pickup: AnyLocation
    delivery: AnyLocation
    pickup_window: TimeWindow
    delivery_window: TimeWindow
    pickup_service_time: Seconds = 0.0
    delivery_service_time: Seconds = 0.0
    load: Load = Load()
    release_time: Seconds = 0.0
    """When the order becomes known to the dispatcher. 0 for orders known up front."""
    driver_id: Identifier | None = None
    """The only driver allowed to serve this order, or ``None`` for any driver. The
    simulator pins orders that are already on board to their driver."""

    @model_validator(mode="after")
    def _check_windows(self) -> Self:
        if self.delivery_window.end < self.pickup_window.start:
            raise ValueError(
                f"order {self.id!r}: delivery window closes before pickup window opens"
            )
        if self.release_time > self.pickup_window.end:
            raise ValueError(f"order {self.id!r}: released after its pickup window has closed")
        return self


class Vehicle(DomainModel):
    """A vehicle with a weight and volume capacity."""

    id: Identifier
    capacity: Load


class Break(DomainModel):
    """A mandatory driver break that must start inside ``window`` and last ``duration``."""

    window: TimeWindow
    duration: Annotated[float, Field(gt=0, allow_inf_nan=False)]


class Driver(DomainModel):
    """A driver operating one vehicle during a shift, starting and ending at fixed depots."""

    id: Identifier
    vehicle_id: Identifier
    start_location: AnyLocation
    end_location: AnyLocation | None = None
    """Where the shift ends. ``None`` means the driver returns to ``start_location``."""
    shift: TimeWindow
    breaks: tuple[Break, ...] = ()

    @model_validator(mode="after")
    def _check_breaks(self) -> Self:
        for brk in self.breaks:
            if not self.shift.contains_window(brk.window):
                raise ValueError(f"driver {self.id!r}: break window lies outside the shift")
        # Breaks are taken in order of window start (ties as given), so each must be able
        # to start inside its window after the ones before it; otherwise every route of
        # the driver misses a break.
        done = self.shift.start
        for number in sorted(range(len(self.breaks)), key=lambda b: self.breaks[b].window.start):
            brk = self.breaks[number]
            start = max(done, brk.window.start)
            if start > brk.window.end + EPS:
                raise ValueError(
                    f"driver {self.id!r}: break {number + 1} cannot start inside its window "
                    f"after the breaks before it, which end at {done:g} s at the earliest"
                )
            done = start + brk.duration
        return self

    @property
    def return_location(self) -> AnyLocation:
        return self.end_location if self.end_location is not None else self.start_location
