import statistics
from pathlib import Path

import pytest
from pydantic import ValidationError

from dispatchlab.models import Problem
from dispatchlab.sim.scenario import DelayModel, Scenario


def test_exact_model_returns_planned_times() -> None:
    model = DelayModel()
    assert model.is_exact
    assert model.travel_time(123.4, 7, 1, 2) == 123.4


def test_draws_depend_only_on_seed_and_leg() -> None:
    model = DelayModel(spread=0.3, incident_rate=0.2)
    legs = [(a, b) for a in range(5) for b in range(5)]
    forward = {leg: model.travel_time(600, 7, *leg) for leg in legs}
    backward = {leg: model.travel_time(600, 7, *leg) for leg in reversed(legs)}
    assert forward == backward
    assert model.travel_time(600, 8, 1, 2) != forward[1, 2]
    assert forward[2, 1] != forward[1, 2]


def test_factor_has_mean_one_and_incidents_add_minutes() -> None:
    noise = DelayModel(spread=0.2)
    factors = [noise.travel_time(1000, 1, a, a + 1) / 1000 for a in range(4000)]
    assert statistics.fmean(factors) == pytest.approx(1.0, abs=0.02)
    incidents = DelayModel(incident_rate=0.25, incident_minutes=(10, 20))
    extra = [incidents.travel_time(1000, 1, a, a + 1) - 1000 for a in range(4000)]
    hit = [x for x in extra if x > 0]
    assert len(hit) / len(extra) == pytest.approx(0.25, abs=0.03)
    assert min(hit) >= 600
    assert max(hit) <= 1200


def test_zero_length_legs_are_never_delayed() -> None:
    assert DelayModel(spread=1, incident_rate=1).travel_time(0, 1, 2, 3) == 0


def test_incident_range_is_validated() -> None:
    with pytest.raises(ValidationError, match="low <= high"):
        DelayModel(incident_minutes=(20, 10))


def test_scenario_reads_plain_problems_and_round_trips(
    tiny_problem_path: Path, tiny_problem: Problem, tmp_path: Path
) -> None:
    plain = Scenario.from_json_file(tiny_problem_path)
    assert plain.problem == tiny_problem
    assert plain.delays.is_exact
    scenario = Scenario(problem=tiny_problem, delays=DelayModel(spread=0.1))
    scenario.to_json_file(tmp_path / "s.json")
    assert Scenario.from_json_file(tmp_path / "s.json") == scenario
