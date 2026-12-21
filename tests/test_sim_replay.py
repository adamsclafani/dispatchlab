"""Replaying a simulated day from its log."""

import math
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from dispatchlab.bench.generator import CityConfig, generate_city
from dispatchlab.instance import Instance
from dispatchlab.models import Stop, StopKind
from dispatchlab.sim import DelayModel, Policy, Scenario, build_replay, simulate
from dispatchlab.sim.dispatch import Reoptimizer
from dispatchlab.sim.engine import Simulator
from dispatchlab.sim.replay import DriverTrack, Replay
from tests.strategies import random_instances
from tests.test_sim_engine import break_days

Log = list[dict[str, Any]]
Run = tuple[float, float]


def where(replay: Replay, t: float) -> tuple[float, str, str]:
    """Driver d1's position on the line, status and place at ``t``."""
    frame = replay.drivers[0].at(t)
    return round(frame.point[1], 9), frame.status, replay.places[frame.place].label


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        (
            "road",  # 0.1 -> 1.1, 1000 s of driving with a break from 300 to 400 s
            {
                250: (0.25, "driving", "o1 delivery"),
                300: (0.3, "break", "o1 delivery"),
                350: (0.3, "break", "o1 delivery"),
                800: (0.7, "driving", "o1 delivery"),
                1200: (1.1, "driving", "d1 end depot"),  # service takes no time
            },
        ),
        (
            "arrival",  # at the pickup from 100 s, break 300-400, service at 500
            {
                50: (0.05, "driving", "o1 pickup"),
                200: (0.1, "waiting", "o1 pickup"),
                350: (0.1, "break", "o1 pickup"),
                450: (0.1, "waiting", "o1 pickup"),
                500: (0.1, "driving", "o1 delivery"),  # service takes no time here
            },
        ),
        (
            "end",  # home from 0.6 at half time: 300 -> 600 s, break 700-800, check-in
            {
                450: (0.3, "driving", "d1 end depot"),
                650: (0.0, "waiting", "d1 end depot"),
                750: (0.0, "break", "d1 end depot"),
                800: (0.0, "idle", "d1 end depot"),
            },
        ),
        (
            "stop",  # earliest policy: break at the delivery 200-300, then home
            {
                250: (0.2, "break", "o1 delivery"),
                400: (0.1, "driving", "d1 end depot"),
            },
        ),
    ],
)
def test_drivers_are_placed_around_their_breaks(
    case: str, expected: dict[float, tuple[float, str, str]]
) -> None:
    sim = break_days()[case]
    replay = build_replay(sim.instance.problem, sim.log)
    for t, place in expected.items():
        assert where(replay, t) == place, t


def without_break_details(log: Log) -> Log:
    return [
        {k: v for k, v in e.items() if k not in ("at", "since")} if e["event"] == "break" else e
        for e in log
    ]


def test_logs_without_break_details_replay_too() -> None:
    days = break_days()
    for case in ("road", "arrival", "stop"):
        sim = days[case]
        new = build_replay(sim.instance.problem, sim.log)
        old = build_replay(sim.instance.problem, without_break_details(sim.log))
        assert old.drivers == new.drivers
    # Home at 600 s and on a break from 700 s: without `since`, the driver seems to
    # drive until the break starts.
    sim = days["end"]
    old = build_replay(sim.instance.problem, without_break_details(sim.log))
    assert where(old, 650) == (0.075, "driving", "d1 end depot")
    assert where(old, 700) == (0.0, "break", "d1 end depot")
    assert where(old, 800) == (0.0, "idle", "d1 end depot")


def test_plans_and_stops_follow_the_day() -> None:
    sim = break_days()["road"]
    replay = build_replay(sim.instance.problem, sim.log)
    track = replay.drivers[0]
    label = {n: p.label for n, p in enumerate(replay.places)}
    assert [(t, [label[p] for p in plan]) for t, plan in track.plans] == [
        (0, ["o1 delivery"]),  # o1 pickup is committed at once
        (100, []),
    ]
    states = [(s.t, s.status, s.driver) for s in replay.stops[1]]  # o1 delivery
    assert states == [(0, "planned", "d1"), (100, "next", "d1"), (1200, "done", "d1")]
    (decision,) = replay.decisions
    assert (decision.t, decision.trigger, decision.accepted) == (0, "release", ("o1",))
    assert decision.info == {"solver": "fixed"}


def driving_runs(replay: Replay, track: DriverTrack) -> list[tuple[float, list[Run]]]:
    """Per leg, its length and each stretch of driving on it: (time, distance)."""
    frames = track.keyframes
    runs: list[tuple[float, list[Run]]] = []
    for i in range(1, len(frames)):
        f, g = frames[i - 1], frames[i]
        if f.status == "driving":
            if i == 1 or frames[i - 2].place != f.place:  # a leg runs until the place changes
                runs.append((math.dist(f.point, replay.places[f.place].point), []))
            runs[-1][1].append((g.t - f.t, math.dist(f.point, g.point)))
    return runs


