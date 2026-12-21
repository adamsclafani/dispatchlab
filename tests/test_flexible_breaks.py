"""The flexible break policy in the scheduler (see dispatchlab.feasibility.breaks)."""

import random
from collections.abc import Sequence
from itertools import combinations_with_replacement
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from dispatchlab.feasibility import RouteEvaluator, ViolationKind
from dispatchlab.feasibility.breaks import BreakTable
from dispatchlab.feasibility.schedule import sorted_breaks
from dispatchlab.instance import Instance, NodeKind
from dispatchlab.models import BreakPolicy
from dispatchlab.models.primitives import EPS
from tests.helpers import LineProvider, driver, order
from tests.helpers import line_instance as any_line_instance
from tests.strategies import random_instances

FLEXIBLE: tuple[BreakPolicy] = ("flexible",)
TIMING = {ViolationKind.TIME_WINDOW, ViolationKind.BREAK_MISSED, ViolationKind.SHIFT_END}


def line_instance(orders: Sequence[dict[str, Any]], drivers: Sequence[dict[str, Any]]) -> Instance:
    return any_line_instance(orders, drivers, break_policy="flexible")


def pd(instance: Instance, k: int = 0) -> tuple[int, int]:
    return instance.nodes.pickup(k), instance.nodes.delivery(k)


def with_policy(instance: Instance, policy: BreakPolicy) -> Instance:
    problem = instance.problem.model_copy(update={"break_policy": policy})
    return Instance.build(problem, LineProvider())


