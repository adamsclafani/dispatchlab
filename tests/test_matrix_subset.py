import numpy as np
import pytest

from dispatchlab.instance import Instance
from dispatchlab.matrix import HaversineProvider, SubsetProvider
from dispatchlab.models import Location


def test_subset_matches_the_original_numbers(tiny_problem_instance: Instance) -> None:
    inst = tiny_problem_instance
    locations = inst.nodes.locations
    provider = SubsetProvider(locations, inst.matrix)
    picked = [locations[3], locations[0], locations[3]]
    matrix = provider.build(picked)
    expected = HaversineProvider().build(picked)
    np.testing.assert_array_equal(matrix.distance, expected.distance)
    np.testing.assert_array_equal(matrix.duration, expected.duration)
    assert provider.build([]).size == 0


def test_rebuilding_a_problem_gives_the_same_instance(tiny_problem_instance: Instance) -> None:
    inst = tiny_problem_instance
    again = Instance.build(inst.problem, SubsetProvider(inst.nodes.locations, inst.matrix))
    np.testing.assert_array_equal(again.matrix.distance, inst.matrix.distance)
    np.testing.assert_array_equal(again.matrix.duration, inst.matrix.duration)


def test_unknown_location_is_an_error(tiny_problem_instance: Instance) -> None:
    inst = tiny_problem_instance
    provider = SubsetProvider(inst.nodes.locations, inst.matrix)
    with pytest.raises(ValueError, match="not in the original matrix"):
        provider.build([Location(lat=1, lon=1)])
    with pytest.raises(ValueError, match="locations for a matrix"):
        SubsetProvider(inst.nodes.locations[:-1], inst.matrix)
    assert provider.cache_key().startswith("subset-")
