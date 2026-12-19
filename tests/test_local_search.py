import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from dispatchlab.feasibility import check_solution
from dispatchlab.instance import Instance
from dispatchlab.solvers import GreedyInsertion, LocalSearch, get_solver
from dispatchlab.solvers.localsearch import OPERATORS, Bound, Mode, SearchState
from tests.helpers import line_instance, order
from tests.strategies import random_instances

PROPERTY = settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])


def crossing_instance() -> Instance:
    """Greedy inserts o3 first (its pickup opens earliest) and then has to fit o2's tight
    pickup window around it: 3000 m, where serving o3 around the others takes 2600 m."""
    return line_instance(
        [
            order("o1", 0.0, 0.4, pw=(2000, 12_000)),
            order("o2", 0.6, 0.4, pw=(2000, 2500)),
            order("o3", 0.9, 0.3, pw=(1000, 11_000)),
        ]
    )


@pytest.mark.parametrize("mode", list(Mode))
@PROPERTY
@given(
    instance=random_instances(max_orders=8, max_drivers=3, loose=True, pinned=True)
    | random_instances()
)
def test_never_worse_than_greedy_and_always_feasible(mode: Mode, instance: Instance) -> None:
    greedy = GreedyInsertion().solve(instance)
    improved = LocalSearch(mode=mode).solve(instance)
    report = check_solution(instance, improved)
    assert report.is_feasible, [v.message for v in report.violations]
    assert improved.unassigned == greedy.unassigned
    assert improved.assigned_order_ids() == greedy.assigned_order_ids()
    assert report.cost.distance <= check_solution(instance, greedy).cost.distance + 1e-6


@PROPERTY
@given(instance=random_instances(max_orders=8, max_drivers=3, loose=True))
def test_result_is_a_local_optimum_for_every_operator(instance: Instance) -> None:
    state = SearchState.from_solution(instance, LocalSearch().solve(instance))
    for name, make in OPERATORS.items():
        assert next(make().moves(state, Bound(-1e-6)), None) is None, name


@PROPERTY
@given(instance=random_instances(max_orders=8, max_drivers=3, loose=True), limit=st.integers(0, 3))
def test_iteration_limit(instance: Instance, limit: int) -> None:
    state = SearchState.from_solution(instance, GreedyInsertion().solve(instance))
    unlimited = LocalSearch().improve(
        SearchState.from_solution(instance, GreedyInsertion().solve(instance))
    )
    stats = LocalSearch(max_iterations=limit).improve(state)
    assert stats.iterations == min(limit, unlimited.iterations)
    assert sum(stats.moves.values()) == stats.iterations
    if unlimited.iterations > limit:
        assert stats.stopped_by == "iteration limit"


def test_improves_a_greedy_solution() -> None:
    inst = crossing_instance()
    greedy = check_solution(inst, GreedyInsertion().solve(inst)).cost.distance
    for mode in Mode:
        state = SearchState.from_solution(inst, GreedyInsertion().solve(inst))
        stats = LocalSearch(mode=mode).improve(state)
        assert stats.initial_distance == pytest.approx(greedy)
        assert greedy == pytest.approx(3000)
        assert stats.final_distance == pytest.approx(2600)
        assert stats.final_distance == pytest.approx(state.distance)
        assert stats.stopped_by == "local optimum"
        assert stats.iterations >= 1


def test_operator_order_and_subset_are_configurable() -> None:
    inst = crossing_instance()
    state = SearchState.from_solution(inst, GreedyInsertion().solve(inst))
    stats = LocalSearch(["2opt"]).improve(state)
    assert set(stats.moves) <= {"2opt"}
    search = LocalSearch(["swap", "relocate"])
    assert [op.name for op in search.operators] == ["swap", "relocate"]


def test_rejects_unknown_and_missing_operators() -> None:
    with pytest.raises(ValueError, match="unknown operator 'oropt'"):
        LocalSearch(["oropt"])
    with pytest.raises(ValueError, match="at least one operator"):
        LocalSearch([])


def test_zero_time_limit_returns_the_construction() -> None:
    inst = crossing_instance()
    greedy = GreedyInsertion().solve(inst)
    assert LocalSearch().solve(inst, time_limit=0) == greedy
    assert LocalSearch(time_limit=0).solve(inst, time_limit=60) == greedy
    state = SearchState.from_solution(inst, greedy)
    assert LocalSearch().improve(state, deadline=0).stopped_by == "time limit"


def test_registry_and_names() -> None:
    ls = get_solver("ls")
    assert isinstance(ls, LocalSearch)
    assert ls.name == "ls"
    assert ls.mode is Mode.FIRST
    best = get_solver("ls-best")
    assert isinstance(best, LocalSearch)
    assert (best.name, best.mode) == ("ls-best", Mode.BEST)


def test_is_deterministic() -> None:
    inst = crossing_instance()
    assert LocalSearch().solve(inst, seed=1) == LocalSearch().solve(inst, seed=2)
