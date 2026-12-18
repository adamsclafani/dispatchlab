from pathlib import Path

import pytest

from dispatchlab.models import Problem

DATA_DIR = Path(__file__).parent / "data"


@pytest.fixture
def tiny_problem_path() -> Path:
    return DATA_DIR / "tiny_problem.json"


@pytest.fixture
def tiny_problem(tiny_problem_path: Path) -> Problem:
    return Problem.from_json_file(tiny_problem_path)
