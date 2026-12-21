"""Google OR-Tools routing as a reference solver (``pip install dispatchlab[ortools]``).

The problem is translated into an OR-Tools routing model:

* nodes and vehicles use dispatchlab's node numbering, one vehicle per driver with its
  own start and end depot;
* arc cost is distance; a time dimension carries travel plus service time, with time
  windows on every stop, the driver's shift on the depots, and waiting allowed;
* weight and volume are capacity dimensions;
* each order is a pickup and delivery pair on one vehicle, pickup first;
* driver breaks are fixed-duration intervals that must start inside their window,
  taken one after another in dispatchlab's order (by window start);
* each stop is in a disjunction, so orders may stay unassigned at a penalty, and both
  stops of an order are served or dropped together.

OR-Tools works in integers. Times and distances are multiplied by ``scale`` (1000 by
default), loads by ``load_scale``. To keep every OR-Tools solution feasible for
dispatchlab, rounding is conservative: travel, service and break durations, loads and
window starts round up; window ends and capacities round down. With the default scale
each quantity is off by less than 0.001 of its unit, so a route that fits with less
slack than that may be rejected. Arc costs round to nearest and only steer the search.

The result is translated back to a :class:`Solution` and re-simulated with
dispatchlab's own scheduler. Without breaks, or under the flexible break policy, the two
models agree: OR-Tools also lets a break start anywhere on a leg, takes breaks in the
same order (by window start), and leaves a break until after the route only if its
window is still open then. Under the earliest-break
policy they do not (see ``docs/conventions.md``). A route that fails dispatchlab's
check drops the order at its first violation until it passes; dropped orders are then
put back by cheapest feasible insertion where they fit. :attr:`OrTools.last_info`
counts both.
"""

import math
import random
import time
from dataclasses import dataclass
from itertools import pairwise
from typing import Any

from dispatchlab.feasibility import IncrementalEvaluator, RouteEvaluator
from dispatchlab.feasibility.schedule import break_order
from dispatchlab.instance import Instance
from dispatchlab.models import Solution
from dispatchlab.solvers.alns.context import Context
from dispatchlab.solvers.alns.repair import RegretInsertion
from dispatchlab.solvers.alns.solution import Objective, Working
from dispatchlab.solvers.base import build_solution

DEFAULT_TIME_LIMIT = 10.0
"""Seconds of search when no time limit is given: guided local search never stops."""


class MissingDependencyError(ImportError):
    """An optional dependency needed by a solver is not installed."""


def available() -> bool:
    """Whether the ``ortools`` package is installed."""
    try:
        import ortools.constraint_solver.pywrapcp  # noqa: F401, PLC0415
    except ImportError:
        return False
    return True


@dataclass(frozen=True)
class OrToolsInfo:
    """About the last OR-Tools run."""

    status: str
    seconds: float
    """Wall-clock time of the solve, model building included."""
    dropped_orders: int
    """Orders taken off routes that dispatchlab's scheduler rejected."""
    reinserted_orders: int
    """Dropped orders that cheapest insertion could put back."""


class OrTools:
    """Solve with OR-Tools routing: a first solution by parallel cheapest insertion,
    then guided local search until the time limit (10 s by default).

    ``hierarchical`` adds a fixed cost per vehicle that makes fewer vehicles always
    better, as Li & Lim ranks solutions. ``seed`` is ignored: the OR-Tools routing
    search has no random seed, so only the time limit makes runs differ.
    """

    uses_seed = False
    """The result does not depend on the seed, so benchmarks run it once."""

    def __init__(
        self,
        *,
        hierarchical: bool = False,
        scale: int = 1000,
        load_scale: int = 1000,
        time_limit: float | None = None,
        name: str | None = None,
    ) -> None:
        self.hierarchical = hierarchical
        self.scale = scale
        self.load_scale = load_scale
        self.time_limit = time_limit
        self.name = name or ("ortools-vehicles" if hierarchical else "ortools")
        self.last_info: OrToolsInfo | None = None

    def solve(
        self, instance: Instance, *, seed: int = 0, time_limit: float | None = None
    ) -> Solution:
        if not available():
            raise MissingDependencyError(
                "the ortools solver needs the optional dependency: "
                "pip install 'dispatchlab[ortools]'"
            )
        started = time.perf_counter()
        limits = [t for t in (time_limit, self.time_limit) if t is not None]
        limit = min(limits) if limits else DEFAULT_TIME_LIMIT
        model = _Model(instance, self, limit - (time.perf_counter() - started))
        routes, status = model.solve()
        routes, dropped = _verify(instance, routes)
        assigned = {instance.nodes.order[n] for route in routes for n in route}
        unassigned = set(range(instance.nodes.n_orders)) - assigned
        reinserted = 0
        if dropped:
            sol = Working(IncrementalEvaluator(instance), [], unassigned)
            sol.routes = [sol.ev.route(r, route) for r, route in enumerate(routes)]
            before = len(sol.unassigned)
            ctx = Context(sol.ev, Objective.for_instance(instance), random.Random(seed))
            RegretInsertion(1)(sol, ctx)
            reinserted = before - len(sol.unassigned)
            routes, unassigned = [r.route for r in sol.routes], sol.unassigned
        self.last_info = OrToolsInfo(
            status, time.perf_counter() - started, len(dropped), reinserted
        )
        return build_solution(instance, routes, unassigned)


