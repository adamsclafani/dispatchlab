from collections.abc import Callable, Sequence
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings

from dispatchlab.feasibility import RouteEvaluator
from dispatchlab.instance import Instance
from dispatchlab.models import Break, Solution
from dispatchlab.sim.engine import Decision, FixedPlan, Simulator, Status, rested
from dispatchlab.sim.scenario import DelayModel
from dispatchlab.solvers import GreedyInsertion
from tests.helpers import LineProvider, driver, line_instance, order
from tests.strategies import random_instances

PROPERTY = settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])


def released_at_zero(instance: Instance) -> Instance:
    """The same instance with every order known from the start."""
    problem = instance.problem
    orders = tuple(o.model_copy(update={"release_time": 0.0}) for o in problem.orders)
    return Instance.build(problem.model_copy(update={"orders": orders}), LineProvider())


def events(log: list[dict[str, Any]], driver_id: str, kind: str) -> list[dict[str, Any]]:
    return [e for e in log if e.get("driver") == driver_id and e["event"] == kind]


def run_fixed(instance: Instance, delays: DelayModel | None = None, seed: int = 0) -> Simulator:
    sim = Simulator(
        instance, FixedPlan(GreedyInsertion().solve(instance)), delays=delays, seed=seed
    )
    sim.run()
    return sim


def assert_runs_as_scheduled(sim: Simulator, plan: Solution) -> None:
    """The simulation served ``plan`` exactly at the times the scheduler gives."""
    instance = sim.instance
    assert sim.executed() == plan
    evaluator = RouteEvaluator(instance)
    idx = instance.nodes
    distance = 0.0
    for route in plan.routes:
        k = idx.driver_pos[route.driver_id]
        schedule = evaluator.evaluate(k, [idx.node_for(s) for s in route.stops])
        distance += schedule.distance
        arrivals = events(sim.log, route.driver_id, "arrive")
        assert [e["t"] for e in arrivals] == pytest.approx(
            [v.arrival for v in schedule.visits] + [schedule.end_arrival]
        )
        assert arrivals[-1]["stop"] == "end depot"
        starts = events(sim.log, route.driver_id, "start")
        assert [e["t"] for e in starts] == pytest.approx([v.start for v in schedule.visits])
        breaks = events(sim.log, route.driver_id, "break")
        assert [e["t"] for e in breaks] == pytest.approx([b.start for b in schedule.breaks])
        assert all(e["late"] == 0 for e in starts + breaks)
    assert sim.distance == pytest.approx(distance)


@PROPERTY
@given(random_instances(max_orders=8, max_drivers=3))
def test_without_delays_a_plan_runs_exactly_as_scheduled(instance: Instance) -> None:
    instance = released_at_zero(instance)
    assert_runs_as_scheduled(run_fixed(instance), GreedyInsertion().solve(instance))


@PROPERTY
@given(random_instances(max_orders=8, max_drivers=3))
def test_delays_change_times_but_not_the_routes(instance: Instance) -> None:
    instance = released_at_zero(instance)
    sim = run_fixed(instance, DelayModel(spread=0.4, incident_rate=0.3), seed=3)
    assert sim.executed() == GreedyInsertion().solve(instance)
    times = [e["t"] for e in sim.log]
    assert times == sorted(times)
    again = run_fixed(instance, DelayModel(spread=0.4, incident_rate=0.3), seed=3)
    assert again.log == sim.log


class Scripted:
    """A dispatcher that runs one function per call, in order."""

    def __init__(self, *steps: Callable[[Simulator], Decision]) -> None:
        self.steps = list(steps)

    def decide(self, sim: Simulator, released: Sequence[int], trigger: str) -> Decision:
        return self.steps.pop(0)(sim) if self.steps else Decision()


def two_orders() -> Instance:
    # o1 is picked up at 100 s, o2 is released at 3000 s.
    return line_instance(
        [order("o1", 0.1, 0.2), order("o2", 0.3, 0.4, release_time=3000)],
        [driver("d1", breaks=[(1000, 2000, 300)])],
    )


def plan_for(sim: Simulator, *orders: int) -> Decision:
    idx = sim.nodes
    stops = [n for o in orders for n in (idx.pickup(o), idx.delivery(o))]
    return Decision(plans={0: stops}, accepted=list(orders), info={"solver": "test"})


