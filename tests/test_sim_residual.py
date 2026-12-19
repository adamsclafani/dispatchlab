from collections.abc import Sequence

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from dispatchlab.feasibility import check_solution
from dispatchlab.instance import Instance
from dispatchlab.models import Solution
from dispatchlab.sim.engine import Decision, FixedPlan, Simulator
from dispatchlab.sim.residual import Residual, build_residual
from dispatchlab.sim.scenario import DelayModel
from dispatchlab.solvers import ALNS, Given, GreedyInsertion
from tests.helpers import driver, line_instance, order
from tests.strategies import random_instances
from tests.test_sim_engine import released_at_zero

PROPERTY = settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])


def residual_now(sim: Simulator, extra: Sequence[int] = ()) -> Residual:
    commitments = [sim.commitment(k) for k in range(sim.nodes.n_drivers)]
    return build_residual(sim.instance, commitments, extra)


class Replanner:
    """Starts from a greedy plan, then re-plans with a short ALNS run on every tick."""

    def __init__(self, instance: Instance) -> None:
        self.start = FixedPlan(GreedyInsertion().solve(instance))
        self.residuals: list[Residual] = []

    def decide(self, sim: Simulator, released: Sequence[int], trigger: str) -> Decision:
        if trigger == "release":
            return self.start.decide(sim, released, trigger)
        res = residual_now(sim)
        self.residuals.append(res)
        report = check_solution(res.instance, res.plan)
        assert report.is_feasible, [v.message for v in report.violations]
        better = ALNS(construction=Given(res.plan), max_iterations=15).solve(res.instance, seed=1)
        assert not better.unassigned
        return Decision(plans=res.to_plans(sim.instance, better))


@PROPERTY
@given(random_instances(max_orders=7, max_drivers=3), st.sampled_from([150.0, 400.0, 1500.0]))
def test_replanning_without_delays_needs_no_relaxation_and_is_never_late(
    instance: Instance, tick: float
) -> None:
    instance = released_at_zero(instance)
    replanner = Replanner(instance)
    sim = Simulator(instance, replanner, tick=tick)
    sim.run()
    assert all(r.relaxed == 0 for r in replanner.residuals)
    assert [e for e in sim.log if e.get("late", 0) > 0] == []
    assert (
        sim.executed().assigned_order_ids()
        == GreedyInsertion().solve(instance).assigned_order_ids()
    )
    assert check_solution(instance, sim.executed()).is_feasible


@PROPERTY
@given(random_instances(max_orders=7, max_drivers=3), st.integers(0, 5))
def test_replanning_under_delays_keeps_every_accepted_order(instance: Instance, seed: int) -> None:
    instance = released_at_zero(instance)
    sim = Simulator(
        instance,
        Replanner(instance),
        delays=DelayModel(spread=0.5, incident_rate=0.3, incident_minutes=(1, 10)),
        seed=seed,
        tick=300,
    )
    sim.run()
    served = sim.executed().assigned_order_ids()
    assert served == GreedyInsertion().solve(instance).assigned_order_ids()


def test_at_the_start_the_residual_is_the_original_problem(tiny_problem_instance: Instance) -> None:
    inst = tiny_problem_instance
    sim = Simulator(inst, FixedPlan(Solution()))
    res = residual_now(sim, extra=range(inst.nodes.n_orders))
    assert res.instance.problem == inst.problem
    assert (res.instance.matrix.distance == inst.matrix.distance).all()
    assert res.plan == Solution(unassigned=tuple(o.id for o in inst.problem.orders))
    assert res.relaxed == 0


