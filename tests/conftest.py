from pathlib import Path

import pytest

from dispatchlab.instance import Instance
from dispatchlab.models import Problem

EXAMPLES_DIR = Path(__file__).parent.parent / "examples"


@pytest.fixture
def tiny_problem_path() -> Path:
    return EXAMPLES_DIR / "tiny_problem.json"


@pytest.fixture
def tiny_problem(tiny_problem_path: Path) -> Problem:
    return Problem.from_json_file(tiny_problem_path)


@pytest.fixture
def tiny_problem_instance(tiny_problem: Problem) -> Instance:
    return Instance.build(tiny_problem)
