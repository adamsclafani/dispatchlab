"""Replay maps. Skipped without the ``viz`` extra."""

import json
import re
from typing import Any

import pytest

pytest.importorskip("folium")

from dispatchlab.instance import Instance
from dispatchlab.models import Problem
from dispatchlab.sim import FixedPlan, Simulator
from dispatchlab.solvers import GreedyInsertion
from dispatchlab.viz import replay_map
from dispatchlab.viz.maps import PALETTE
from tests.test_planar import planar_problem
from tests.test_sim_engine import break_days


def render(problem: Problem, log: list[dict[str, Any]], **kwargs: Any) -> str:
    html: str = replay_map(problem, log, **kwargs).get_root().render()
    return html


def payload(html: str) -> dict[str, Any]:
    match = re.search(r"dispatchlabReplay\(map_\w+, (\{.*\})\);", html)
    assert match is not None
    data: dict[str, Any] = json.loads(match.group(1))
    return data


def test_the_page_carries_the_day_and_its_script() -> None:
    sim = break_days()["road"]
    html = render(sim.instance.problem, sim.log)
    assert "function dispatchlabReplay(map, data)" in html
    assert ".dl-bar" in html  # the styles
    assert "tile.openstreetmap.fr/hot" in html
    data = payload(html)
    assert data["planar"] is False
    assert (data["start"], data["end"]) == (0, 2300)
    assert data["labels"][:2] == ["o1 pickup", "o1 delivery"]
    (driver,) = data["drivers"]
    assert driver["id"] == "d1"
    assert driver["color"] == PALETTE[0]
    # The break on the road: pulled over at 0.3, 200 s into the drive to the delivery.
    assert [300, 0.0, 0.3, "break", 1] in driver["frames"]
    assert driver["plans"] == [[0, [1]], [100, []]]
    assert data["stops"][1] == [[0, "planned", 0], [100, "next", 0], [1200, "done", 0]]
    assert data["decisions"] == [
        {"t": 0, "trigger": "release", "solver": "fixed", "accepted": ["o1"], "rejected": []}
    ]
    assert [e[1] for e in data["events"]] == ["release", "accept"]


def test_rejected_orders_are_in_the_day() -> None:
    inst = Instance.build(break_days()["road"].instance.problem)
    plan = GreedyInsertion().solve(inst)
    data = inst.problem.model_dump(mode="json")
    extra = {**data["orders"][0], "id": "o2", "release_time": 50.0}
    problem = Problem.model_validate({**data, "orders": [*data["orders"], extra]})
    sim = Simulator(Instance.build(problem), FixedPlan(plan))
    sim.run()
    day = payload(render(problem, sim.log))
    assert day["stops"][2] == [[0, "hidden", -1], [50, "rejected", -1]]
    assert ["o2"] not in [d["rejected"] for d in day["decisions"]]  # FixedPlan logs no plan
    assert [50, "reject"] in day["events"]


def test_ids_cannot_break_out_of_the_script() -> None:
    sim = break_days()["road"]
    data = sim.instance.problem.model_dump(mode="json")
    data["name"] = "</script><script>alert(1)</script>"
    html = render(Problem.model_validate(data), sim.log)
    assert "<script>alert(1)" not in html
    assert payload(html)["name"] == data["name"]


def test_planar_days_are_drawn_on_a_plane() -> None:
    problem = Problem.model_validate(planar_problem())
    instance = Instance.build(problem)
    sim = Simulator(instance, FixedPlan(GreedyInsertion().solve(instance)))
    sim.run()
    html = render(problem, sim.log)
    assert "L.CRS.Simple" in html
    assert "openstreetmap.fr" not in html
    data = payload(html)
    assert data["planar"] is True
    x, y = problem.orders[0].pickup.coords()
    assert data["places"][0] == [y, x]


def test_tiles_can_be_chosen() -> None:
    sim = break_days()["road"]
    html = render(sim.instance.problem, sim.log, tiles="https://tiles.example.com/{z}/{x}/{y}.png")
    assert "tiles.example.com/{z}" in html
    assert "Map tiles: tiles.example.com" in html


def test_a_log_from_another_problem_is_refused() -> None:
    sim = break_days()["road"]
    data = sim.instance.problem.model_dump(mode="json")
    data["drivers"][0]["id"] = "d9"
    with pytest.raises(ValueError, match=r"does not have: \['d1'\]"):
        replay_map(Problem.model_validate(data), sim.log)
