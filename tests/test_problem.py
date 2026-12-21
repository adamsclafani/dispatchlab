import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from dispatchlab.models import Problem


def load_raw(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text())
    return data


def test_loads_fixture(tiny_problem: Problem) -> None:
    assert tiny_problem.name == "tiny"
    assert len(tiny_problem.orders) == 3
    assert tiny_problem.order("o3").release_time == 5400


def test_lookups(tiny_problem: Problem) -> None:
    assert tiny_problem.driver("d2").vehicle_id == "bike-1"
    assert tiny_problem.vehicle_of("d1").capacity.weight_kg == 600
    with pytest.raises(KeyError):
        tiny_problem.order("missing")


def test_json_round_trip(tiny_problem: Problem, tmp_path: Path) -> None:
    out = tmp_path / "problem.json"
    tiny_problem.to_json_file(out)
    assert Problem.from_json_file(out) == tiny_problem


def test_break_policy(tiny_problem_path: Path) -> None:
    raw = load_raw(tiny_problem_path)
    assert "break_policy" not in raw
    assert Problem.model_validate(raw).break_policy == "flexible"
    raw["break_policy"] = "earliest"
    assert Problem.model_validate(raw).break_policy == "earliest"
    raw["break_policy"] = "latest"
    with pytest.raises(ValidationError, match="break_policy"):
        Problem.model_validate(raw)


def test_rejects_duplicate_order_ids(tiny_problem_path: Path) -> None:
    raw = load_raw(tiny_problem_path)
    raw["orders"][1]["id"] = "o1"
    with pytest.raises(ValidationError, match=r"duplicate order ids: \['o1'\]"):
        Problem.model_validate(raw)


def test_rejects_unknown_vehicle(tiny_problem_path: Path) -> None:
    raw = load_raw(tiny_problem_path)
    raw["drivers"][0]["vehicle_id"] = "truck-9"
    with pytest.raises(ValidationError, match="unknown vehicles"):
        Problem.model_validate(raw)


def test_rejects_shared_vehicle(tiny_problem_path: Path) -> None:
    raw = load_raw(tiny_problem_path)
    raw["drivers"][1]["vehicle_id"] = "van-1"
    with pytest.raises(ValidationError, match="more than one driver"):
        Problem.model_validate(raw)


def test_rejects_order_pinned_to_unknown_driver(tiny_problem_path: Path) -> None:
    raw = load_raw(tiny_problem_path)
    raw["orders"][0]["driver_id"] = "nobody"
    with pytest.raises(ValidationError, match=r"orders pinned to unknown drivers: \['nobody'\]"):
        Problem.model_validate(raw)


def test_reports_all_errors_together(tiny_problem_path: Path) -> None:
    raw = load_raw(tiny_problem_path)
    raw["orders"][1]["id"] = "o1"
    raw["drivers"][0]["vehicle_id"] = "truck-9"
    with pytest.raises(ValidationError) as excinfo:
        Problem.model_validate(raw)
    message = str(excinfo.value)
    assert "duplicate order ids" in message
    assert "unknown vehicles" in message