class TestPlacement:
    def test_a_break_waits_for_a_later_leg(self) -> None:
        # Taking the break when its window opens, after the first pickup, would make the
        # first delivery (due at 250) late; after the delivery it fits.
        inst = line_instance(
            [order("o1", 0.1, 0.2, dw=(0, 250)), order("o2", 0.5, 0.6)],
            [driver("d1", breaks=[(100, 500, 100)])],
        )
        p1, d1 = pd(inst, 0)
        p2, d2 = pd(inst, 1)
        route = [p1, d1, p2, d2]
        sched = RouteEvaluator(inst).evaluate(0, route)
        assert sched.feasible
        (brk,) = sched.breaks
        assert (brk.position, brk.start, brk.end) == (2, 200, 300)
        assert [v.start for v in sched.visits] == [100, 200, 600, 700]
        earliest = RouteEvaluator(with_policy(inst, "earliest")).evaluate(0, route)
        assert [v.kind for v in earliest.violations] == [ViolationKind.TIME_WINDOW]

    def test_a_break_can_start_while_driving(self) -> None:
        # The delivery is 1000 s from the pickup and the window [300, 400] opens and
        # closes on the way: the driver pulls over at 300.
        inst = line_instance(
            [order("o1", 0.1, 1.1, dw=(0, 1200))], [driver("d1", breaks=[(300, 400, 100)])]
        )
        sched = RouteEvaluator(inst).evaluate(0, list(pd(inst)))
        assert sched.feasible
        (brk,) = sched.breaks
        assert (brk.position, brk.start) == (1, 300)
        assert [(v.arrival, v.start) for v in sched.visits] == [(100, 100), (1200, 1200)]
        earliest = RouteEvaluator(with_policy(inst, "earliest")).evaluate(0, list(pd(inst)))
        assert not earliest.feasible  # it waits at the pickup for the window instead

    def test_a_break_taken_while_waiting_costs_nothing(self) -> None:
        # The pickup is ready at 500, so a 200 s break on the way delays nothing. The
        # return at 800 is as early as without a break, and ties go to the earliest leg.
        inst = line_instance(
            [order("o1", 0.1, 0.2, pw=(500, 1000))], [driver("d1", breaks=[(0, 1000, 200)])]
        )
        sched = RouteEvaluator(inst).evaluate(0, list(pd(inst)))
        assert sched.feasible
        (brk,) = sched.breaks
        assert (brk.position, brk.start) == (0, 0)
        assert [(v.arrival, v.start) for v in sched.visits] == [(300, 500), (600, 600)]
        assert sched.end_arrival == 800

    def test_a_break_still_open_at_the_return_is_left_for_after_it(self) -> None:
        inst = line_instance(
            [order("o1", 0.1, 0.2, pickup_service_time=50)],
            [driver("d1", breaks=[(100, 1000, 30)])],
        )
        sched = RouteEvaluator(inst).evaluate(0, list(pd(inst)))
        assert sched.feasible
        assert sched.breaks == ()
        assert sched.end_arrival == 450

    def test_a_break_closed_at_the_return_must_be_taken(self) -> None:
        # Back at 400, after the window [100, 300]: the break goes on the earliest leg
        # that gets the driver back first (all of them do, at 450).
        inst = line_instance([order("o1", 0.1, 0.2)], [driver("d1", breaks=[(100, 300, 50)])])
        sched = RouteEvaluator(inst).evaluate(0, list(pd(inst)))
        assert sched.feasible
        (brk,) = sched.breaks
        assert (brk.position, brk.start) == (0, 100)
        assert sched.visits[0].arrival == 100
        assert sched.visits[0].start == 150
        assert sched.end_arrival == 450

    def test_infeasible_route_reports_where_every_placement_fails(self) -> None:
        # The break [110, 130] fits nowhere: on the first leg the pickup (due at 100) is
        # late, after the pickup the delivery (due at 200) is, and the driver is back
        # long after the window. The schedule gets as far as the pickup, then takes the
        # break on the next leg, since it could not wait any longer.
        inst = line_instance(
            [order("o1", 0.1, 0.2, pw=(100, 100), dw=(200, 200))],
            [driver("d1", breaks=[(110, 130, 50)])],
        )
        sched = RouteEvaluator(inst).evaluate(0, list(pd(inst)))
        (v,) = sched.violations
        assert v.kind is ViolationKind.TIME_WINDOW
        assert v.stop_index == 1
        assert v.amount == pytest.approx(50)
        assert [(b.position, b.start) for b in sched.breaks] == [(1, 110)]

    def test_two_breaks_on_one_leg(self) -> None:
        # A long leg: both breaks start on the way, one after the other.
        inst = line_instance(
            [order("o1", 0.1, 2.1, dw=(0, 2500))],
            [driver("d1", breaks=[(200, 300, 100), (250, 500, 100)])],
        )
        sched = RouteEvaluator(inst).evaluate(0, list(pd(inst)))
        assert sched.feasible
        assert [(b.position, b.start, b.end) for b in sched.breaks] == [
            (1, 200, 300),
            (1, 300, 400),
        ]
        assert sched.visits[1].arrival == 2300

    def test_empty_route(self) -> None:
        inst = line_instance([order("o1", 0.1, 0.2)], [driver("d1", breaks=[(0, 100, 50)])])
        sched = RouteEvaluator(inst).evaluate(0, [])
        assert sched.feasible


class TestBreakTable:
    def test_leg_timing(self) -> None:
        table = BreakTable([(100, 200, 50), (150, 400, 30)])
        assert table.ready(0, 500, 0, 0) == 500
        assert table.ready(0, 500, 0, 2) == 580  # drives around both breaks
        assert table.ready(0, 10, 0, 2) == 180  # waits for the windows
        assert table.starts(0, 0, 2) == [100, 150]
        assert table.starts(120, 0, 2) == [120, 170]
        assert table.arrival(0, 500, 0, 2) == 580
        assert table.arrival(0, 10, 0, 2) == 10  # both breaks at the next stop

    def test_limits(self) -> None:
        table = BreakTable([(100, 200, 50), (150, 220, 30)])
        assert table.limit[0][1] == 200
        assert table.limit[0][2] == 170  # the second must start by 220, after 50 s
        assert table.alive == [170, 220, float("inf")]