def _up(x: float, scale: int) -> int:
    return math.ceil(x * scale - 1e-9)


def _down(x: float, scale: int) -> int:
    return math.floor(x * scale + 1e-9)


class _Model:
    def __init__(self, instance: Instance, solver: OrTools, seconds: float) -> None:
        from ortools.constraint_solver import pywrapcp  # noqa: PLC0415

        self.instance = instance
        self.solver = solver
        self.seconds = max(seconds, 0.001)
        idx = instance.nodes
        n, n_drivers = idx.size, idx.n_drivers
        self.manager = pywrapcp.RoutingIndexManager(
            n, n_drivers, list(range(n_drivers)), list(range(n_drivers, 2 * n_drivers))
        )
        self.routing = pywrapcp.RoutingModel(self.manager)
        self._arcs()
        self._time()
        self._capacity()
        self._orders()

    def _arcs(self) -> None:
        s = self.solver.scale
        cost = [[round(d * s) for d in row] for row in self.instance.matrix.distance.tolist()]
        self.routing.SetArcCostEvaluatorOfAllVehicles(self.routing.RegisterTransitMatrix(cost))
        if self.solver.hierarchical:
            objective = Objective.for_instance(self.instance, hierarchical=True)
            self.routing.SetFixedCostOfAllVehicles(round(objective.vehicle_cost * s))

    def _time(self) -> None:
        idx, s = self.instance.nodes, self.solver.scale
        problem = idx.problem
        service = [_up(x, s) for x in idx.service]
        transit = [
            [service[a] + _up(t, s) for t in row]
            for a, row in enumerate(self.instance.matrix.duration.tolist())
        ]
        horizon = max(_down(d.shift.end, s) for d in problem.drivers)
        callback = self.routing.RegisterTransitMatrix(transit)
        self.routing.AddDimension(callback, horizon, horizon, False, "time")
        dim = self.time = self.routing.GetDimensionOrDie("time")
        manager, routing = self.manager, self.routing
        # Orders with a window that is empty after rounding, or that closes before any
        # shift starts or opens after every shift ends, can never be served.
        self.impossible: set[int] = set()
        for node in range(2 * idx.n_drivers, idx.size):
            low, high = _up(idx.ready[node], s), min(_down(idx.due[node], s), horizon)
            if low > high:
                self.impossible.add(idx.order[node])
            else:
                dim.CumulVar(manager.NodeToIndex(node)).SetRange(low, high)
        cp = routing.solver()
        node_visit_transits = [
            service[manager.IndexToNode(i)] for i in range(routing.Size() + idx.n_drivers)
        ]
        for v, drv in enumerate(problem.drivers):
            start = _up(drv.shift.start, s)
            dim.CumulVar(routing.Start(v)).SetRange(start, start)
            dim.CumulVar(routing.End(v)).SetRange(start, max(start, _down(drv.shift.end, s)))
            breaks = [
                cp.FixedDurationIntervalVar(
                    _up(b.window.start, s),
                    max(_up(b.window.start, s), _down(b.window.end, s)),
                    _up(b.duration, s),
                    False,
                    f"break {v} {k}",
                )
                for k, b in enumerate(drv.breaks)
            ]
            # Take breaks in dispatchlab's order: when windows overlap, OR-Tools would
            # otherwise find routes that only another order of breaks makes feasible.
            order = break_order(drv)
            for first, then in pairwise(order):
                cp.Add(breaks[then].StartsAfterEnd(breaks[first]))
            if breaks:
                dim.SetBreakIntervalsOfVehicle(breaks, v, node_visit_transits)

    def _capacity(self) -> None:
        idx, ls = self.instance.nodes, self.solver.load_scale
        problem = idx.problem
        for name, change, limit in (
            ("weight", idx.weight, lambda c: c.weight_kg),
            ("volume", idx.volume, lambda c: c.volume_m3),
        ):
            demand = [0] * idx.size
            for o in range(idx.n_orders):
                amount = _up(change[idx.pickup(o)], ls)
                demand[idx.pickup(o)], demand[idx.delivery(o)] = amount, -amount
            caps = [
                _down(limit(problem.vehicle(d.vehicle_id).capacity), ls) for d in problem.drivers
            ]
            callback = self.routing.RegisterUnaryTransitVector(demand)
            self.routing.AddDimensionWithVehicleCapacity(callback, 0, caps, True, name)

    def _orders(self) -> None:
        idx, s = self.instance.nodes, self.solver.scale
        manager, routing = self.manager, self.routing
        cp = routing.solver()
        objective = Objective.for_instance(self.instance, hierarchical=self.solver.hierarchical)
        penalty = round(objective.unassigned_penalty * s / 2) + 1  # per stop, two per order
        for o in range(idx.n_orders):
            p = manager.NodeToIndex(idx.pickup(o))
            d = manager.NodeToIndex(idx.delivery(o))
            routing.AddPickupAndDelivery(p, d)
            cp.Add(routing.VehicleVar(p) == routing.VehicleVar(d))
            cp.Add(routing.ActiveVar(p) == routing.ActiveVar(d))
            cp.Add(self.time.CumulVar(p) <= self.time.CumulVar(d))
            routing.AddDisjunction([p], penalty)
            routing.AddDisjunction([d], penalty)
            if (pin := idx.pinned[idx.pickup(o)]) >= 0:
                # -1 leaves the order unperformed; the delivery follows the pickup's vehicle.
                routing.VehicleVar(p).SetValues([-1, pin])
            if o in self.impossible:
                cp.Add(routing.ActiveVar(p) == 0)

    def solve(self) -> tuple[list[list[int]], str]:
        from ortools.constraint_solver import pywrapcp, routing_enums_pb2  # noqa: PLC0415

        params: Any = pywrapcp.DefaultRoutingSearchParameters()
        params.first_solution_strategy = (
            routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
        )
        params.local_search_metaheuristic = (
            routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
        )
        params.time_limit.FromMilliseconds(max(1, int(self.seconds * 1000)))
        assignment = self.routing.SolveWithParameters(params)
        status = routing_enums_pb2.RoutingSearchStatus.Value.Name(self.routing.status())
        routes: list[list[int]] = [[] for _ in range(self.instance.nodes.n_drivers)]
        if assignment is None:
            return routes, status
        for v in range(len(routes)):
            index = assignment.Value(self.routing.NextVar(self.routing.Start(v)))
            while not self.routing.IsEnd(index):
                routes[v].append(self.manager.IndexToNode(index))
                index = assignment.Value(self.routing.NextVar(index))
        return routes, status


def _verify(instance: Instance, routes: list[list[int]]) -> tuple[list[list[int]], list[int]]:
    """Re-check each route with dispatchlab's scheduler.

    While a route fails, drop the order of its first violation (or its last order, for a
    shift or break violation). Returns the checked routes and the dropped orders.
    """
    evaluator = RouteEvaluator(instance)
    idx = instance.nodes
    dropped: list[int] = []
    out = []
    for r, original in enumerate(routes):
        route = list(original)
        while route and not (schedule := evaluator.evaluate(r, route)).feasible:
            first = schedule.violations[0]
            if first.order_id is not None:
                victim = idx.order_pos[first.order_id]
            else:
                victim = idx.order[route[-1]]
            route = [n for n in route if idx.order[n] != victim]
            dropped.append(victim)
        out.append(route)
    return out, dropped
