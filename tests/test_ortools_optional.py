"""The OR-Tools adapter without the ``ortools`` extra: a clear error, not a crash."""

from pathlib import Path

import pytest

from dispatchlab.cli import EXIT_USAGE, main
from dispatchlab.solvers import OrTools, ortools
from dispatchlab.solvers.ortools import MissingDependencyError, _down, _up
from tests.helpers import line_instance, order


def test_missing_extra_is_explained(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ortools, "available", lambda: False)
    with pytest.raises(MissingDependencyError, match=r"dispatchlab\[ortools\]"):
        OrTools().solve(line_instance([order("o1", 0.1, 0.2)]))


def test_cli_reports_the_missing_extra(
    monkeypatch: pytest.MonkeyPatch, tiny_problem_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(ortools, "available", lambda: False)
    assert main(["solve", str(tiny_problem_path), "--solver", "ortools"]) == EXIT_USAGE
    assert "dispatchlab[ortools]" in capsys.readouterr().err


def test_rounding_is_conservative() -> None:
    assert _up(1.0001, 1000) == 1001
    assert _up(2.0, 1000) == 2000  # exact values stay exact
    assert _down(1.9999, 1000) == 1999
    assert _down(0.3, 1000) == 300  # 0.3 * 1000 is 299.99999999999994 in floating point
