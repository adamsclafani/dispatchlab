"""Builders for small, hand-checkable test problems.

Locations live on a line: only ``lon`` matters. :class:`LineProvider` makes travel
take exactly 1000 seconds (and 1000 meters) per unit of longitude, so a stop at
``lon=0.1`` is 100 s from the depot at ``lon=0``.
"""

from collections.abc import Sequence
from typing import Any

import numpy as np

from dispatchlab.instance import Instance
from dispatchlab.matrix import TravelMatrix
from dispatchlab.models import AnyLocation, Break, BreakPolicy, Problem, TimeWindow


class LineProvider:
    def build(self, locations: Sequence[AnyLocation]) -> TravelMatrix:
        x = np.array([loc.coords()[1] for loc in locations]) * 1000
        d = np.abs(x[:, None] - x[None, :])
        return TravelMatrix(distance=d, duration=d.copy())

    def cache_key(self) -> str:
        return "line"


def at(x: float) -> dict[str, float]:
    return {"lat": 0.0, "lon": x}


def order(
    oid: str,
    pickup: float,
    delivery: float,
    *,
    pw: tuple[float, float] = (0, 10_000),
    dw: tuple[float, float] = (0, 10_000),
    **extra: Any,
) -> dict[str, Any]:
    return {
        "id": oid,
        "pickup": at(pickup),
        "delivery": at(delivery),
        "pickup_window": {"start": pw[0], "end": pw[1]},
        "delivery_window": {"start": dw[0], "end": dw[1]},
        **extra,
    }


def driver(
    did: str,
    *,
    depot: float = 0.0,
    shift: tuple[float, float] = (0, 10_000),
    breaks: Sequence[tuple[float, float, float]] = (),
    **extra: Any,
) -> dict[str, Any]:
    return {
        "id": did,
        "vehicle_id": f"v-{did}",
        "start_location": at(depot),
        "shift": {"start": shift[0], "end": shift[1]},
        "breaks": [{"window": {"start": a, "end": b}, "duration": dur} for a, b, dur in breaks],
        **extra,
    }


def problem(
    orders: Sequence[dict[str, Any]],
    drivers: Sequence[dict[str, Any]] | None = None,
    capacity: tuple[float, float] = (100.0, 10.0),
    break_policy: BreakPolicy | None = None,
) -> Problem:
    drivers = list(drivers) if drivers is not None else [driver("d1")]
    vehicles = [
        {"id": d["vehicle_id"], "capacity": {"weight_kg": capacity[0], "volume_m3": capacity[1]}}
        for d in drivers
    ]
    data: dict[str, Any] = {"orders": orders, "vehicles": vehicles, "drivers": drivers}
    if break_policy is not None:
        data["break_policy"] = break_policy
    return Problem.model_validate(data)


def line_instance(
    orders: Sequence[dict[str, Any]],
    drivers: Sequence[dict[str, Any]] | None = None,
    capacity: tuple[float, float] = (100.0, 10.0),
    break_policy: BreakPolicy | None = None,
) -> Instance:
    return Instance.build(problem(orders, drivers, capacity, break_policy), LineProvider())


def with_unchecked_breaks(
    instance: Instance, breaks: Sequence[tuple[float, float, float]], k: int = 0
) -> Instance:
    """``instance`` with driver ``k``'s breaks replaced without validation.

    The model rejects breaks that cannot be taken one after another, so with valid
    problems the scheduler never misses one. This builds such a problem anyway, to test
    that the scheduler still reports the miss.
    """
    prob = instance.problem
    unchecked = tuple(
        Break.model_construct(window=TimeWindow(start=a, end=b), duration=dur)
        for a, b, dur in breaks
    )
    drivers = list(prob.drivers)
    drivers[k] = drivers[k].model_copy(update={"breaks": unchecked})
    return Instance.build(prob.model_copy(update={"drivers": tuple(drivers)}), LineProvider())