def test_orders_on_board_become_pinned_stand_in_pickups() -> None:
    inst = line_instance(
        [order("o1", 0.1, 0.5, pickup_service_time=50), order("o2", 0.3, 0.4, release_time=120)],
        [driver("d1", breaks=[(100, 900, 30)]), driver("d2")],
    )
    seen: list[Residual] = []

    class Look(FixedPlan):
        def decide(self, sim: Simulator, released: Sequence[int], trigger: str) -> Decision:
            if sim.now > 0:
                seen.append(residual_now(sim, released))
            return super().decide(sim, released, trigger)

    plan = GreedyInsertion().solve(line_instance([order("o1", 0.1, 0.5)], [driver("d1")]))
    Simulator(inst, Look(plan)).run()
    res = seen[0]  # at 120 s: d1 is serving o1's pickup (100 s to 150 s)
    o1, o2 = res.instance.problem.orders
    assert (o1.id, o2.id) == ("o1", "o2")
    assert o1.pickup == inst.problem.orders[0].pickup
    # Free at 150 s, the open break is taken first, so the stand-in is due at 180 s.
    assert (o1.pickup_window.start, o1.pickup_window.end) == (180, 180)
    assert o1.pickup_service_time == 0
    assert o1.driver_id == "d1"
    d1 = res.instance.problem.drivers[0]
    assert (d1.shift.start, d1.breaks) == (180, ())
    assert o2 == inst.problem.orders[1]
    assert res.plan.route_for("d1") is not None
    assert res.plan.unassigned == ("o2",)
    assert res.original_orders(["o2"]) == [1]
    plans = res.to_plans(inst, res.plan)
    assert plans == {0: [inst.nodes.delivery(0)], 1: []}


def test_a_late_plan_is_relaxed_to_what_it_achieves() -> None:
    inst = line_instance([order("o1", 0.1, 0.5, dw=(0, 600))], [driver("d1", shift=(0, 1000))])
    seen: list[Residual] = []

    class Look(FixedPlan):
        def decide(self, sim: Simulator, released: Sequence[int], trigger: str) -> Decision:
            if trigger == "tick" and not seen:
                seen.append(residual_now(sim))
            return super().decide(sim, released, trigger)

    delays = DelayModel(incident_rate=1, incident_minutes=(10, 10))  # +600 s on every leg
    sim = Simulator(inst, Look(GreedyInsertion().solve(inst)), delays=delays, tick=50)
    sim.run()
    res = seen[0]  # at 50 s, driving to the pickup, planned to arrive at 100 s
    assert res.relaxed == 0  # the dispatcher does not know about the delay yet
    late = [e for e in sim.log if e["event"] == "start" and e["late"] > 0]
    assert [e["stop"] for e in late] == ["delivery"]
    assert late[0]["late"] == pytest.approx(100 + 600 + 400 + 600 - 600)


def test_stops_after_a_late_one_are_relaxed_to_what_the_plan_achieves() -> None:
    inst = line_instance(
        [order("o1", 0.1, 0.5), order("o2", 0.6, 0.7, pw=(0, 650), dw=(0, 750))],
        [driver("d1", shift=(0, 1500))],
    )
    seen: list[Residual] = []

    class Look(FixedPlan):
        def decide(self, sim: Simulator, released: Sequence[int], trigger: str) -> Decision:
            if trigger == "tick" and sim.now >= 750 and not seen:
                seen.append(residual_now(sim))
            return super().decide(sim, released, trigger)

    delays = DelayModel(incident_rate=1, incident_minutes=(10, 10))  # +600 s on every leg
    plan = GreedyInsertion().solve(inst)
    assert [s.order_id for s in plan.routes[0].stops] == ["o1", "o1", "o2", "o2"]
    Simulator(inst, Look(plan), delays=delays, tick=50).run()
    # At 750 s: picked up o1 at 700 s instead of 100 s, delivery planned for 1100 s.
    res = seen[0]
    assert res.relaxed == 3  # both o2 windows and the shift end
    (o2,) = res.instance.problem.orders
    assert o2.pickup_window.end == pytest.approx(1200)
    assert o2.delivery_window.end == pytest.approx(1300)
    assert res.instance.problem.drivers[0].shift.end == pytest.approx(2000)
    assert check_solution(res.instance, res.plan).is_feasible
