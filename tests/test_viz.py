"""Route maps. Skipped without the ``viz`` extra."""

from collections.abc import Sequence

import pytest

pytest.importorskip("folium")

from dispatchlab.instance import Instance
from dispatchlab.models import Problem, Solution
from dispatchlab.solvers import GreedyInsertion
from dispatchlab.viz import route_map
from dispatchlab.viz.maps import PALETTE, UNASSIGNED_COLOR, LatLon
from tests.test_planar import planar_problem


def render(instance: Instance, solution: Solution, **kwargs: object) -> str:
    html: str = route_map(instance, solution, **kwargs).get_root().render()  # type: ignore[arg-type]
    return html


def test_tiny_map_shows_every_stop_with_its_schedule(tiny_problem_instance: Instance) -> None:
    solution = GreedyInsertion().solve(tiny_problem_instance)
    html = render(tiny_problem_instance, solution)

    assert "tile.openstreetmap.fr/hot" in html
    for order in tiny_problem_instance.problem.orders:
        assert f"{order.id} pickup" in html
        assert f"{order.id} delivery" in html
    # Popups carry the planned times, window and load.
    assert "Arrive 00:" in html
    assert "Window 00:00&ndash;01:00" in html
    assert "On board after: 12.5 kg" in html
    assert "Unassigned: 0" in html
    assert "3 of 3 orders on 1 route," in html
    assert "feasible" in html
    assert PALETTE[0] in html


def test_each_route_gets_its_own_color(tiny_problem: Problem) -> None:
    instance = Instance.build(tiny_problem)
    stops = [("o1", "d1"), ("o2", "d2"), ("o3", "d2")]
    solution = Solution.model_validate(
        {
            "routes": [
                {
                    "driver_id": d,
                    "stops": [
                        {"order_id": o, "kind": k}
                        for o, dd in stops
                        if dd == d
                        for k in ("pickup", "delivery")
                    ],
                }
                for d in ("d1", "d2")
            ]
        }
    )
    html = render(instance, solution)
    assert PALETTE[0] in html
    assert PALETTE[1] in html
    assert "d1: 2 stops" in html
    assert "d2: 4 stops" in html


def test_unassigned_orders_and_violations_are_shown(tiny_problem: Problem) -> None:
    instance = Instance.build(tiny_problem)
    # o1's delivery comes first: a precedence violation at stop 1.
    solution = Solution.model_validate(
        {
            "routes": [
                {
                    "driver_id": "d1",
                    "stops": [
                        {"order_id": "o1", "kind": "delivery"},
                        {"order_id": "o1", "kind": "pickup"},
                    ],
                }
            ],
            "unassigned": ["o2", "o3"],
        }
    )
    html = render(instance, solution)
    assert "Unassigned: 2" in html
    assert UNASSIGNED_COLOR in html
    assert "o2 pickup (unassigned)" in html
    assert "&#9888;" in html
    assert "violations" in html


def test_planar_problem_is_drawn_on_a_plane() -> None:
    problem = Problem.model_validate(planar_problem())
    instance = Instance.build(problem)
    solution = GreedyInsertion().solve(instance)
    html = render(instance, solution)
    assert "L.CRS.Simple" in html
    assert "openstreetmap.fr" not in html
    # Times are shown as plain numbers.
    assert "Arrive 5.0" in html


def test_geometry_draws_the_lines(tiny_problem_instance: Instance) -> None:
    seen: list[list[LatLon]] = []

    class Wiggly:
        def path(self, points: Sequence[LatLon]) -> list[LatLon]:
            seen.append(list(points))
            return [*points, (52.0, 4.0)]

    solution = GreedyInsertion().solve(tiny_problem_instance)
    html = render(tiny_problem_instance, solution, geometry=Wiggly())
    (points,) = seen
    assert len(points) == 2 + 6  # depots and six stops
    assert "[52.0, 4.0]" in html


def test_ids_are_escaped(tiny_problem: Problem) -> None:
    data = tiny_problem.model_dump()
    data["orders"][0]["id"] = "<script>x</script>"
    problem = Problem.model_validate(data)
    instance = Instance.build(problem)
    html = render(instance, Solution(unassigned=tuple(o.id for o in problem.orders)))
    assert "<script>x</script>" not in html
    assert "&lt;script&gt;" in html


def test_tiles_can_be_chosen(tiny_problem_instance: Instance) -> None:
    solution = GreedyInsertion().solve(tiny_problem_instance)
    url = "https://tiles.example.com/{z}/{x}/{y}.png"
    html = route_map(tiny_problem_instance, solution, tiles=url).get_root().render()
    assert "tiles.example.com/{z}" in html
    assert "Map tiles: tiles.example.com" in html