def test_idle_driver_resumes_from_the_end_depot_and_counts_its_rest() -> None:
    sim = Simulator(two_orders(), Scripted(lambda s: plan_for(s, 0), lambda s: plan_for(s, 1)))
    sim.run()
    kinds = [(e["event"], e.get("order", e.get("stop"))) for e in sim.log]
    assert kinds == [
        ("release", "o1"),
        ("plan", None),
        ("accept", "o1"),
        ("depart", "o1"),
        ("arrive", "o1"),
        ("start", "o1"),
        ("complete", "o1"),
        ("depart", "o1"),
        ("arrive", "o1"),
        ("start", "o1"),
        ("complete", "o1"),
        ("depart", "end depot"),
        ("arrive", "end depot"),
        ("release", "o2"),
        ("plan", None),
        ("accept", "o2"),
        ("rest", None),  # idle at the depot from 400 s to 3000 s covers the break
        ("depart", "o2"),
        ("arrive", "o2"),
        ("start", "o2"),
        ("complete", "o2"),
        ("depart", "o2"),
        ("arrive", "o2"),
        ("start", "o2"),
        ("complete", "o2"),
        ("depart", "end depot"),
        ("arrive", "end depot"),
    ]
    assert sim.log[16]["t"] == 3000
    assert sim.log[-1]["t"] == 3000 + 800


@pytest.mark.parametrize(
    ("windows", "idle_since", "now", "expected"),
    [
        ([(100, 150, 30)], 0, 130, 1),
        ([(100, 150, 30)], 0, 129, 0),  # not over yet
        ([(100, 150, 30)], 160, 400, 0),  # the window closed before the driver was idle
        # Overlapping windows: the second can only start when the first ends (#21).
        ([(0, 200, 100), (10, 200, 100)], 0, 150, 1),
        ([(0, 200, 100), (10, 200, 100)], 0, 200, 2),
        ([(0, 50, 10), (40, 45, 10)], 0, 100, 2),  # the second waits for its window
    ],
)
def test_rested_counts_breaks_taken_one_after_another(
    windows: list[tuple[float, float, float]], idle_since: float, now: float, expected: int
) -> None:
    breaks = [
        Break.model_validate({"window": {"start": a, "end": b}, "duration": d})
        for a, b, d in windows
    ]
    assert rested(breaks, idle_since, now) == expected


def test_commitment_of_a_travelling_driver() -> None:
    seen = []

    def look(sim: Simulator) -> Decision:
        seen.append(sim.commitment(0))
        return Decision()

    inst = line_instance(
        [order("o1", 0.1, 0.2, pickup_service_time=60), order("o2", 0.3, 0.4, release_time=50)],
        [driver("d1")],
    )
    Simulator(inst, Scripted(lambda s: plan_for(s, 0), look)).run()
    c = seen[0]
    idx = inst.nodes
    assert c.node == idx.pickup(0)
    assert c.free_at == 100 + 60  # planned arrival plus service
    assert c.on_board == (0,)  # the committed pickup will be on board
    assert c.plan == (idx.delivery(0),)
    assert c.idle_since is None


def long_leg(*extra: dict[str, Any]) -> Instance:
    # The delivery is 1000 s from the pickup; the break window [300, 400] opens and
    # closes on the way.
    return line_instance(
        [order("o1", 0.1, 1.1, dw=(0, 1200)), *extra],
        [driver("d1", breaks=[(300, 400, 100)])],
        break_policy="flexible",
    )


def test_a_flexible_break_is_taken_on_the_way() -> None:
    sim = run_fixed(long_leg())
    trace = [(e["event"], e.get("stop"), e["t"]) for e in sim.log if e.get("driver") == "d1"]
    assert trace == [
        ("accept", None, 0),
        ("depart", "pickup", 0),
        ("arrive", "pickup", 100),
        ("start", "pickup", 100),
        ("complete", "pickup", 100),
        ("depart", "delivery", 100),
        ("break", None, 300),
        ("arrive", "delivery", 1200),
        ("start", "delivery", 1200),
        ("complete", "delivery", 1200),
        ("depart", "end depot", 1200),
        ("arrive", "end depot", 2300),
    ]


class HalfTime(DelayModel):
    """Every leg takes half its planned time."""

    def travel_time(self, planned: float, seed: int, origin: int, destination: int) -> float:
        return planned / 2


def break_days() -> dict[str, Simulator]:
    """Days with one break each, one per place a break can be taken."""
    return {
        # On the way to the delivery: depart, break, arrive.
        "road": run_fixed(long_leg()),
        # At the pickup, which opens after the break: arrive, break, start.
        "arrival": run_fixed(
            line_instance(
                [order("o1", 0.1, 0.2, pw=(500, 1000))],
                [driver("d1", breaks=[(300, 400, 100)])],
                break_policy="flexible",
            )
        ),
        # Leaving the delivery at 300 s, the driver plans to be home at 900 s and places
        # the break on the way, at 700 s. At half time it is home at 600 s and waits
        # there: depart, break, then arrive at the end depot once the break is over.
        "end": run_fixed(
            line_instance(
                [order("o1", 0.1, 0.6)],
                [driver("d1", breaks=[(700, 850, 100)])],
                break_policy="flexible",
            ),
            HalfTime(),
        ),
        # Earliest policy, at the delivery before setting off home.
        "stop": run_fixed(
            line_instance(
                [order("o1", 0.1, 0.2)],
                [driver("d1", breaks=[(150, 400, 100)])],
                break_policy="earliest",
            )
        ),
    }


