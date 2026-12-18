"""Reader for the Li & Lim PDPTW benchmark (instances and SINTEF solution files).

Instance format (tab or space separated)::

    K Q S                       vehicles, capacity, speed (speed is unused)
    i x y q e l s p d           one line per task; task 0 is the depot

``q`` is the demand (positive at pickups, negative at deliveries), ``[e, l]`` the time
window, ``s`` the service time. A pickup has ``p = 0`` and ``d`` = its delivery task;
a delivery has ``p`` = its pickup task and ``d = 0``.

Mapping onto dispatchlab models: every task pair becomes an :class:`Order` whose ID is
the pickup task number. Each of the ``K`` vehicles gets a driver ``v1 .. vK`` starting
and ending at the depot, with the depot's time window as the shift. Demand becomes
weight and volume is unused. Travel time equals Euclidean distance.

Source: https://www.sintef.no/projectweb/top/pdptw/li-lim-benchmark/
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dispatchlab.models import Problem, Route, Solution, Stop, StopKind


@dataclass(frozen=True)
class LiLimInstance:
    name: str
    problem: Problem
    stops: dict[int, Stop]
    """The stop each task number (other than the depot) corresponds to."""


@dataclass(frozen=True, slots=True)
class _Task:
    number: int
    x: float
    y: float
    demand: float
    ready: float
    due: float
    service: float
    pickup: int
    delivery: int

    @classmethod
    def parse(cls, f: list[str]) -> "_Task":
        x, y, demand, ready, due, service = map(float, f[1:7])
        return cls(int(f[0]), x, y, demand, ready, due, service, int(f[7]), int(f[8]))


def parse_instance(text: str, name: str) -> LiLimInstance:
    rows = [(n, line.split()) for n, line in enumerate(text.splitlines(), 1) if line.strip()]
    if not rows:
        raise ValueError(f"{name}: empty instance")
    (_, header), *task_rows = rows
    try:
        n_vehicles, capacity = int(header[0]), float(header[1])
        tasks = {t.number: t for t in (_Task.parse(f) for _, f in task_rows)}
    except (IndexError, ValueError) as exc:
        raise ValueError(f"{name}: malformed instance ({exc})") from None
    if 0 not in tasks:
        raise ValueError(f"{name}: no depot (task 0)")

    depot = tasks.pop(0)
    depot_xy = {"x": depot.x, "y": depot.y}
    orders: list[dict[str, Any]] = []
    stops: dict[int, Stop] = {}
    for t in sorted(tasks.values(), key=lambda t: t.number):
        if t.pickup != 0:
            continue
        d = tasks.get(t.delivery)
        if d is None or d.pickup != t.number:
            raise ValueError(f"{name}: pickup {t.number} has no matching delivery")
        oid = str(t.number)
        stops[t.number] = Stop(order_id=oid, kind=StopKind.PICKUP)
        stops[d.number] = Stop(order_id=oid, kind=StopKind.DELIVERY)
        orders.append(
            {
                "id": oid,
                "pickup": {"x": t.x, "y": t.y},
                "delivery": {"x": d.x, "y": d.y},
                "pickup_window": {"start": t.ready, "end": t.due},
                "delivery_window": {"start": d.ready, "end": d.due},
                "pickup_service_time": t.service,
                "delivery_service_time": d.service,
                "load": {"weight_kg": t.demand},
            }
        )
    if unpaired := sorted(set(tasks) - set(stops)):
        raise ValueError(f"{name}: tasks without a partner: {unpaired[:10]}")

    problem = Problem.model_validate(
        {
            "name": name,
            "orders": orders,
            "vehicles": [
                {"id": f"v{k}", "capacity": {"weight_kg": capacity}}
                for k in range(1, n_vehicles + 1)
            ],
            "drivers": [
                {
                    "id": f"v{k}",
                    "vehicle_id": f"v{k}",
                    "start_location": depot_xy,
                    "shift": {"start": depot.ready, "end": depot.due},
                }
                for k in range(1, n_vehicles + 1)
            ],
        }
    )
    return LiLimInstance(name=name, problem=problem, stops=stops)


def load_instance(path: str | Path) -> LiLimInstance:
    path = Path(path)
    return parse_instance(path.read_text(encoding="utf-8"), path.stem)


def parse_solution(text: str, instance: LiLimInstance) -> Solution:
    """Read a SINTEF solution file: one ``Route N : task task ...`` line per vehicle.

    Routes are assigned to drivers ``v1, v2, ...`` in file order.
    """
    routes: list[Route] = []
    for line in text.splitlines():
        head, sep, body = line.partition(":")
        if not sep or not head.strip().lower().startswith("route"):
            continue
        if len(routes) >= len(instance.problem.drivers):
            raise ValueError(f"{instance.name}: solution has more routes than vehicles")
        try:
            stops = tuple(instance.stops[int(task)] for task in body.split())
        except (KeyError, ValueError) as exc:
            raise ValueError(f"{instance.name}: unknown task in solution: {exc}") from None
        routes.append(Route(driver_id=instance.problem.drivers[len(routes)].id, stops=stops))
    return Solution(routes=tuple(routes))
