import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from dispatchlab.feasibility.breaks import can_postpone
from dispatchlab.feasibility.schedule import RouteEvaluator, break_start
from dispatchlab.feasibility.violations import ViolationKind, clock, duration
from dispatchlab.instance import Instance
from dispatchlab.models import BreakPolicy
from tests.helpers import driver, line_instance, order, with_unchecked_breaks


def kinds(instance: Instance, route: list[int], drv: int = 0) -> list[ViolationKind]:
    return [v.kind for v in RouteEvaluator(instance).evaluate(drv, route).violations]


def pd(instance: Instance, k: int = 0) -> tuple[int, int]:
    return instance.nodes.pickup(k), instance.nodes.delivery(k)


def test_simple_route_timing() -> None:
    inst = line_instance([order("o1", 0.1, 0.3, pickup_service_time=20)])
    p, d = pd(inst)
    sched = RouteEvaluator(inst).evaluate(0, [p, d])
    assert sched.feasible
    (vp, vd) = sched.visits
    assert (vp.arrival, vp.start, vp.departure) == (100, 100, 120)
    assert (vd.arrival, vd.start, vd.departure) == (320, 320, 320)
    assert sched.end_arrival == 620
    assert sched.distance == pytest.approx(600)
    assert sched.duration == 620


def test_early_arrival_waits_for_window() -> None:
    inst = line_instance([order("o1", 0.1, 0.2, pw=(500, 600))])
    p, d = pd(inst)
    vp, vd = RouteEvaluator(inst).evaluate(0, [p, d]).visits
    assert (vp.arrival, vp.start) == (100, 500)
    assert vd.arrival == 600


def test_release_time_delays_pickup() -> None:
    inst = line_instance([order("o1", 0.1, 0.2, release_time=300)])
    p, d = pd(inst)
    assert RouteEvaluator(inst).evaluate(0, [p, d]).visits[0].start == 300


def test_time_window_violation() -> None:
    inst = line_instance([order("o1", 0.1, 0.5, dw=(0, 200))])
    p, d = pd(inst)
    (v,) = RouteEvaluator(inst).evaluate(0, [p, d]).violations
    assert v.kind is ViolationKind.TIME_WINDOW
    assert v.order_id == "o1"
    assert v.stop_index == 1
    assert v.amount == pytest.approx(300)
    assert v.message == "d1: starts o1 delivery at 00:08, 5.0 min after the window closes at 00:03"


def test_precedence_violation() -> None:
    inst = line_instance([order("o1", 0.1, 0.2)])
    p, d = pd(inst)
    assert kinds(inst, [d, p]) == [ViolationKind.PRECEDENCE]


@pytest.mark.parametrize(
    ("load", "expected"),
    [
        ({"weight_kg": 60, "volume_m3": 1}, [ViolationKind.CAPACITY_WEIGHT]),
        ({"weight_kg": 10, "volume_m3": 6}, [ViolationKind.CAPACITY_VOLUME]),
        ({"weight_kg": 50, "volume_m3": 5}, []),
    ],
)
def test_capacity(load: dict[str, float], expected: list[ViolationKind]) -> None:
    # Two orders on board together: (o1 + o2) exceeds 100 kg / 10 m3 only when doubled.
    inst = line_instance([order("o1", 0.1, 0.4, load=load), order("o2", 0.2, 0.3, load=load)])
    p1, d1 = pd(inst, 0)
    p2, d2 = pd(inst, 1)
    assert kinds(inst, [p1, p2, d2, d1]) == expected
    # Served one at a time, the same orders always fit.
    assert kinds(inst, [p1, d1, p2, d2]) == []


def test_load_is_tracked_per_visit() -> None:
    inst = line_instance([order("o1", 0.1, 0.2, load={"weight_kg": 7, "volume_m3": 0.5})])
    p, d = pd(inst)
    vp, vd = RouteEvaluator(inst).evaluate(0, [p, d]).visits
    assert (vp.weight, vp.volume) == (7, 0.5)
    assert (vd.weight, vd.volume) == (0, 0)


def test_shift_end_violation() -> None:
    inst = line_instance([order("o1", 0.3, 0.4)], [driver("d1", shift=(0, 700))])
    p, d = pd(inst)
    (v,) = RouteEvaluator(inst).evaluate(0, [p, d]).violations
    assert v.kind is ViolationKind.SHIFT_END
    assert v.amount == pytest.approx(100)


def test_empty_route_goes_depot_to_depot() -> None:
    inst = line_instance(
        [order("o1", 0.1, 0.2)], [driver("d1", end_location={"lat": 0, "lon": 0.5})]
    )
    sched = RouteEvaluator(inst).evaluate(0, [])
    assert sched.feasible
    assert sched.end_arrival == 500


