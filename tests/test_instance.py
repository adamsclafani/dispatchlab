import numpy as np
import pytest

from dispatchlab.instance import Instance, NodeIndex, NodeKind
from dispatchlab.matrix import TravelMatrix
from dispatchlab.models import Problem, Stop, StopKind


@pytest.fixture
def index(tiny_problem: Problem) -> NodeIndex:
    return NodeIndex.from_problem(tiny_problem)


def test_layout(index: NodeIndex) -> None:
    # 2 drivers, 3 orders: 2 start depots, 2 end depots, 6 order nodes.
    assert index.size == 10
    assert [index.kind[n] for n in range(4)] == [
        NodeKind.START,
        NodeKind.START,
        NodeKind.END,
        NodeKind.END,
    ]
    assert index.pickup(0) == 4
    assert index.delivery(2) == 9
    for k in range(index.n_orders):
        assert index.pickup(k) % 2 == 0
        assert index.pickup(k) ^ 1 == index.delivery(k)


def test_end_depot_defaults_to_start_location(index: NodeIndex, tiny_problem: Problem) -> None:
    d1, d2 = tiny_problem.drivers
    assert index.locations[index.end(0)] == d1.start_location
    assert index.locations[index.end(1)] == d2.end_location


def test_pickup_ready_includes_release_time(index: NodeIndex) -> None:
    o3 = index.order_pos["o3"]
    # o3's pickup window opens at 7200, it is released at 5400: window start wins.
    assert index.ready[index.pickup(o3)] == 7200
    assert index.weight[index.pickup(o3)] == 25.0
    assert index.weight[index.delivery(o3)] == -25.0


def test_release_time_later_than_window_start(tiny_problem: Problem) -> None:
    raw = tiny_problem.model_dump()
    raw["orders"][0]["release_time"] = 1000
    index = NodeIndex.from_problem(Problem.model_validate(raw))
    assert index.ready[index.pickup(0)] == 1000


def test_stop_round_trip(index: NodeIndex) -> None:
    for node in range(4, index.size):
        assert index.node_for(index.stop_for(node)) == node
    assert index.node_for(Stop(order_id="o2", kind=StopKind.DELIVERY)) == 7


def test_depots_are_not_stops(index: NodeIndex) -> None:
    with pytest.raises(ValueError, match="depot"):
        index.stop_for(0)


def test_describe(index: NodeIndex) -> None:
    assert index.describe(0) == "d1 start depot"
    assert index.describe(3) == "d2 end depot"
    assert index.describe(5) == "o1 delivery"


def test_instance_build(tiny_problem: Problem) -> None:
    instance = Instance.build(tiny_problem)
    assert instance.matrix.size == instance.nodes.size == 10


def test_instance_rejects_mismatched_matrix(tiny_problem: Problem) -> None:
    matrix = TravelMatrix(distance=np.zeros((3, 3)), duration=np.zeros((3, 3)))
    with pytest.raises(ValueError, match="matrix has 3 nodes"):
        Instance(tiny_problem, NodeIndex.from_problem(tiny_problem), matrix)
