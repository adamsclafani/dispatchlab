"""Re-optimization policies: when to re-plan, with what budget, and which orders to take.

Every decision starts from the current plan, as a residual problem
(:mod:`dispatchlab.sim.residual`):

1. Orders waiting for a decision (new ones, and earlier ones that did not fit when
   rejection is off) are put in by cheapest insertion, leaving the plan otherwise as it
   is. This is fast, always done, and on its own it is the ``insert`` policy.
2. If the policy says so, ALNS improves the result, warm-started from it. A result that
   leaves out an accepted order is discarded: ALNS's objective only counts unassigned
   orders, so it could trade an accepted order for a new one.
3. Orders that are now in the plan are accepted. With rejection on, new orders that
   still do not fit are rejected; otherwise they wait for the next decision.

The first decision of the day always runs the solver, so every policy starts from the
same plan for the orders known in the morning.
"""

import re
import time
from collections.abc import Sequence
from dataclasses import dataclass, field

from dispatchlab.feasibility import IncrementalEvaluator
from dispatchlab.instance import Instance
from dispatchlab.models import Solution
from dispatchlab.sim.engine import Decision, Simulator
from dispatchlab.sim.residual import Residual, build_residual
from dispatchlab.solvers import ALNS, Given, build_solution, insert_orders

_UNITS = {"s": 1, "m": 60, "h": 3600}
_DURATION = re.compile(r"(\d+(?:\.\d+)?)([smh]?)")


def parse_duration(text: str) -> float:
    """``90``, ``90s``, ``10m`` or ``1.5h``, in seconds."""
    match = _DURATION.fullmatch(text.strip())
    if match is None:
        raise ValueError(f"not a duration: {text!r} (use e.g. 90s, 10m or 1.5h)")
    return float(match[1]) * _UNITS[match[2] or "s"]


@dataclass(frozen=True)
class Policy:
    """When to run the solver, and how.

    ``iterations`` is the ALNS budget per run. A run is reproducible only under an
    iteration budget; ``time_limit`` (seconds, wall clock) can stop it earlier, and then
    the result depends on the machine.
    """

    period: float | None = None
    """Re-optimize every ``period`` seconds of simulated time."""
    on_release: bool = False
    """Re-optimize whenever orders are released."""
    iterations: int = 300
    time_limit: float | None = None
    reject: bool = True
    """Reject an order at once if it does not fit; otherwise it waits for a later try."""

    def __post_init__(self) -> None:
        if self.period is not None and self.period <= 0:
            raise ValueError("the period must be positive")
        if self.iterations < 0:
            raise ValueError("iterations must be at least 0")

    @classmethod
    def parse(cls, spec: str, **options: object) -> "Policy":
        """Read ``insert``, ``arrival``, ``periodic:10m`` or ``periodic:10m,arrival``.

        ``options`` sets the other fields, e.g. ``iterations=500``.
        """
        period, on_release = None, False
        for part in (p.strip() for p in spec.split(",")):
            if part == "arrival":
                on_release = True
            elif part.startswith("periodic:"):
                period = parse_duration(part.removeprefix("periodic:"))
            elif part != "insert":
                raise ValueError(
                    f"unknown policy {part!r}; use insert, arrival, periodic:<duration> "
                    "or a comma-separated combination such as periodic:10m,arrival"
                )
        return cls(period=period, on_release=on_release, **options)  # type: ignore[arg-type]

    @property
    def name(self) -> str:
        parts = []
        if self.period is not None:
            parts.append(f"periodic:{_format_duration(self.period)}")
        if self.on_release:
            parts.append("arrival")
        return ",".join(parts) or "insert"


def _format_duration(seconds: float) -> str:
    for unit, size in (("h", 3600), ("m", 60)):
        if seconds % size == 0:
            return f"{seconds / size:g}{unit}"
    return f"{seconds:g}s"


@dataclass(frozen=True)
class SolverRun:
    """One decision: when, why, and how long it took (wall clock, not in the log)."""

    t: float
    trigger: str
    orders: int
    iterations: int
    seconds: float


@dataclass
class Reoptimizer:
    """The dispatcher that applies a :class:`Policy`. See the module docstring."""

    policy: Policy
    seed: int = 0
    runs: list[SolverRun] = field(default_factory=list)
    waiting: set[int] = field(default_factory=set)
    """Orders released but neither accepted nor rejected yet."""
    _solved: int = 0

    def decide(self, sim: Simulator, released: Sequence[int], trigger: str) -> Decision:
        started = time.perf_counter()
        candidates = sorted(self.waiting | set(released))
        commitments = [sim.commitment(k) for k in range(sim.nodes.n_drivers)]
        res = build_residual(sim.instance, commitments, candidates)
        if not res.orders:
            return Decision()
        plan = _insert(res, res.plan)
        solve = self._solved == 0 or (
            self.policy.on_release if trigger == "release" else self.policy.period is not None
        )
        iterations = 0
        if solve and self.policy.iterations > 0:
            plan, iterations = self._improve(res, plan)
        assigned = set(res.original_orders(plan.assigned_order_ids()))
        accepted = sorted(assigned & set(candidates))
        self.waiting -= assigned
        rejected: list[int] = []
        for o in candidates:
            if o not in assigned:
                if self.policy.reject:
                    rejected.append(o)
                else:
                    self.waiting.add(o)
        self.runs.append(
            SolverRun(sim.now, trigger, len(res.orders), iterations, time.perf_counter() - started)
        )
        info = {
            "solver": "alns" if iterations else "insert",
            "iterations": iterations,
            "orders": len(res.orders),
            "relaxed": res.relaxed,
            "waiting": len(self.waiting),
        }
        return Decision(
            plans=res.to_plans(sim.instance, plan),
            accepted=accepted,
            rejected=rejected,
            info=info,
        )

    def _improve(self, res: Residual, plan: Solution) -> tuple[Solution, int]:
        seed = self.seed + 1_000_003 * self._solved
        self._solved += 1
        alns = ALNS(
            construction=Given(plan),
            max_iterations=self.policy.iterations,
            time_limit=self.policy.time_limit,
        )
        better = alns.solve(res.instance, seed=seed)
        stats = alns.last_stats
        iterations = stats.iterations if stats is not None else 0
        if not res.plan.assigned_order_ids() <= better.assigned_order_ids():
            return plan, iterations  # it dropped an order accepted earlier
        return better, iterations


def _insert(res: Residual, plan: Solution) -> Solution:
    """Put the unassigned orders of ``plan`` in by cheapest insertion."""
    instance: Instance = res.instance
    idx = instance.nodes
    ev = IncrementalEvaluator(instance)
    routes: list[list[int]] = [[] for _ in range(idx.n_drivers)]
    for route in plan.routes:
        routes[idx.driver_pos[route.driver_id]] = [idx.node_for(s) for s in route.stops]
    states = [ev.route(k, route) for k, route in enumerate(routes)]
    left = insert_orders(states, [idx.order_pos[o] for o in plan.unassigned])
    return build_solution(instance, [s.route for s in states], left)
