from collections.abc import Sequence

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from dispatchlab.feasibility import check_solution
from dispatchlab.instance import Instance
from dispatchlab.models import BreakPolicy, Solution
from dispatchlab.sim.engine import Commitment, Decision, FixedPlan, Simulator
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


def test_replanning_with_overlapping_breaks_runs_a_plan_the_checker_accepts() -> None:
    # Found by Hypothesis (#21). At the 150 s tick o0 moves from d1 to d0, which leaves
    # then and takes both breaks at the pickup. The checker replays d0's route from the
    # shift start (0 s), so the lookahead must not postpone the 801-1392 s break to the
    # delivery: the 802-851 s break behind it would then be late.
    inst = line_instance(
        [order("o0", 1.3, 0.3, pw=(0, 1500), dw=(0, 5000), load={"weight_kg": 1.0})],
        [
            driver("d0", depot=1.6, shift=(0, 3635), breaks=[(802, 851, 51), (801, 1392, 2)]),
            driver("d1", depot=1.8, shift=(732, 5915)),
        ],
        break_policy="earliest",
    )
    sim = Simulator(inst, Replanner(inst), tick=150.0)
    sim.run()
    breaks = [(e["t"], e["end"]) for e in sim.log if e["event"] == "break"]
    assert breaks == [(801, 803), (803, 854)]
    report = check_solution(inst, sim.executed())
    assert report.is_feasible, [v.message for v in report.violations]


def test_at_the_start_the_residual_is_the_original_problem(tiny_problem_instance: Instance) -> None:
    inst = tiny_problem_instance
    sim = Simulator(inst, FixedPlan(Solution()))
    res = residual_now(sim, extra=range(inst.nodes.n_orders))
    assert res.instance.problem == inst.problem
    assert (res.instance.matrix.distance == inst.matrix.distance).all()
    assert res.plan == Solution(unassigned=tuple(o.id for o in inst.problem.orders))
    assert res.relaxed == 0


def test_an_idle_driver_only_rests_for_breaks_that_fit_one_after_another() -> None:
    # Idle at its depot from 0 s to 150 s, the driver could have taken the first break
    # (0-100 s) but not the second, which then starts at 100 s and lasts until 200 s
    # (#21). It is still pending, and its window has started.
    inst = line_instance(
        [order("o1", 0.1, 0.2)], [driver("d1", breaks=[(0, 200, 100), (10, 200, 100)])]
    )
    depot = inst.nodes.start(0)
    idle = Commitment(0, depot, free_at=150, idle_since=0, breaks_done=0, on_board=(), plan=())
    res = build_residual(inst, [idle], [0])
    (brk,) = res.instance.problem.drivers[0].breaks
    assert (brk.window.start, brk.window.end, brk.duration) == (150, 200, 100)


def test_breaks_pushed_past_their_window_by_earlier_ones_end_when_they_start() -> None:
    # Back at its depot after both windows closed (delays), the driver takes the breaks
    # one after another once it is free at 300 s: the second starts at 350 s, after its
    # window has closed. Its window end moves to that, so the residual driver is valid.
    # The driver has no route, so nothing in the plan is relaxed.
    inst = line_instance(
        [order("o1", 0.1, 0.2)], [driver("d1", breaks=[(100, 200, 50), (150, 250, 50)])]
    )
    home = inst.nodes.end(0)
    idle = Commitment(0, home, free_at=300, idle_since=240, breaks_done=0, on_board=(), plan=())
    res = build_residual(inst, [idle], [0])
    breaks = res.instance.problem.drivers[0].breaks
    assert [(b.window.start, b.window.end) for b in breaks] == [(300, 300), (300, 350)]
    assert res.relaxed == 0


@pytest.mark.parametrize(
    ("policy", "start", "windows"),
    [("earliest", 180, []), ("flexible", 150, [(150, 1000)])],
)
def test_an_open_break_comes_first_only_under_the_earliest_policy(
    policy: BreakPolicy, start: float, windows: list[tuple[float, float]]
) -> None:
    # Free at 150 s with o1 on board and the break window open since 100 s: under the
    # earliest policy the break is taken before the stand-in pickup, under the flexible
    # policy it may still go on any leg.
    inst = line_instance(
        [order("o1", 0.1, 0.2)], [driver("d1", breaks=[(100, 1000, 30)])], break_policy=policy
    )
    idx = inst.nodes
    c = Commitment(0, idx.pickup(0), 150, None, 0, on_board=(0,), plan=(idx.delivery(0),))
    drv = build_residual(inst, [c], []).instance.problem.drivers[0]
    assert drv.shift.start == start
    assert [(b.window.start, b.window.end) for b in drv.breaks] == windows


