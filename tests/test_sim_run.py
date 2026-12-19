from pathlib import Path

import pytest

from dispatchlab.bench.generator import CityConfig, generate_city
from dispatchlab.feasibility import check_solution
from dispatchlab.instance import Instance
from dispatchlab.sim import DelayModel, Policy, Scenario, read_log, simulate
from tests.helpers import LineProvider, driver, order, problem


def late_day() -> Scenario:
    return Scenario(
        problem=problem(
            [order("o1", 0.1, 0.5), order("o2", 0.6, 0.7, pw=(0, 650), dw=(0, 750))],
            [driver("d1", shift=(0, 1500))],
        ),
        delays=DelayModel(incident_rate=1, incident_minutes=(10, 10)),  # +600 s per leg
    )


def test_metrics_of_a_late_day() -> None:
    result = simulate(late_day(), Policy(iterations=0), provider=LineProvider())
    m = result.metrics
    # Arrivals: o1 pickup 700, delivery 1700, o2 pickup 2400, delivery 3100, depot 4400.
    assert (m.orders, m.delivered, m.rejected, m.missed, m.on_time) == (2, 2, 0, 0, 1)
    assert m.on_time_rate == 0.5
    assert m.total_lateness == pytest.approx((2400 - 650) + (3100 - 750))
    assert m.max_lateness == pytest.approx(3100 - 750)
    assert m.overtime == pytest.approx(4400 - 1500)
    assert m.distance == pytest.approx(1400)
    assert (m.decisions, m.solver_runs, m.late_breaks) == (1, 0, 0)
    assert m.as_dict()["on_time_rate"] == 0.5
    # The routes themselves are fine with planned travel times: the delays made them late.
    instance = Instance.build(late_day().problem, LineProvider())
    assert check_solution(instance, result.executed).is_feasible


def test_log_round_trip(tmp_path: Path) -> None:
    result = simulate(late_day(), Policy(iterations=0), provider=LineProvider())
    result.write_log(tmp_path / "log.jsonl")
    lines = (tmp_path / "log.jsonl").read_text().splitlines()
    assert len(lines) == len(result.log)
    assert read_log(tmp_path / "log.jsonl") == result.log


def city_scenario() -> Scenario:
    config = CityConfig(n_orders=24, n_drivers=4, dynamic_share=0.5)
    return Scenario(
        problem=generate_city(config, seed=11),
        delays=DelayModel(spread=0.2, incident_rate=0.05),
    )


def test_same_scenario_policy_and_seed_give_the_same_log() -> None:
    scenario = city_scenario()
    policy = Policy.parse("periodic:30m,arrival", iterations=30)
    first = simulate(scenario, policy, seed=7)
    assert first.log == simulate(scenario, policy, seed=7).log
    assert first.log != simulate(scenario, policy, seed=8).log
    assert first.metrics.solver_runs > 2
    released = [e for e in first.log if e["event"] == "release"]
    assert len({e["t"] for e in released}) > 1  # orders really do arrive during the day
