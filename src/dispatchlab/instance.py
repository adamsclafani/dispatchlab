"""Integer node indexing and the solver-ready :class:`Instance`.

Solvers and the feasibility checker work with integer node IDs and flat per-node
attributes instead of the pydantic models. Nodes are numbered as follows, for a problem
with ``D`` drivers and ``N`` orders:

* ``0 .. D-1``: driver start depots
* ``D .. 2D-1``: driver end depots
* ``2D + 2k``: pickup of order ``k``; ``2D + 2k + 1``: delivery of order ``k``

so a pickup node is always even, and ``node ^ 1`` is the other half of its order.
"""

from dataclasses import dataclass, field
from enum import IntEnum
from typing import NamedTuple

from dispatchlab.matrix import (
    EuclideanProvider,
    HaversineProvider,
    MatrixProvider,
    TravelMatrix,
)
from dispatchlab.models import AnyLocation, Problem, Stop, StopKind, TimeWindow


class NodeKind(IntEnum):
    START = 0
    END = 1
    PICKUP = 2
    DELIVERY = 3


class _Row(NamedTuple):
    location: AnyLocation
    kind: NodeKind
    order: int
    window: TimeWindow
    service: float = 0.0
    weight: float = 0.0
    volume: float = 0.0
    pinned: int = -1


@dataclass(frozen=True, eq=False)
class NodeIndex:
    """Flat, per-node view of a :class:`Problem`. Build it with :meth:`from_problem`."""

    problem: Problem
    locations: tuple[AnyLocation, ...]
    kind: tuple[NodeKind, ...]
    order: tuple[int, ...]
    """Order position for pickup and delivery nodes, -1 for depots."""
    ready: tuple[float, ...]
    """Earliest service start. For pickups this includes the order's release time."""
    due: tuple[float, ...]
    """Latest service start."""
    service: tuple[float, ...]
    weight: tuple[float, ...]
    """Change in on-board weight when the node is served: +load, -load, or 0."""
    volume: tuple[float, ...]
    pinned: tuple[int, ...]
    """Position of the only driver allowed to serve the node, or -1 for any driver."""
    order_pos: dict[str, int] = field(repr=False)
    driver_pos: dict[str, int] = field(repr=False)

    @classmethod
    def from_problem(cls, problem: Problem) -> "NodeIndex":
        driver_pos = {d.id: k for k, d in enumerate(problem.drivers)}
        rows: list[_Row] = []
        for drv in problem.drivers:
            rows.append(_Row(drv.start_location, NodeKind.START, -1, drv.shift))
        for drv in problem.drivers:
            rows.append(_Row(drv.return_location, NodeKind.END, -1, drv.shift))
        for k, o in enumerate(problem.orders):
            pw, w, v = o.pickup_window, o.load.weight_kg, o.load.volume_m3
            ready = TimeWindow(start=max(pw.start, o.release_time), end=pw.end)
            pin = -1 if o.driver_id is None else driver_pos[o.driver_id]
            rows.append(_Row(o.pickup, NodeKind.PICKUP, k, ready, o.pickup_service_time, w, v, pin))
            rows.append(
                _Row(o.delivery, NodeKind.DELIVERY, k, o.delivery_window,
                     o.delivery_service_time, -w, -v, pin)
            )  # fmt: skip

        return cls(
            problem=problem,
            locations=tuple(r.location for r in rows),
            kind=tuple(r.kind for r in rows),
            order=tuple(r.order for r in rows),
            ready=tuple(r.window.start for r in rows),
            due=tuple(r.window.end for r in rows),
            service=tuple(r.service for r in rows),
            weight=tuple(r.weight for r in rows),
            volume=tuple(r.volume for r in rows),
            pinned=tuple(r.pinned for r in rows),
            order_pos={o.id: k for k, o in enumerate(problem.orders)},
            driver_pos=driver_pos,
        )

    @property
    def n_drivers(self) -> int:
        return len(self.problem.drivers)

    @property
    def n_orders(self) -> int:
        return len(self.problem.orders)

    @property
    def size(self) -> int:
        return len(self.locations)

    def start(self, driver: int) -> int:
        return driver

    def end(self, driver: int) -> int:
        return self.n_drivers + driver

    def pickup(self, order: int) -> int:
        return 2 * self.n_drivers + 2 * order

    def delivery(self, order: int) -> int:
        return 2 * self.n_drivers + 2 * order + 1

    def node_for(self, stop: Stop) -> int:
        """Node of a stop. Raises ``KeyError`` for an unknown order."""
        k = self.order_pos[stop.order_id]
        return self.pickup(k) if stop.kind is StopKind.PICKUP else self.delivery(k)

    def stop_for(self, node: int) -> Stop:
        kind = self.kind[node]
        if kind not in (NodeKind.PICKUP, NodeKind.DELIVERY):
            raise ValueError(f"node {node} is a depot, not a stop")
        stop_kind = StopKind.PICKUP if kind is NodeKind.PICKUP else StopKind.DELIVERY
        return Stop(order_id=self.problem.orders[self.order[node]].id, kind=stop_kind)

    def describe(self, node: int) -> str:
        """Short human label, e.g. ``o3 pickup`` or ``d1 start depot``."""
        kind = self.kind[node]
        if kind is NodeKind.START:
            return f"{self.problem.drivers[node].id} start depot"
        if kind is NodeKind.END:
            return f"{self.problem.drivers[node - self.n_drivers].id} end depot"
        stop = self.stop_for(node)
        return f"{stop.order_id} {stop.kind.value}"


@dataclass(frozen=True, eq=False)
class Instance:
    """A problem together with its node index and travel matrix: what solvers consume."""

    problem: Problem
    nodes: NodeIndex
    matrix: TravelMatrix

    def __post_init__(self) -> None:
        if self.matrix.size != self.nodes.size:
            raise ValueError(
                f"matrix has {self.matrix.size} nodes but the problem has {self.nodes.size}"
            )

    @classmethod
    def build(cls, problem: Problem, provider: MatrixProvider | None = None) -> "Instance":
        """Index ``problem`` and build its matrix.

        Without a provider, lat/lon problems use :class:`HaversineProvider` with default
        settings and x/y problems use :class:`EuclideanProvider` (travel time equals
        distance).
        """
        nodes = NodeIndex.from_problem(problem)
        if provider is None:
            provider = EuclideanProvider() if problem.is_planar else HaversineProvider()
        matrix = provider.build(nodes.locations)
        return cls(problem=problem, nodes=nodes, matrix=matrix)
