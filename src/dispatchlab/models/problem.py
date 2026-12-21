"""A complete problem instance: the orders to serve and the fleet available to serve them."""

from collections import Counter
from collections.abc import Iterable
from functools import cached_property
from pathlib import Path
from typing import Literal, Self

from pydantic import model_validator

from dispatchlab.models.entities import Driver, Order, Vehicle
from dispatchlab.models.primitives import AnyLocation, DomainModel, PlanarLocation

BreakPolicy = Literal["flexible", "earliest"]


def _repeated(ids: Iterable[str]) -> list[str]:
    return sorted(item for item, n in Counter(ids).items() if n > 1)


class Problem(DomainModel):
    """A PDPTW instance. Validation guarantees unique IDs and a consistent fleet."""

    name: str = "unnamed"
    orders: tuple[Order, ...]
    vehicles: tuple[Vehicle, ...]
    drivers: tuple[Driver, ...]
    break_policy: BreakPolicy = "flexible"
    """Where drivers take their breaks: anywhere that keeps the route feasible
    (``"flexible"``) or as early as possible (``"earliest"``). See docs/conventions.md."""

    @model_validator(mode="after")
    def _check_references(self) -> Self:
        errors: list[str] = []
        for label, ids in (
            ("order", [o.id for o in self.orders]),
            ("vehicle", [v.id for v in self.vehicles]),
            ("driver", [d.id for d in self.drivers]),
        ):
            if repeated := _repeated(ids):
                errors.append(f"duplicate {label} ids: {repeated}")

        vehicle_ids = {v.id for v in self.vehicles}
        unknown = sorted({d.vehicle_id for d in self.drivers} - vehicle_ids)
        if unknown:
            errors.append(f"drivers reference unknown vehicles: {unknown}")
        if shared := _repeated(d.vehicle_id for d in self.drivers):
            errors.append(f"vehicles assigned to more than one driver: {shared}")
        driver_ids = {d.id for d in self.drivers}
        pinned = {o.driver_id for o in self.orders if o.driver_id is not None}
        if unknown := sorted(pinned - driver_ids):
            errors.append(f"orders pinned to unknown drivers: {unknown}")
        if len({type(loc) for loc in self.locations()}) > 1:
            errors.append("problem mixes lat/lon and x/y locations; use one kind throughout")

        if errors:
            raise ValueError("; ".join(errors))
        return self

    def locations(self) -> list[AnyLocation]:
        """Every location in the problem: depots first, then pickups and deliveries."""
        out: list[AnyLocation] = []
        for d in self.drivers:
            out += [d.start_location, d.return_location]
        for o in self.orders:
            out += [o.pickup, o.delivery]
        return out

    @property
    def is_planar(self) -> bool:
        """True when the problem uses x/y coordinates rather than latitude and longitude."""
        locations = self.locations()
        return bool(locations) and isinstance(locations[0], PlanarLocation)

    # Lookups. cached_property writes straight to the instance __dict__, which is
    # compatible with frozen pydantic models.

    @cached_property
    def _orders_by_id(self) -> dict[str, Order]:
        return {o.id: o for o in self.orders}

    @cached_property
    def _vehicles_by_id(self) -> dict[str, Vehicle]:
        return {v.id: v for v in self.vehicles}

    @cached_property
    def _drivers_by_id(self) -> dict[str, Driver]:
        return {d.id: d for d in self.drivers}

    def order(self, order_id: str) -> Order:
        return self._orders_by_id[order_id]

    def vehicle(self, vehicle_id: str) -> Vehicle:
        return self._vehicles_by_id[vehicle_id]

    def driver(self, driver_id: str) -> Driver:
        return self._drivers_by_id[driver_id]

    def vehicle_of(self, driver_id: str) -> Vehicle:
        return self.vehicle(self.driver(driver_id).vehicle_id)

    @classmethod
    def from_json_file(cls, path: str | Path) -> Self:
        return cls.model_validate_json(Path(path).read_bytes())

    def to_json_file(self, path: str | Path) -> None:
        Path(path).write_text(self.model_dump_json(indent=2) + "\n", encoding="utf-8")
