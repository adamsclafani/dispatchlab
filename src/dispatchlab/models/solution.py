"""Solver output: one route per driver plus the orders that could not be assigned.

These models are the exchange format for solutions (JSON in, JSON out). Solvers work on
their own array-based representation internally and convert at the boundary.
"""

from collections import Counter
from enum import StrEnum
from typing import Self

from pydantic import model_validator

from dispatchlab.models.primitives import DomainModel, Identifier


class StopKind(StrEnum):
    PICKUP = "pickup"
    DELIVERY = "delivery"


class Stop(DomainModel):
    """A visit to the pickup or delivery location of one order."""

    order_id: Identifier
    kind: StopKind


class Route(DomainModel):
    """The ordered stops of a single driver. Depot start and end are implicit."""

    driver_id: Identifier
    stops: tuple[Stop, ...] = ()

    @property
    def is_empty(self) -> bool:
        return not self.stops

    def order_ids(self) -> frozenset[str]:
        return frozenset(stop.order_id for stop in self.stops)


class Solution(DomainModel):
    """A set of routes and the orders left unassigned.

    Only structural sanity is checked here. Whether a solution actually respects time
    windows, capacities and precedence is the job of :mod:`dispatchlab.feasibility`.
    """

    routes: tuple[Route, ...] = ()
    unassigned: tuple[Identifier, ...] = ()

    @model_validator(mode="after")
    def _check_unique_drivers(self) -> Self:
        counts = Counter(route.driver_id for route in self.routes)
        repeated = sorted(driver for driver, n in counts.items() if n > 1)
        if repeated:
            raise ValueError(f"drivers with more than one route: {repeated}")
        return self

    def route_for(self, driver_id: str) -> Route | None:
        return next((r for r in self.routes if r.driver_id == driver_id), None)

    def assigned_order_ids(self) -> frozenset[str]:
        return frozenset().union(*(route.order_ids() for route in self.routes))