@pytest.mark.parametrize(
    ("case", "before", "since", "t"),
    [
        ("road", "depart", 300, 300),
        ("arrival", "arrive", 100, 300),
        ("end", "depart", 600, 700),
        ("stop", "complete", 200, 200),
    ],
)
def test_breaks_record_where_and_since_when(case: str, before: str, since: float, t: float) -> None:
    log = [e for e in break_days()[case].log if e.get("driver") == "d1"]
    (n,) = [n for n, e in enumerate(log) if e["event"] == "break"]
    assert log[n - 1]["event"] == before
    assert log[n] == {
        "t": t,
        "event": "break",
        "driver": "d1",
        "at": "arrival" if case == "end" else case,
        "since": since,
        "end": t + 100,
        "late": 0.0,
    }
    if case == "end":
        assert log[n + 1]["event"] == "arrive"
        assert log[n + 1]["stop"] == "end depot"


def test_commitment_of_a_driver_on_a_break_on_the_way() -> None:
    seen = []

    def look(sim: Simulator) -> Decision:
        seen.append((sim.drivers[0].status, sim.commitment(0)))
        return Decision()

    inst = long_leg(order("o2", 0.3, 0.4, release_time=350))
    Simulator(inst, Scripted(lambda s: plan_for(s, 0), look)).run()
    status, c = seen[0]
    assert status is Status.BREAK
    assert c.node == inst.nodes.delivery(0)
    assert c.free_at == 1200  # the planned leg: 1000 s of driving and the break
    assert c.breaks_done == 1
    assert c.on_board == ()


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda s: plan_for(s, 0), "repeats o1 pickup"),  # the pickup is committed
        (lambda s: Decision(plans={0: []}), r"leaves orders on board: \[0\]"),
        (lambda s: Decision(plans={0: [s.nodes.end(0)]}), "contains a depot"),
        (lambda s: Decision(plans={0: [s.nodes.delivery(1)]}), "without carrying it"),
        (lambda s: Decision(plans={0: [s.nodes.delivery(0)] * 2}), "repeats a stop"),
    ],
)
def test_plans_that_break_a_commitment_are_refused(
    change: Callable[[Simulator], Decision], message: str
) -> None:
    inst = line_instance(
        [order("o1", 0.1, 0.2), order("o2", 0.3, 0.4, release_time=50)], [driver("d1")]
    )
    sim = Simulator(inst, Scripted(lambda s: plan_for(s, 0), change))
    with pytest.raises(RuntimeError, match=message):
        sim.run()


def test_ticks_stop_when_nothing_is_left() -> None:
    inst = line_instance([order("o1", 0.1, 0.2)], [driver("d1")])
    sim = Simulator(inst, FixedPlan(GreedyInsertion().solve(inst)), tick=100)
    sim.run()
    ticks = [e for e in sim.log if e["event"] == "plan" and e["trigger"] == "tick"]
    assert ticks == []  # FixedPlan writes no plan entry on ticks
    assert sim.log[-1] == {"t": 400.0, "event": "arrive", "driver": "d1",
                           "stop": "end depot", "overtime": 0.0}  # fmt: skip
    with pytest.raises(RuntimeError, match="runs only once"):
        sim.run()
    with pytest.raises(ValueError, match="positive"):
        Simulator(inst, FixedPlan(GreedyInsertion().solve(inst)), tick=0)


def test_orders_outside_a_fixed_plan_are_rejected_and_unplanned_ones_missed() -> None:
    inst = line_instance(
        [order("o1", 0.1, 0.2), order("o2", 0.3, 0.4, release_time=50)], [driver("d1")]
    )
    sim = Simulator(inst, Scripted(lambda s: plan_for(s, 0)))
    sim.run()
    assert [e for e in sim.log if e["event"] == "missed"] == [
        {"t": 400.0, "event": "missed", "order": "o2"}
    ]
    plan = GreedyInsertion().solve(line_instance([order("o1", 0.1, 0.2)]))
    sim = Simulator(inst, FixedPlan(plan))
    sim.run()
    assert [e["order"] for e in sim.log if e["event"] == "reject"] == ["o2"]
    assert sim.executed().unassigned == ("o2",)