class TestEarliestBreaks:
    def test_break_already_open_is_taken_immediately(self) -> None:
        # Pickup service ends at 150, inside the break window [100, 1000].
        inst = line_instance(
            [order("o1", 0.1, 0.2, pickup_service_time=50)],
            [driver("d1", breaks=[(100, 1000, 30)])],
            break_policy="earliest",
        )
        p, d = pd(inst)
        sched = RouteEvaluator(inst).evaluate(0, [p, d])
        (brk,) = sched.breaks
        assert (brk.position, brk.start, brk.end) == (1, 150, 180)
        assert sched.visits[1].arrival == 280

    def test_break_waits_when_postponing_would_miss_it(self) -> None:
        # Window [50, 60]; the first stop is 100 s away, so the driver waits at the depot.
        inst = line_instance(
            [order("o1", 0.1, 0.2)], [driver("d1", breaks=[(50, 60, 30)])], break_policy="earliest"
        )
        p, d = pd(inst)
        sched = RouteEvaluator(inst).evaluate(0, [p, d])
        (brk,) = sched.breaks
        assert (brk.position, brk.start) == (0, 50)
        assert sched.visits[0].arrival == 180
        assert sched.feasible

    def test_break_postponed_to_a_later_stop(self) -> None:
        inst = line_instance(
            [order("o1", 0.1, 0.2)],
            [driver("d1", breaks=[(100, 500, 30)])],
            break_policy="earliest",
        )
        p, d = pd(inst)
        (brk,) = RouteEvaluator(inst).evaluate(0, [p, d]).breaks
        assert (brk.position, brk.start) == (1, 100)

    def test_break_not_required_after_the_route_ends(self) -> None:
        inst = line_instance(
            [order("o1", 0.1, 0.2)],
            [driver("d1", breaks=[(5000, 6000, 30)])],
            break_policy="earliest",
        )
        p, d = pd(inst)
        sched = RouteEvaluator(inst).evaluate(0, [p, d])
        assert sched.breaks == ()
        assert sched.feasible

    def test_break_missed_after_a_long_break(self) -> None:
        # The model rejects these breaks, since the second cannot follow the first.
        inst = with_unchecked_breaks(
            line_instance([order("o1", 0.1, 0.2)], break_policy="earliest"),
            [(0, 10, 100), (20, 30, 10)],
        )
        p, d = pd(inst)
        sched = RouteEvaluator(inst).evaluate(0, [p, d])
        (v,) = sched.violations
        assert v.kind is ViolationKind.BREAK_MISSED
        assert v.amount == pytest.approx(70)
        assert [b.start for b in sched.breaks] == [0, 100]


@settings(max_examples=200)
@given(
    xs=st.lists(st.integers(0, 20), min_size=4, max_size=4),
    ends=st.lists(st.integers(100, 4000), min_size=2, max_size=2),
    perm=st.permutations([0, 1, 2, 3]),
    shift_end=st.integers(500, 6000),
    brk=st.tuples(st.integers(0, 400), st.integers(0, 400), st.integers(1, 300)),
    policy=st.sampled_from(["flexible", "earliest"]),
)
def test_fail_fast_agrees_with_full_evaluation(  # noqa: PLR0917 - one per strategy
    xs: list[int],
    ends: list[int],
    perm: list[int],
    shift_end: int,
    brk: tuple[int, int, int],
    policy: BreakPolicy,
) -> None:
    a, w, dur = brk
    inst = line_instance(
        [
            order("o1", xs[0] / 10, xs[1] / 10, dw=(0, ends[0]), load={"weight_kg": 60}),
            order("o2", xs[2] / 10, xs[3] / 10, dw=(0, ends[1]), load={"weight_kg": 60}),
        ],
        [driver("d1", shift=(0, shift_end), breaks=[(a, min(a + w, shift_end), dur)])],
        break_policy=policy,
    )
    route = [inst.nodes.pickup(0) + i for i in perm]
    ev = RouteEvaluator(inst)
    assert ev.is_feasible(0, route) == ev.evaluate(0, route).feasible


@pytest.mark.parametrize(
    ("seconds", "expected"), [(0, "00:00"), (59, "00:00"), (3660, "01:01"), (90000, "25:00")]
)
def test_clock(seconds: float, expected: str) -> None:
    assert clock(seconds) == expected


@pytest.mark.parametrize(
    ("seconds", "expected"), [(45, "45 s"), (750, "12.5 min"), (7560, "2.1 h")]
)
def test_duration(seconds: float, expected: str) -> None:
    assert duration(seconds) == expected


@pytest.mark.parametrize(
    ("t", "next_done", "expected"),
    [
        (150, 400, 150),  # window open: take it now, even if it is late
        (50, 180, None),  # the next stop is done before the window closes: postpone
        (50, 250, 100),  # postponing would be too late: wait for the window
    ],
)
def test_break_start(t: float, next_done: float, expected: float | None) -> None:
    assert break_start(t, [(0, 50, 10), (100, 200, 10)], 1, next_done) == expected


@pytest.mark.parametrize(
    ("breaks", "done", "expected"),
    [
        ([(100, 200, 10)], 50, True),  # reached before the window opens
        ([(100, 200, 10)], 200, True),  # reached as the window closes
        ([(100, 200, 10)], 250, False),  # reached too late
        ([(100, 200, 10), (150, 205, 10)], 190, True),  # the second starts at 200
        ([(100, 200, 10), (150, 195, 10)], 190, False),  # the second would start at 200
        ([(100, 200, 10), (300, 310, 10), (305, 312, 10)], 190, True),  # waits from 300
    ],
)
def test_can_postpone(
    breaks: list[tuple[float, float, float]], done: float, expected: bool
) -> None:
    assert can_postpone(breaks, 0, done) is expected


def test_a_break_waits_when_postponing_it_would_make_the_next_one_late() -> None:
    # The first break (801-1392) could wait for the delivery, done at 1300, but the
    # second (802-851) waits behind it and would then be late: both are taken at the
    # pickup instead. Found by Hypothesis in the simulator tests (#21).
    inst = line_instance(
        [order("o0", 1.3, 0.3, pw=(0, 1500), dw=(0, 5000))],
        [driver("d0", depot=1.6, shift=(0, 3635), breaks=[(802, 851, 51), (801, 1392, 2)])],
        break_policy="earliest",
    )
    sched = RouteEvaluator(inst).evaluate(0, list(pd(inst)))
    assert sched.feasible
    assert [(b.break_index, b.position, b.start) for b in sched.breaks] == [
        (1, 1, 801),
        (0, 1, 803),
    ]
    assert [v.start for v in sched.visits] == [300, 1854]
