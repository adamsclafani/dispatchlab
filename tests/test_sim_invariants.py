"""Invariants of the simulation, checked from the event log alone.

The engine refuses plans that break a rule; these tests check the log it writes, so a
bug that slipped past both the engine's checks and the dispatcher would still show.
"""

from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from dispatchlab.bench.generator import CityConfig, generate_city
from dispatchlab.instance import Instance
from dispatchlab.sim import DelayModel, Policy, Scenario, simulate
from dispatchlab.sim.dispatch import Reoptimizer
from dispatchlab.sim.engine import Simulator
from tests.strategies import random_instances

Log = list[dict[str, Any]]


def label(e: dict[str, Any]) -> str:
    return f"{e['order']} {e['stop']}" if "order" in e else e["stop"]


def check_driver_timelines(log: Log) -> None:
    """Each driver is in one place at a time: depart X, arrive X, start X, complete X,
    then breaks or rests, then the next departure. Flexible breaks may also come between
    departing and arriving (on the way) or arriving and starting (at the stop). Times
    never go back."""
    state: dict[str, tuple[str | None, str | None, float]] = {}  # (last event, where, t)
    follows: dict[str, set[str | None]] = {
        "depart": {None, "complete", "break", "rest", "arrive"},
        "arrive": {"depart", "break"},
        "start": {"arrive", "break"},
        "complete": {"start"},
        "break": {None, "complete", "break", "rest", "arrive", "depart"},
        "rest": {"arrive", None, "rest"},
    }
    for e in log:
        if "driver" not in e or e["event"] == "accept":
            continue
        last, where, t = state.get(e["driver"], (None, None, -1.0))
        assert e["t"] >= t, e
        assert last in follows[e["event"]], (last, e)
        if e["event"] in ("arrive", "start", "complete"):
            assert label(e) == where, (where, e)  # no diversion from the committed stop
        if e["event"] == "depart":
            where = label(e)
        if e["event"] == "arrive" and e["stop"] == "end depot":
            last = "arrive"
        state[e["driver"]] = (e["event"], where, e["t"])


def check_commitments(log: Log) -> None:
    """Completed and committed stops never appear in a later plan; picked-up orders are
    delivered by the same driver and stay in that driver's plan until then."""
    done: set[str] = set()
    committed: dict[str, str] = {}  # driver -> stop it is driving to, waiting at or serving
    carried: dict[str, str] = {}  # order -> driver
    for e in log:
        event = e["event"]
        if event == "depart" and "order" in e:
            committed[e["driver"]] = label(e)
        elif event == "complete":
            stop = label(e)
            assert stop not in done, e
            done.add(stop)
            committed.pop(e["driver"], None)
            if e["stop"] == "pickup":
                carried[e["order"]] = e["driver"]
            else:
                assert carried.pop(e["order"]) == e["driver"], e
        elif event == "plan":
            routes: dict[str, list[str]] = e["routes"]
            planned = [stop for route in routes.values() for stop in route]
            assert len(planned) == len(set(planned))
            assert not set(planned) & done
            assert not set(planned) & set(committed.values())
            for order, driver in carried.items():
                delivery = f"{order} delivery"
                assert delivery in routes.get(driver, []) or committed.get(driver) == delivery
    assert carried == {}


def check(log: Log) -> None:
    check_driver_timelines(log)
    check_commitments(log)


policies = st.sampled_from(["insert", "arrival", "periodic:5m", "periodic:2m,arrival"])


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(random_instances(max_orders=8, max_drivers=3), policies, st.booleans(), st.integers(0, 9))
def test_invariants_on_random_days(instance: Instance, spec: str, reject: bool, seed: int) -> None:
    policy = Policy.parse(spec, iterations=15, reject=reject)
    delays = DelayModel(spread=0.4, incident_rate=0.2, incident_minutes=(1, 5))
    sim = Simulator(
        instance, Reoptimizer(policy, seed=seed), delays=delays, seed=seed, tick=policy.period
    )
    sim.run()
    check(sim.log)


def test_invariants_on_a_city_day() -> None:
    scenario = Scenario(
        problem=generate_city(CityConfig(n_orders=40, n_drivers=6, dynamic_share=0.6), seed=4),
        delays=DelayModel(spread=0.3, incident_rate=0.1),
    )
    result = simulate(scenario, Policy.parse("periodic:10m,arrival", iterations=20), seed=2)
    check(result.log)
    plans = [e for e in result.log if e["event"] == "plan"]
    assert len(plans) > 10
    assert any(e["relaxed"] for e in plans)  # delays did make the plan late at some point


def city_log() -> Log:
    scenario = Scenario(
        problem=generate_city(CityConfig(n_orders=12, n_drivers=3, dynamic_share=0.5), seed=6),
    )
    return simulate(scenario, Policy.parse("periodic:20m", iterations=10)).log


def test_the_checks_catch_a_broken_log() -> None:
    log = city_log()
    check(log)
    first_complete = next(k for k, e in enumerate(log) if e["event"] == "complete")
    done = log[first_complete]
    replan = {"t": done["t"], "event": "plan", "routes": {done["driver"]: [label(done)]}}
    broken = [*log[: first_complete + 1], replan, *log[first_complete + 1 :]]
    with pytest.raises(AssertionError):
        check_commitments(broken)  # a completed stop planned again

    pickup = next(e for e in log if e["event"] == "complete" and e["stop"] == "pickup")
    wanted = {"event": "complete", "order": pickup["order"], "stop": "delivery"}
    delivery = next(k for k, e in enumerate(log) if wanted.items() <= e.items())
    other = {**log[delivery], "driver": "someone else"}
    with pytest.raises(AssertionError):
        check_commitments([*log[:delivery], other, *log[delivery + 1 :]])

    first_arrive = next(k for k, e in enumerate(log) if e["event"] == "arrive")
    with pytest.raises(AssertionError):
        check_driver_timelines([*log[:first_arrive], *log[first_arrive + 1 :]])