def test_orders_on_board_become_pinned_stand_in_pickups() -> None:
    inst = line_instance(
        [order("o1", 0.1, 0.5, pickup_service_time=50), order("o2", 0.3, 0.4, release_time=120)],
        [driver("d1", breaks=[(100, 900, 30)]), driver("d2")],
        break_policy="earliest",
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
    o1, o2, anchor = res.instance.problem.orders
    assert (o1.id, o2.id, anchor.id) == ("o1", "o2", "anchor:d1")
    assert res.anchors == {"anchor:d1"}
    assert anchor.pickup == anchor.delivery == o1.pickup
    assert anchor.driver_id == "d1"
    assert anchor.delivery_window.end == 180
    assert o1.pickup == inst.problem.orders[0].pickup
    # Free at 150 s, the open break is taken first (earliest policy), so the stand-in is
    # due at 180 s.
    assert (o1.pickup_window.start, o1.pickup_window.end) == (180, 180)
    assert o1.pickup_service_time == 0
    assert o1.driver_id == "d1"
    d1 = res.instance.problem.drivers[0]
    assert (d1.shift.start, d1.breaks) == (180, ())
    assert o2 == inst.problem.orders[1]
    assert res.plan.route_for("d1") is not None
    assert res.plan.unassigned == ("o2",)
    assert res.original_orders(["o2", "anchor:d1"]) == [1]
    d1_route = res.plan.route_for("d1")
    assert d1_route is not None
    assert [s.order_id for s in d1_route.stops] == ["anchor:d1", "anchor:d1", "o1", "o1"]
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
    o2, _ = res.instance.problem.orders
    assert o2.pickup_window.end == pytest.approx(1200)
    assert o2.delivery_window.end == pytest.approx(1300)
    assert res.instance.problem.drivers[0].shift.end == pytest.approx(2000)
    assert check_solution(res.instance, res.plan).is_feasible


def test_a_driver_out_on_the_road_still_pays_for_the_trip_home() -> None:
    # Hypothesis found this: d0 is at 0.4 with one order left. Giving that order to d1
    # looked like a saving because d0's empty route cost nothing, but d0 still has to
    # drive home, so in reality it was 200 m longer.
    inst = line_instance(
        [order("o1", 0.0, 0.4, pw=(0, 0), dw=(400, 400)), order("o2", 0.4, 0.4, pw=(401, 2000))],
        [driver("d0", shift=(0, 2000)), driver("d1", depot=0.3, shift=(0, 2000))],
    )
    seen: list[Residual] = []

    class Look(FixedPlan):
        def decide(self, sim: Simulator, released: Sequence[int], trigger: str) -> Decision:
            if trigger == "tick":
                seen.append(residual_now(sim))
            return super().decide(sim, released, trigger)

    plan = Solution.model_validate(
        {"routes": [{"driver_id": "d0", "stops": [
            {"order_id": o, "kind": k} for o in ("o1", "o2") for k in ("pickup", "delivery")
        ]}]}
    )  # fmt: skip
    Simulator(inst, Look(plan), tick=400).run()
    res = seen[0]  # at 400 s: d0 is about to deliver o1 at 0.4, with o2 next
    assert res.anchors == {"anchor:d0"}
    anchor = [{"order_id": "anchor:d0", "kind": k} for k in ("pickup", "delivery")]
    o2 = [{"order_id": "o2", "kind": k} for k in ("pickup", "delivery")]
    moved = Solution.model_validate(
        {"routes": [{"driver_id": "d0", "stops": anchor}, {"driver_id": "d1", "stops": o2}]}
    )
    kept = check_solution(res.instance, res.plan)
    other = check_solution(res.instance, moved)
    assert kept.is_feasible
    assert other.is_feasible
    assert kept.cost.distance == pytest.approx(400)  # o2 where d0 is, then home
    assert other.cost.distance == pytest.approx(400 + 200)  # d0 home, d1 there and back
