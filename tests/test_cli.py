import json
import sys
from pathlib import Path

import pytest

from dispatchlab import __version__
from dispatchlab.cli import EXIT_INFEASIBLE, EXIT_OK, EXIT_USAGE, main
from dispatchlab.models import Problem, Solution
from dispatchlab.sim import Scenario
from tests.fake_osrm import FakeOsrm
from tests.test_planar import planar_problem


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])
    assert excinfo.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_no_arguments_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == EXIT_OK
    assert "usage: dispatchlab" in capsys.readouterr().out


def test_solve_then_check(
    tiny_problem_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "solution.json"
    assert main(["solve", str(tiny_problem_path), "-o", str(out)]) == EXIT_OK
    summary = capsys.readouterr().out
    assert "Assigned 3 of 3 orders" in summary
    assert "Feasible: yes" in summary
    assert json.loads(out.read_text())["unassigned"] == []

    assert main(["check", str(tiny_problem_path), str(out)]) == EXIT_OK
    assert "Feasible: yes" in capsys.readouterr().out


def test_solve_without_out_writes_json_to_stdout(
    tiny_problem_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["solve", str(tiny_problem_path)]) == EXIT_OK
    captured = capsys.readouterr()
    assert "routes" in json.loads(captured.out)
    assert "Feasible: yes" in captured.err


def test_check_reports_violations(
    tiny_problem_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text(
        json.dumps(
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
                "unassigned": ["o2"],
            }
        )
    )
    assert main(["check", str(tiny_problem_path), str(bad)]) == EXIT_INFEASIBLE
    out = capsys.readouterr().out
    assert "Feasible: no (2 violations)" in out
    assert "[precedence] d1: o1 is delivered (stop 1) before it is picked up (stop 2)" in out
    assert "[unaccounted_order] o3 is neither on a route nor listed as unassigned" in out


def test_matrix_cache_dir(tiny_problem_path: Path, tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    args = ["solve", str(tiny_problem_path), "-o", str(tmp_path / "s.json")]
    assert main([*args, "--cache-dir", str(cache)]) == EXIT_OK
    assert len(list(cache.glob("*.npz"))) == 1


def test_missing_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["solve", str(tmp_path / "nope.json")]) == EXIT_USAGE
    assert "dispatchlab: error:" in capsys.readouterr().err


def test_invalid_problem(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "bad.json"
    path.write_text('{"orders": [], "vehicles": [], "drivers": [], "colour": "red"}')
    assert main(["solve", str(path)]) == EXIT_USAGE
    assert "colour" in capsys.readouterr().err


def test_invalid_matrix_settings(
    tiny_problem_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["solve", str(tiny_problem_path), "--speed-kmh", "0"]) == EXIT_USAGE
    assert "speed_kmh must be positive" in capsys.readouterr().err


def test_unknown_solver_is_a_usage_error(tiny_problem_path: Path) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["solve", str(tiny_problem_path), "--solver", "magic"])
    assert excinfo.value.code == EXIT_USAGE


@pytest.mark.parametrize("solver", ["ls", "ls-best"])
def test_solve_with_local_search(
    solver: str, tiny_problem_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "solution.json"
    args = ["solve", str(tiny_problem_path), "--solver", solver, "--time-limit", "5"]
    assert main([*args, "-o", str(out)]) == EXIT_OK
    summary = capsys.readouterr().out
    assert f"Solver: {solver}" in summary
    assert "Feasible: yes" in summary


def test_simulate_writes_log_metrics_and_solution(
    tiny_problem_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    log, metrics, served = tmp_path / "log.jsonl", tmp_path / "m.json", tmp_path / "s.json"
    args = ["simulate", str(tiny_problem_path), "--policy", "periodic:30m,arrival"]
    args += ["--seed", "7", "--iterations", "20", "--spread", "0.2", "--incident-rate", "0.1"]
    args += ["--log", str(log), "--metrics", str(metrics), "--solution", str(served)]
    assert main(args) == EXIT_OK
    out = capsys.readouterr().out
    assert "policy periodic:30m,arrival, seed 7" in out
    assert "Delivered 3 of 3 orders (0 rejected, 0 missed)" in out
    assert "km" in out
    first = log.read_text()
    assert json.loads(first.splitlines()[0])["event"] == "release"
    assert json.loads(metrics.read_text())["delivered"] == 3
    assert Solution.model_validate_json(served.read_text()).unassigned == ()
    assert main(args) == EXIT_OK
    assert log.read_text() == first


def test_simulate_rejects_a_bad_policy(
    tiny_problem_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["simulate", str(tiny_problem_path), "--policy", "sometimes"]) == EXIT_USAGE
    assert "unknown policy" in capsys.readouterr().err


def test_serve_runs_the_app(monkeypatch: pytest.MonkeyPatch) -> None:
    uvicorn = pytest.importorskip("uvicorn")
    pytest.importorskip("fastapi")
    calls: list[tuple[object, str, int]] = []
    monkeypatch.setattr(uvicorn, "run", lambda app, host, port: calls.append((app, host, port)))
    monkeypatch.setenv("DISPATCHLAB_MAX_ORDERS", "7")

    assert main(["serve", "--host", "0.0.0.0", "--port", "9000"]) == EXIT_OK
    ((app, host, port),) = calls
    assert (host, port) == ("0.0.0.0", 9000)
    assert app.state.settings.max_orders == 7  # type: ignore[attr-defined]


def test_serve_without_the_api_extra(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setitem(sys.modules, "uvicorn", None)
    assert main(["serve"]) == EXIT_USAGE
    assert "pip install 'dispatchlab[api]'" in capsys.readouterr().err


def test_serve_reports_bad_settings(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pytest.importorskip("uvicorn")
    pytest.importorskip("fastapi")
    monkeypatch.setenv("DISPATCHLAB_MAX_ORDERS", "lots")
    assert main(["serve"]) == EXIT_USAGE
    assert "DISPATCHLAB_MAX_ORDERS" in capsys.readouterr().err


def test_map_writes_html(tiny_problem_path: Path, tmp_path: Path) -> None:
    pytest.importorskip("folium")
    solution = tmp_path / "s.json"
    assert main(["solve", str(tiny_problem_path), "-o", str(solution)]) == EXIT_OK
    out = tmp_path / "routes.html"
    assert main(["map", str(tiny_problem_path), str(solution), "-o", str(out)]) == EXIT_OK
    html = out.read_text()
    assert "o1 pickup" in html
    assert "leaflet" in html.lower()


def test_map_replays_a_simulated_day(
    tiny_problem_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pytest.importorskip("folium")
    log, served = tmp_path / "day.jsonl", tmp_path / "served.json"
    args = ["simulate", str(tiny_problem_path), "--log", str(log), "--solution", str(served)]
    assert main(args) == EXIT_OK
    out = tmp_path / "replay.html"
    assert main(["map", "--log", str(log), str(tiny_problem_path), "-o", str(out)]) == EXIT_OK
    assert f"Replay written to {out}" in capsys.readouterr().out
    html = out.read_text()
    assert "dispatchlabReplay(map_" in html
    assert "o1 pickup" in html
    # The stops served draw as a static map, from a scenario file too.
    scenario = tmp_path / "scenario.json"
    Scenario.from_json_file(tiny_problem_path).to_json_file(scenario)
    assert main(["map", str(scenario), str(served), "-o", str(out)]) == EXIT_OK


@pytest.mark.parametrize("extra", [[], ["s.json", "--log", "day.jsonl"]])
def test_map_needs_a_solution_or_a_log(
    extra: list[str], tiny_problem_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pytest.importorskip("folium")
    assert main(["map", str(tiny_problem_path), *extra, "-o", "x.html"]) == EXIT_USAGE
    assert "either a solution file or --log" in capsys.readouterr().err


def test_map_reports_osrm_failures(
    tiny_problem_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pytest.importorskip("folium")
    solution = tmp_path / "s.json"
    assert main(["solve", str(tiny_problem_path), "-o", str(solution)]) == EXIT_OK
    out = tmp_path / "routes.html"
    args = ["map", str(tiny_problem_path), str(solution), "-o", str(out)]
    assert main([*args, "--osrm-url", "http://127.0.0.1:9"]) == EXIT_OK
    assert "OSRM could not route 1 route(s)" in capsys.readouterr().err
    assert out.exists()


def test_map_without_the_viz_extra(
    tiny_problem_path: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setitem(sys.modules, "folium", None)
    for name in (
        "dispatchlab.viz",
        "dispatchlab.viz.maps",
        "dispatchlab.viz.osrm",
        "dispatchlab.viz.replay",
    ):
        monkeypatch.delitem(sys.modules, name, raising=False)
    args = ["map", str(tiny_problem_path), str(tmp_path / "s.json"), "-o", "x.html"]
    assert main(args) == EXIT_USAGE
    assert "pip install 'dispatchlab[viz]'" in capsys.readouterr().err


def test_solve_with_road_matrix_from_osrm(
    tiny_problem_path: Path,
    tmp_path: Path,
    osrm: tuple[str, type[FakeOsrm]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    url, handler = osrm
    args = ["solve", str(tiny_problem_path), "--matrix", "osrm", "--osrm-url", url]
    cache = ["--cache-dir", str(tmp_path)]
    assert main([*args, *cache, "-o", str(tmp_path / "s.json")]) == EXIT_OK
    assert "Feasible: yes" in capsys.readouterr().out
    assert len(handler.requests) == 1
    assert handler.requests[0].startswith("/table/v1/driving/")
    assert main([*args, *cache, "--osrm-profile", "car"]) == EXIT_OK
    assert handler.requests[1].startswith("/table/v1/car/")
    check = ["check", str(tiny_problem_path), str(tmp_path / "s.json"), *args[2:], *cache]
    assert main(check) == EXIT_OK
    assert len(handler.requests) == 2  # check found the first matrix in the cache


def test_osrm_url_from_the_environment(
    tiny_problem_path: Path, osrm: tuple[str, type[FakeOsrm]], monkeypatch: pytest.MonkeyPatch
) -> None:
    url, handler = osrm
    monkeypatch.setenv("DISPATCHLAB_OSRM_URL", url)
    assert main(["solve", str(tiny_problem_path), "--matrix", "osrm"]) == EXIT_OK
    assert len(handler.requests) == 1


def test_osrm_matrix_needs_a_url(
    tiny_problem_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("DISPATCHLAB_OSRM_URL", raising=False)
    assert main(["solve", str(tiny_problem_path), "--matrix", "osrm"]) == EXIT_USAGE
    assert "--matrix osrm needs --osrm-url" in capsys.readouterr().err


def test_osrm_matrix_needs_lat_lon(
    tmp_path: Path, osrm: tuple[str, type[FakeOsrm]], capsys: pytest.CaptureFixture[str]
) -> None:
    problem = tmp_path / "planar.json"
    problem.write_text(json.dumps(planar_problem()))
    args = ["solve", str(problem), "--matrix", "osrm", "--osrm-url", osrm[0]]
    assert main(args) == EXIT_USAGE
    assert "needs lat/lon locations" in capsys.readouterr().err


def test_osrm_failure_is_reported(
    tiny_problem_path: Path, osrm: tuple[str, type[FakeOsrm]], capsys: pytest.CaptureFixture[str]
) -> None:
    url, handler = osrm
    handler.cut_off = {Problem.from_json_file(tiny_problem_path).orders[0].pickup.coords()[1]}
    args = ["solve", str(tiny_problem_path), "--matrix", "osrm", "--osrm-url", url]
    assert main(args) == EXIT_USAGE
    assert "OSRM found no route" in capsys.readouterr().err
