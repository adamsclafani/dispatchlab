import pytest

from dispatchlab.bench.generator import CityConfig, generate_city
from dispatchlab.feasibility import check_solution
from dispatchlab.instance import Instance
from dispatchlab.matrix import haversine_distances
from dispatchlab.models import Location
from dispatchlab.solvers import GreedyInsertion


def test_same_seed_same_problem() -> None:
    config = CityConfig(n_orders=30, n_drivers=5)
    assert generate_city(config, seed=7) == generate_city(config, seed=7)
    assert generate_city(config, seed=7) != generate_city(config, seed=8)


def test_sizes_and_names() -> None:
    problem = generate_city(CityConfig(n_orders=25, n_drivers=4), seed=1)
    assert len(problem.orders) == 25
    assert len(problem.drivers) == len(problem.vehicles) == 4
    assert problem.name == "city-25o-4d-s1"
    assert problem.orders[0].id == "o001"


def test_deliveries_stay_inside_the_city() -> None:
    config = CityConfig(n_orders=200, radius_km=5)
    problem = generate_city(config, seed=3)
    center = Location(lat=config.center_lat, lon=config.center_lon)
    points = [center, *(o.delivery for o in problem.orders if isinstance(o.delivery, Location))]
    assert len(points) == 201
    dist_km = haversine_distances(points)[0, 1:] / 1000
    assert dist_km.max() <= 5.05


def test_static_by_default_dynamic_on_request() -> None:
    static = generate_city(CityConfig(n_orders=50), seed=2)
    assert all(o.release_time == 0 for o in static.orders)
    dynamic = generate_city(CityConfig(n_orders=50, dynamic_share=1.0), seed=2)
    assert sum(o.release_time > 0 for o in dynamic.orders) > 25


def test_breaks_only_for_long_shifts() -> None:
    long = generate_city(CityConfig(shift_h=8), seed=1)
    short = generate_city(CityConfig(shift_h=5), seed=1)
    assert all(len(d.breaks) == 1 for d in long.drivers)
    assert all(not d.breaks for d in short.drivers)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"n_drivers": 0},
        {"shift_h": 12, "horizon_h": 10},
        {"dynamic_share": 1.5},
        {"radius_km": 0},
        {"fleet": ()},
        {"pickup_window_min": (90, 30)},
    ],
)
def test_rejects_bad_config(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):  # noqa: PT011
        CityConfig(**kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize("seed", range(3))
def test_generated_problems_are_mostly_solvable(seed: int) -> None:
    instance = Instance.build(generate_city(CityConfig(n_orders=40, n_drivers=8), seed=seed))
    solution = GreedyInsertion().solve(instance)
    assert check_solution(instance, solution).is_feasible
    assert len(solution.unassigned) <= 4