def brute_force(instance: Instance, k: int, route: list[int]) -> float | None:
    """Earliest return over every placement of driver ``k``'s breaks (each on a leg or
    after the return), simulated directly, or ``None`` if no placement is on time."""
    idx = instance.nodes
    drv = idx.problem.drivers[k]
    specs = sorted_breaks(drv)
    dur = instance.matrix.duration
    path = [idx.start(k), *route, idx.end(k)]
    legs = len(path) - 1
    best = None
    for choice in combinations_with_replacement(range(legs + 1), len(specs)):
        t = drv.shift.start
        ok = True
        for g in range(legs):
            nxt = path[g + 1]
            done, length = t, 0.0
            for b in (b for b, c in enumerate(choice) if c == g):
                a, close, d = specs[b]
                start = max(done, a)
                ok &= start <= close + EPS
                done, length = start + d, length + d
            ready = max(done, t + float(dur[path[g], nxt]) + length)
            if idx.kind[nxt] is NodeKind.END:
                ok &= ready <= drv.shift.end + EPS
                t = ready
            else:
                start = max(ready, idx.ready[nxt])
                ok &= start <= idx.due[nxt] + EPS
                t = start + idx.service[nxt]
        done = t
        for b in (b for b, c in enumerate(choice) if c == legs):
            a, close, d = specs[b]
            start = max(done, a)
            ok &= start <= close + EPS
            done = start + d
        if ok and (best is None or t < best):
            best = t
    return best


def random_route(instance: Instance, rnd: random.Random) -> list[int]:
    """Some of the orders, in a random order with each pickup before its delivery."""
    idx = instance.nodes
    route: list[int] = []
    for o in range(idx.n_orders):
        if rnd.random() < 0.7:
            i = rnd.randint(0, len(route))
            j = rnd.randint(i, len(route))
            route[j:j] = [idx.delivery(o)]
            route[i:i] = [idx.pickup(o)]
    return route


PROPERTY = settings(max_examples=400, deadline=None, suppress_health_check=[HealthCheck.too_slow])


@PROPERTY
@given(
    instance=random_instances(max_orders=4, max_drivers=1, policies=FLEXIBLE),
    seed=st.integers(0, 2**32),
)
def test_scheduler_finds_the_earliest_return_of_any_placement(
    instance: Instance, seed: int
) -> None:
    route = random_route(instance, random.Random(seed))
    sched = RouteEvaluator(instance).evaluate(0, route)
    on_time = not any(v.kind in TIMING for v in sched.violations)
    best = brute_force(instance, 0, route)
    assert on_time == (best is not None)
    if best is not None:
        assert sched.end_arrival == pytest.approx(best)


@PROPERTY
@given(
    instance=random_instances(max_orders=5, max_drivers=1, policies=FLEXIBLE),
    seed=st.integers(0, 2**32),
)
def test_flexible_accepts_every_route_earliest_accepts(instance: Instance, seed: int) -> None:
    route = random_route(instance, random.Random(seed))
    if RouteEvaluator(with_policy(instance, "earliest")).is_feasible(0, route):
        assert RouteEvaluator(instance).is_feasible(0, route)


@PROPERTY
@given(
    instance=random_instances(max_orders=5, max_drivers=1, policies=FLEXIBLE),
    seed=st.integers(0, 2**32),
)
def test_reported_breaks_are_consistent(instance: Instance, seed: int) -> None:
    """Breaks in order, one after another, each on the leg it names, inside its window
    when the route is feasible, and never during service."""
    route = random_route(instance, random.Random(seed))
    sched = RouteEvaluator(instance).evaluate(0, route)
    drv = instance.problem.drivers[0]
    leave = [drv.shift.start, *(v.departure for v in sched.visits)]
    reach = [*(v.start for v in sched.visits), sched.end_arrival]
    done = drv.shift.start
    for b in sched.breaks:
        brk = drv.breaks[b.break_index]
        assert b.start >= max(done, brk.window.start) - EPS
        assert leave[b.position] - EPS <= b.start
        assert b.end <= reach[b.position] + EPS
        if sched.feasible:
            assert b.start <= brk.window.end + EPS
        done = b.end