def check_legs(replay: Replay, instance: Instance, delays: DelayModel, seed: int, log: Log) -> None:
    """Each leg takes as long to drive as the delay model says, at constant speed."""
    idx = instance.nodes
    for k, track in enumerate(replay.drivers):
        runs = driving_runs(replay, track)
        legs = [e for e in log if e["event"] == "depart" and e["driver"] == track.id]
        assert len(runs) == len(legs)
        prev = idx.start(k)
        for e, (length, run) in zip(legs, runs, strict=True):
            if e["stop"] == "end depot":
                node = idx.end(k)
            else:
                node = idx.node_for(Stop(order_id=e["order"], kind=StopKind(e["stop"])))
            planned = float(instance.matrix.duration[prev, node])
            actual = delays.travel_time(planned, seed, prev, node)
            assert sum(t for t, _ in run) == pytest.approx(actual, abs=1e-6)
            for t, covered in run:
                assert covered == pytest.approx(length * t / actual if actual else 0, abs=1e-6)
            prev = node


def check_plans_and_stops(replay: Replay, log: Log) -> None:
    """Plans follow plan events and shrink at each departure, to its first stop; drivers
    serve where the stop is; driving to or serving a stop commits it."""
    point = {p.label: p.point for p in replay.places}
    tracks = {d.id: d for d in replay.drivers}
    plans: dict[str, list[str]] = {d: [] for d in tracks}
    for n, e in enumerate(log):
        t = e["t"]
        if e["event"] == "plan":
            plans = {d: list(e["routes"].get(d, [])) for d in plans}
        elif e["event"] == "depart" and "order" in e:
            assert plans[e["driver"]].pop(0) == f"{e['order']} {e['stop']}"
        elif e["event"] == "start":
            stop = point[f"{e['order']} {e['stop']}"]
            assert tracks[e["driver"]].at(t).point == pytest.approx(stop)
        if n + 1 < len(log) and log[n + 1]["t"] == t:
            continue  # check once every event at this time is in
        for d, plan in plans.items():
            assert [replay.places[p].label for p in tracks[d].plan_at(t)] == plan
        for track in replay.drivers:
            frame = track.at(t)
            if frame.status in ("driving", "serving") and frame.place < len(replay.stops):
                assert replay.stop_at(frame.place, t).status == "next"
    finals = {replay.stop_at(p, replay.end).status for p in range(len(replay.stops))}
    assert finals <= {"done", "rejected", "missed"}


def check_replay(instance: Instance, delays: DelayModel, seed: int, log: Log) -> None:
    """The replay agrees with the simulation that wrote ``log``."""
    replay = build_replay(instance.problem, log)
    check_legs(replay, instance, delays, seed, log)
    check_plans_and_stops(replay, log)


policies = st.sampled_from(["insert", "arrival", "periodic:5m", "periodic:2m,arrival"])


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(random_instances(max_orders=8, max_drivers=3), policies, st.booleans(), st.integers(0, 9))
def test_replay_agrees_with_random_days(
    instance: Instance, spec: str, reject: bool, seed: int
) -> None:
    policy = Policy.parse(spec, iterations=15, reject=reject)
    delays = DelayModel(spread=0.4, incident_rate=0.2, incident_minutes=(1, 5))
    sim = Simulator(
        instance, Reoptimizer(policy, seed=seed), delays=delays, seed=seed, tick=policy.period
    )
    sim.run()
    check_replay(instance, delays, seed, sim.log)


def test_replay_agrees_with_a_city_day() -> None:
    scenario = Scenario(
        problem=generate_city(CityConfig(n_orders=30, n_drivers=5, dynamic_share=0.5), seed=4),
        delays=DelayModel(spread=0.2, incident_rate=0.05),
    )
    result = simulate(scenario, Policy.parse("periodic:30m", iterations=20), seed=7)
    # This day has a break partway through a drive, not only at departure.
    last: dict[str, float] = {}
    midway = 0
    for e in result.log:
        if e["event"] == "break" and e["at"] == "road":
            midway += e["t"] > last[e["driver"]]
        if "driver" in e and e["event"] != "accept":
            last[e["driver"]] = e["t"]
    assert midway == 1
    check_replay(Instance.build(scenario.problem), scenario.delays, 7, result.log)
    replay = build_replay(scenario.problem, result.log)
    assert len(replay.decisions) == sum(e["event"] == "plan" for e in result.log)
    accepted = [e["order"] for e in result.log if e["event"] == "accept"]
    assert [o for d in replay.decisions for o in d.accepted] == accepted


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda log: [], "empty"),
        (lambda log: [*log, {**log[-1], "t": 0.0}], "goes back in time"),
        (lambda log: [*log, {"t": 9e9, "event": "missed", "order": "zz"}], "zz"),
        (lambda log: [{**e, "driver": "x"} if e["event"] == "start" else e for e in log], "'x'"),
        (lambda log: [e for e in log if e["event"] != "arrive"], "does not arrive"),
        (lambda log: [{"t": 0, "event": "plan", "routes": {"x": []}}, *log], r"\['x'\]"),
    ],
)
def test_logs_that_do_not_fit_the_problem_are_refused(change: Any, message: str) -> None:
    sim = break_days()["road"]
    with pytest.raises(ValueError, match=message):
        build_replay(sim.instance.problem, change(sim.log))
