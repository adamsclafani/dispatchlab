from collections import Counter

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from dispatchlab.bench.generator import CityConfig, generate_city
from dispatchlab.instance import Instance
from dispatchlab.sim.dispatch import Policy, Reoptimizer, parse_duration
from dispatchlab.sim.engine import Simulator
from dispatchlab.sim.scenario import DelayModel
from dispatchlab.solvers import ALNS
from tests.helpers import driver, line_instance, order
from tests.strategies import random_instances
from tests.test_sim_engine import assert_runs_as_scheduled, released_at_zero

PROPERTY = settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])


def simulate(
    instance: Instance, policy: Policy, *, seed: int = 0, delays: DelayModel | None = None
) -> tuple[Simulator, Reoptimizer]:
    dispatcher = Reoptimizer(policy, seed=seed)
    sim = Simulator(instance, dispatcher, delays=delays, seed=seed, tick=policy.period)
    sim.run()
    return sim, dispatcher


@pytest.mark.parametrize(
    ("spec", "period", "on_release", "name"),
    [
        ("insert", None, False, "insert"),
        ("arrival", None, True, "arrival"),
        ("periodic:10m", 600, False, "periodic:10m"),
        ("arrival, periodic:90s", 90, True, "periodic:90s,arrival"),
        ("periodic:1.5h", 5400, False, "periodic:90m"),
        ("periodic:45", 45, False, "periodic:45s"),
    ],
)
def test_policy_parse(spec: str, period: float | None, on_release: bool, name: str) -> None:
    policy = Policy.parse(spec, iterations=7)
    assert (policy.period, policy.on_release, policy.iterations) == (period, on_release, 7)
    assert policy.name == name
    assert Policy.parse(policy.name, iterations=7) == policy


@pytest.mark.parametrize(
    ("spec", "message"),
    [("hourly", "unknown policy"), ("periodic:soon", "not a duration"), ("periodic:0", "positive")],
)
def test_policy_parse_errors(spec: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        Policy.parse(spec)
    with pytest.raises(ValueError, match="at least 0"):
        Policy(iterations=-1)
    assert parse_duration(" 2m ") == 120


@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(random_instances(max_orders=8, max_drivers=3), st.integers(0, 3))
def test_with_everything_known_at_the_start_it_is_the_offline_solve(
    instance: Instance, seed: int
) -> None:
    instance = released_at_zero(instance)
    sim, _ = simulate(instance, Policy.parse("arrival", iterations=40), seed=seed)
    assert_runs_as_scheduled(sim, ALNS(max_iterations=40).solve(instance, seed=seed))


def test_offline_equivalence_on_a_city_problem() -> None:
    problem = generate_city(CityConfig(n_orders=20, n_drivers=4), seed=3)
    instance = Instance.build(problem)
    sim, dispatcher = simulate(instance, Policy(iterations=100), seed=5)
    assert_runs_as_scheduled(sim, ALNS(max_iterations=100).solve(instance, seed=5))
    assert len(dispatcher.runs) == 1


@PROPERTY
@given(random_instances(max_orders=8, max_drivers=3))
def test_periodic_replanning_never_drives_further_without_delays(instance: Instance) -> None:
    instance = released_at_zero(instance)
    offline, _ = simulate(instance, Policy(iterations=20), seed=1)
    replanned, _ = simulate(instance, Policy(period=300, iterations=20), seed=1)
    assert replanned.distance <= offline.distance + 1e-6
    assert replanned.executed().assigned_order_ids() == offline.executed().assigned_order_ids()
    assert [e for e in replanned.log if e.get("late", 0) > 0] == []


policies = st.sampled_from(["insert", "arrival", "periodic:5m", "periodic:5m,arrival"])


@PROPERTY
@given(
    random_instances(max_orders=8, max_drivers=3),
    policies,
    st.booleans(),
    st.integers(0, 3),
)
def test_every_order_ends_exactly_once_and_runs_repeat(
    instance: Instance, spec: str, reject: bool, seed: int
) -> None:
    policy = Policy.parse(spec, iterations=15, reject=reject)
    delays = DelayModel(spread=0.4, incident_rate=0.2, incident_minutes=(1, 5))
    sim, _ = simulate(instance, policy, seed=seed, delays=delays)
    ends = Counter(e["order"] for e in sim.log if e["event"] in ("reject", "missed"))
    for e in sim.log:
        if e["event"] == "complete" and e["stop"] == "delivery":
            ends[e["order"]] += 1
    assert ends == Counter(o.id for o in instance.problem.orders)
    accepted = {e["order"] for e in sim.log if e["event"] == "accept"}
    assert accepted == sim.executed().assigned_order_ids()
    if reject:
        assert not any(e["event"] == "missed" for e in sim.log)
    again, _ = simulate(instance, policy, seed=seed, delays=delays)
    assert again.log == sim.log


def test_an_order_that_never_fits_is_rejected_or_missed() -> None:
    inst = line_instance(
        [order("o1", 0.1, 0.2), order("o2", 1.5, 1.6, pw=(0, 1000), release_time=200)],
        [driver("d1", shift=(0, 2000))],
    )
    sim, dispatcher = simulate(inst, Policy(reject=True, iterations=5))
    assert [(e["event"], e["order"]) for e in sim.log if e["event"] in ("reject", "missed")] == [
        ("reject", "o2")
    ]
    sim, dispatcher = simulate(inst, Policy(reject=False, period=100, iterations=5))
    assert [(e["event"], e["order"]) for e in sim.log if e["event"] in ("reject", "missed")] == [
        ("missed", "o2")
    ]
    plans = [e for e in sim.log if e["event"] == "plan"]
    assert plans[-1]["waiting"] == 1
    assert {run.trigger for run in dispatcher.runs} == {"release", "tick"}
