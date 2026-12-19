from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from dispatchlab.bench.lilim import load_instance
from dispatchlab.feasibility import check_solution
from dispatchlab.instance import Instance
from dispatchlab.solvers import ALNS, GreedyInsertion, LocalSearch, get_solver
from dispatchlab.solvers.alns import Objective
from dispatchlab.solvers.alns.destroy import RandomRemoval
from dispatchlab.solvers.alns.repair import RegretInsertion
from tests.helpers import line_instance, order
from tests.strategies import random_instances

LILIM = Path(__file__).parent / "data" / "lilim"

PROPERTY = settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])

instances = st.one_of(
    random_instances(max_orders=8, max_drivers=3),
    random_instances(max_orders=8, min_drivers=2, max_drivers=3, loose=True, pinned=True),
)


def tangled() -> Instance:
    """Greedy's insertion order costs 3000 m here; 2600 m is possible (see M3 tests)."""
    return line_instance(
        [
            order("o1", 0.0, 0.4, pw=(2000, 12_000)),
            order("o2", 0.6, 0.4, pw=(2000, 2500)),
            order("o3", 0.9, 0.3, pw=(1000, 11_000)),
        ]
    )


@pytest.mark.parametrize("hierarchical", [False, True])
@PROPERTY
@given(instance=instances, seed=st.integers(0, 1000), local_search=st.booleans())
def test_solutions_pass_the_checker_and_never_lose_to_the_start(
    hierarchical: bool, instance: Instance, seed: int, local_search: bool
) -> None:
    alns = ALNS(hierarchical=hierarchical, max_iterations=40, local_search=local_search)
    solution = alns.solve(instance, seed=seed)
    report = check_solution(instance, solution)
    assert report.is_feasible, [v.message for v in report.violations]
    every = {o.id for o in instance.problem.orders}
    assert solution.assigned_order_ids() | set(solution.unassigned) == every

    greedy = check_solution(instance, GreedyInsertion().solve(instance)).cost
    objective = Objective.for_instance(instance, hierarchical=hierarchical)
    cost = report.cost
    assert (
        objective(cost.distance, cost.vehicles_used, cost.unassigned)
        <= objective(greedy.distance, greedy.vehicles_used, greedy.unassigned) + 1e-6
    )
    assert cost.unassigned <= greedy.unassigned
    if hierarchical and cost.unassigned == greedy.unassigned:
        # Serving one more order may take a vehicle more; otherwise vehicles never grow.
        assert cost.vehicles_used <= greedy.vehicles_used

    stats = alns.last_stats
    assert stats is not None
    assert stats.iterations <= 40
    assert sum(op.uses for op in stats.destroy.values()) == stats.iterations
    assert sum(op.uses for op in stats.repair.values()) == stats.iterations
    costs = [s.cost for s in stats.best_history]
    assert costs == sorted(costs, reverse=True)
    assert stats.best is not None
    assert stats.best.distance == pytest.approx(cost.distance)


def test_same_seed_same_run() -> None:
    inst = Instance.build(load_instance(LILIM / "lr101.txt").problem)
    runs = []
    for _ in range(2):
        alns = ALNS(max_iterations=40, segment=10)
        solution = alns.solve(inst, seed=7)
        assert alns.last_stats is not None
        # Everything but wall-clock times.
        trace = [(t[0], t[2], t[3], t[4]) for t in alns.last_stats.trace]
        runs.append((solution, trace))
    assert runs[0] == runs[1]


def test_beats_local_search_on_a_li_lim_instance() -> None:
    inst = Instance.build(load_instance(LILIM / "lr101.txt").problem)
    ls = check_solution(inst, LocalSearch().solve(inst)).cost
    alns = check_solution(inst, ALNS(max_iterations=150).solve(inst, seed=1)).cost
    assert (alns.vehicles_used, alns.distance) < (ls.vehicles_used, ls.distance)


def test_stop_rules() -> None:
    inst = tangled()
    alns = ALNS(max_iterations=5)
    alns.solve(inst)
    assert alns.last_stats is not None
    assert (alns.last_stats.iterations, alns.last_stats.stopped_by) == (5, "iteration limit")

    alns = ALNS(max_no_improvement=10)
    alns.solve(inst)
    assert alns.last_stats is not None
    assert alns.last_stats.stopped_by == "no improvement"
    assert alns.last_stats.iterations >= 10

    alns = ALNS()
    alns.solve(inst, time_limit=0.0)
    assert alns.last_stats is not None
    assert (alns.last_stats.iterations, alns.last_stats.stopped_by) == (0, "time limit")

    alns = ALNS()  # no limit at all: stops after 1000 iterations without improvement
    alns.solve(inst)
    assert alns.last_stats is not None
    assert alns.last_stats.stopped_by == "no improvement"


def test_segments_adapt_weights_and_record_a_trace() -> None:
    inst = line_instance([order(f"o{k}", k / 10, k / 10 + 0.05) for k in range(6)])
    alns = ALNS(max_iterations=60, segment=20)
    alns.solve(inst)
    stats = alns.last_stats
    assert stats is not None
    assert [t[0] for t in stats.trace] == [20, 40, 60]
    assert all(t[4] > 0 for t in stats.trace)  # temperature
    temperatures = [t[4] for t in stats.trace]
    assert temperatures == sorted(temperatures, reverse=True)
    weights = [op.weight for op in stats.destroy.values()]
    assert weights != [1.0] * len(weights)


def test_custom_operators_and_validation() -> None:
    alns = ALNS(destroy=[RandomRemoval()], repair=[RegretInsertion(2)], max_iterations=10)
    alns.solve(tangled())
    assert alns.last_stats is not None
    assert list(alns.last_stats.destroy) == ["random"]
    assert list(alns.last_stats.repair) == ["regret2"]
    with pytest.raises(ValueError, match="at least one destroy"):
        ALNS(destroy=[])


def test_empty_problem() -> None:
    inst = line_instance([])
    solution = ALNS(max_iterations=10).solve(inst)
    assert solution.routes == ()


def test_registry() -> None:
    alns = get_solver("alns")
    assert isinstance(alns, ALNS)
    assert (alns.name, alns.hierarchical) == ("alns", False)
    vehicles = get_solver("alns-vehicles")
    assert isinstance(vehicles, ALNS)
    assert (vehicles.name, vehicles.hierarchical) == ("alns-vehicles", True)
