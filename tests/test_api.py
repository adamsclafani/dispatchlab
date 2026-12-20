"""The REST API, through FastAPI's test client. Skipped without the ``api`` extra."""

import importlib.util
import json
import threading
import time
import typing
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx2")

from fastapi.testclient import TestClient

from dispatchlab import __version__
from dispatchlab.api import Settings, create_app
from dispatchlab.api.schemas import SolverName
from dispatchlab.instance import Instance
from dispatchlab.models import Solution
from dispatchlab.solvers import SOLVERS
from tests.fake_osrm import CLOSED_PORT_URL, FakeOsrm
from tests.test_planar import planar_problem

Json = dict[str, Any]


@pytest.fixture
def tiny(tiny_problem_path: Path) -> Json:
    data: Json = json.loads(tiny_problem_path.read_text())
    return data


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app(Settings())) as c:
        yield c


def make_client(**settings: Any) -> TestClient:
    return TestClient(create_app(Settings(**settings)))


def hand_solution(tiny: Json) -> Json:
    """Every order on the first driver, in order."""
    stops = [
        {"order_id": o["id"], "kind": kind}
        for o in tiny["orders"]
        for kind in ("pickup", "delivery")
    ]
    return {"routes": [{"driver_id": tiny["drivers"][0]["id"], "stops": stops}]}


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_version_lists_every_solver_and_the_limits(client: TestClient) -> None:
    body = client.get("/version").json()
    assert body["version"] == __version__
    assert {s["name"] for s in body["solvers"]} == set(SOLVERS)
    assert body["limits"]["max_orders"] == Settings().max_orders


def test_check_reports_a_feasible_solution(client: TestClient, tiny: Json) -> None:
    response = client.post("/check", json={"problem": tiny, "solution": hand_solution(tiny)})
    assert response.status_code == 200
    report = response.json()
    assert report["feasible"] is True
    assert report["cost"]["vehicles_used"] == 1
    (schedule,) = report["schedules"]
    assert len(schedule["visits"]) == 2 * len(tiny["orders"])


def test_check_reports_violations_with_200(client: TestClient, tiny: Json) -> None:
    solution = hand_solution(tiny)
    solution["routes"][0]["stops"].pop()  # the last delivery is missing
    report = client.post("/check", json={"problem": tiny, "solution": solution}).json()
    assert report["feasible"] is False
    assert [v["kind"] for v in report["violations"]] == ["incomplete_order"]


def test_invalid_problem_gets_the_model_message(client: TestClient, tiny: Json) -> None:
    tiny["orders"][0]["pickup_window"] = {"start": 100, "end": 50}
    response = client.post("/check", json={"problem": tiny, "solution": {}})
    assert response.status_code == 422
    (error,) = response.json()["detail"]
    assert error["loc"][:5] == ["body", "problem", "orders", 0, "pickup_window"]
    assert "end" in error["msg"]
    assert "input" not in error


def test_unknown_fields_are_refused(client: TestClient, tiny: Json) -> None:
    response = client.post("/check", json={"problem": tiny, "solution": {}, "extra": 1})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "extra"]


def test_malformed_json_is_a_validation_error(client: TestClient) -> None:
    response = client.post(
        "/check", content=b"{not json", headers={"content-type": "application/json"}
    )
    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == "json_invalid"


def test_too_many_orders(tiny: Json) -> None:
    with make_client(max_orders=2) as client:
        response = client.post("/check", json={"problem": tiny, "solution": {}})
    assert response.status_code == 422
    (error,) = response.json()["detail"]
    assert error["loc"] == ["body", "problem", "orders"]
    assert error["msg"] == "3 orders; this server accepts at most 2"


def test_body_size_limit(tiny: Json) -> None:
    with make_client(max_body_bytes=1000) as client:
        response = client.post("/check", json={"problem": tiny, "solution": {}})
        assert response.status_code == 413

        def chunks() -> Iterator[bytes]:
            yield json.dumps({"problem": tiny}).encode()

        # Without a Content-Length header the limit applies while the body streams in.
        response = client.post(
            "/check", content=chunks(), headers={"content-type": "application/json"}
        )
        assert response.status_code == 413


def test_openapi_schema_comes_from_the_models(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    assert {"/health", "/version", "/check", "/solve", "/jobs", "/jobs/{job_id}", "/map"} <= set(
        schema["paths"]
    )
    models = schema["components"]["schemas"]
    assert {"Problem", "Solution", "ReportSummary", "ValidationErrorResponse"} <= set(models)
    responses = schema["paths"]["/check"]["post"]["responses"]
    assert responses["422"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/ValidationErrorResponse"
    )


def test_settings_from_environment() -> None:
    settings = Settings.from_env(
        {"DISPATCHLAB_MAX_ORDERS": "50", "DISPATCHLAB_MAX_TIME_LIMIT": "12.5"}
    )
    assert (settings.max_orders, settings.max_time_limit) == (50, 12.5)
    assert Settings.from_env({"DISPATCHLAB_OSRM_URL": "http://osrm:5000"}).osrm_url
    with pytest.raises(ValueError, match="DISPATCHLAB_MAX_ORDERS"):
        Settings.from_env({"DISPATCHLAB_MAX_ORDERS": "many"})
    with pytest.raises(ValueError, match="positive"):
        Settings(job_workers=0)


def test_solver_names_match_the_registry() -> None:
    assert set(typing.get_args(SolverName)) == set(SOLVERS)


@pytest.mark.parametrize("solver", ["greedy", "ls", "alns"])
def test_solve_returns_a_feasible_checked_solution(
    client: TestClient, tiny: Json, solver: str
) -> None:
    response = client.post("/solve", json={"problem": tiny, "solver": solver, "time_limit": 1})
    assert response.status_code == 200
    body = response.json()
    assert (body["solver"], body["time_limit"]) == (solver, 1)
    assert body["solution"]["unassigned"] == []
    assert body["report"]["feasible"] is True
    # The report describes the returned solution.
    check = client.post("/check", json={"problem": tiny, "solution": body["solution"]})
    assert check.json() == body["report"]


def test_solve_uses_the_default_time_limit(tiny: Json) -> None:
    with make_client(default_time_limit=0.5) as client:
        body = client.post("/solve", json={"problem": tiny, "solver": "greedy"}).json()
    assert body["time_limit"] == 0.5


def test_solve_planar_problem(client: TestClient) -> None:
    body = client.post("/solve", json={"problem": planar_problem(), "solver": "greedy"}).json()
    assert body["report"]["feasible"] is True
    assert body["report"]["cost"]["distance"] == pytest.approx(5 + 5 + 10)


def test_unknown_solver(client: TestClient, tiny: Json) -> None:
    response = client.post("/solve", json={"problem": tiny, "solver": "magic"})
    assert response.status_code == 422
    (error,) = response.json()["detail"]
    assert error["loc"] == ["body", "solver"]
    assert "'greedy'" in error["msg"]


def test_time_limit_above_the_maximum(tiny: Json) -> None:
    with make_client(max_time_limit=10) as client:
        response = client.post("/solve", json={"problem": tiny, "time_limit": 11})
    assert response.status_code == 422
    (error,) = response.json()["detail"]
    assert error["loc"] == ["body", "time_limit"]
    assert error["msg"] == (
        "11 s is above this server's maximum of 10 s; submit longer solves to POST /jobs"
    )


@pytest.mark.parametrize("value", [0, -1])
def test_time_limit_must_be_positive(client: TestClient, tiny: Json, value: float) -> None:
    response = client.post("/solve", json={"problem": tiny, "time_limit": value})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "time_limit"]


def test_missing_ortools_is_explained(
    client: TestClient, tiny: Json, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("dispatchlab.solvers.ortools.available", lambda: False)
    response = client.post("/solve", json={"problem": tiny, "solver": "ortools"})
    assert response.status_code == 422
    assert "ortools extra" in response.json()["detail"][0]["msg"]
    solvers = {s["name"]: s["available"] for s in client.get("/version").json()["solvers"]}
    assert solvers["ortools"] is False
    assert solvers["greedy"] is True


class BlockingSolver:
    """Waits until released, standing in for a solve that takes too long."""

    name = "blocking"
    release = threading.Event()

    def solve(
        self, instance: Instance, *, seed: int = 0, time_limit: float | None = None
    ) -> Solution:
        self.release.wait(timeout=10)
        return Solution(unassigned=tuple(o.id for o in instance.problem.orders))


@pytest.fixture
def blocking(monkeypatch: pytest.MonkeyPatch) -> Iterator[threading.Event]:
    release = threading.Event()
    monkeypatch.setattr(BlockingSolver, "release", release)
    monkeypatch.setitem(SOLVERS, "greedy", BlockingSolver)
    yield release
    release.set()


def test_slow_solve_times_out(tiny: Json, blocking: threading.Event) -> None:
    with make_client(solve_timeout=0.1) as client:
        response = client.post("/solve", json={"problem": tiny, "solver": "greedy"})
        assert response.status_code == 504
        assert "POST /jobs" in response.json()["detail"]
        # The server keeps answering while the abandoned solve runs.
        assert client.get("/health").status_code == 200


def wait_for_job(client: TestClient, job_id: str) -> Json:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        job: Json = client.get(f"/jobs/{job_id}").json()
        if job["status"] in ("done", "failed"):
            return job
        time.sleep(0.01)
    raise AssertionError(f"job {job_id} did not finish")


def test_job_runs_in_the_background(tiny: Json) -> None:
    # Jobs accept time limits that POST /solve refuses.
    request = {"problem": tiny, "solver": "greedy", "time_limit": 20}
    with make_client(max_time_limit=10) as client:
        response = client.post("/jobs", json=request)
        assert response.status_code == 202
        job = response.json()
        assert job["status"] in ("queued", "running", "done")
        assert response.headers["location"] == f"/jobs/{job['id']}"

        done = wait_for_job(client, job["id"])
    assert done["status"] == "done"
    assert done["error"] is None
    assert done["result"]["report"]["feasible"] is True
    assert done["result"]["time_limit"] == 20
    assert done["submitted_at"] <= done["started_at"] <= done["finished_at"]


def test_job_time_limit_has_its_own_maximum(tiny: Json) -> None:
    with make_client(max_job_time_limit=60) as client:
        response = client.post("/jobs", json={"problem": tiny, "time_limit": 61})
    assert response.status_code == 422
    assert response.json()["detail"][0]["msg"] == "61 s is above this server's maximum of 60 s"


def test_unknown_job(client: TestClient) -> None:
    response = client.get("/jobs/nope")
    assert response.status_code == 404


def test_too_many_active_jobs(tiny: Json, blocking: threading.Event) -> None:
    request = {"problem": tiny, "solver": "greedy"}
    with make_client(max_active_jobs=1) as client:
        first = client.post("/jobs", json=request).json()
        response = client.post("/jobs", json=request)
        assert response.status_code == 429
        assert "1 jobs are already queued or running" in response.json()["detail"]

        blocking.set()
        assert wait_for_job(client, first["id"])["status"] == "done"
        assert client.post("/jobs", json=request).status_code == 202


class FailingSolver:
    name = "failing"

    def solve(
        self, instance: Instance, *, seed: int = 0, time_limit: float | None = None
    ) -> Solution:
        raise RuntimeError("out of ideas")


def test_failed_job_reports_the_error(tiny: Json, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(SOLVERS, "greedy", FailingSolver)
    with make_client() as client:
        job = client.post("/jobs", json={"problem": tiny, "solver": "greedy"}).json()
        done = wait_for_job(client, job["id"])
    assert done["status"] == "failed"
    assert done["error"] == "out of ideas"
    assert done["result"] is None


def test_old_finished_jobs_are_dropped(tiny: Json) -> None:
    request = {"problem": tiny, "solver": "greedy"}
    with make_client(keep_finished_jobs=1) as client:
        first = client.post("/jobs", json=request).json()["id"]
        wait_for_job(client, first)
        second = client.post("/jobs", json=request).json()["id"]
        wait_for_job(client, second)
        assert client.get(f"/jobs/{first}").status_code == 404
        assert client.get(f"/jobs/{second}").status_code == 200


def test_map_returns_html(client: TestClient, tiny: Json) -> None:
    pytest.importorskip("folium")
    response = client.post("/map", json={"problem": tiny, "solution": hand_solution(tiny)})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "o3 delivery" in response.text
    assert client.get("/version").json()["maps"] is True


def test_map_with_unreachable_osrm_draws_straight_lines(tiny: Json) -> None:
    pytest.importorskip("folium")
    with make_client(osrm_url="http://127.0.0.1:9") as client:
        assert client.get("/version").json()["osrm"] is True
        response = client.post("/map", json={"problem": tiny, "solution": hand_solution(tiny)})
    assert response.status_code == 200
    assert "o1 pickup" in response.text


def test_map_without_the_viz_extra(
    client: TestClient, tiny: Json, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("dispatchlab.api.service.maps_available", lambda: False)
    response = client.post("/map", json={"problem": tiny, "solution": {}})
    assert response.status_code == 501
    assert "viz extra" in response.json()["detail"]
    assert client.get("/version").json()["maps"] is False


def osrm_travel(tiny: Json, **extra: Any) -> Json:
    """A solve request, or with ``solution=`` a check or map request, on road times."""
    body = {"problem": tiny, "travel": {"matrix": "osrm"}, **extra}
    return body if "solution" in extra else {"solver": "greedy", **body}


def test_solve_check_and_map_with_road_matrix(tiny: Json, osrm: tuple[str, type[FakeOsrm]]) -> None:
    url, handler = osrm
    with make_client(osrm_url=url) as client:
        body = client.post("/solve", json=osrm_travel(tiny)).json()
        assert body["report"]["feasible"] is True
        assert [path.split("/")[1] for path in handler.requests] == ["table"]

        check = client.post("/check", json=osrm_travel(tiny, solution=body["solution"]))
        assert check.json() == body["report"]
        default = client.post("/check", json={"problem": tiny, "solution": body["solution"]})
        assert default.json()["cost"] != body["report"]["cost"]

        if importlib.util.find_spec("folium") is not None:
            request = osrm_travel(tiny, solution=body["solution"])
            assert client.post("/map", json=request).status_code == 200
    assert all(path.split("/")[1] in ("table", "route") for path in handler.requests)


def test_job_with_road_matrix(tiny: Json, osrm: tuple[str, type[FakeOsrm]]) -> None:
    url, handler = osrm
    with make_client(osrm_url=url) as client:
        job = client.post("/jobs", json=osrm_travel(tiny)).json()
        done = wait_for_job(client, job["id"])
    assert done["status"] == "done"
    assert len(handler.requests) == 1


@pytest.mark.parametrize("endpoint", ["/solve", "/jobs", "/check", "/map"])
def test_road_matrix_needs_an_osrm_server(client: TestClient, tiny: Json, endpoint: str) -> None:
    extra = {"solution": hand_solution(tiny)} if endpoint in ("/check", "/map") else {}
    response = client.post(endpoint, json=osrm_travel(tiny, **extra))
    assert response.status_code == 422
    (error,) = response.json()["detail"]
    assert error["loc"] == ["body", "travel", "matrix"]
    assert "DISPATCHLAB_OSRM_URL" in error["msg"]


def test_road_matrix_needs_lat_lon(osrm: tuple[str, type[FakeOsrm]]) -> None:
    with make_client(osrm_url=osrm[0]) as client:
        response = client.post("/solve", json=osrm_travel(planar_problem()))
    assert response.status_code == 422
    assert "lat/lon" in response.json()["detail"][0]["msg"]


def test_osrm_failure_is_a_bad_gateway(tiny: Json, osrm: tuple[str, type[FakeOsrm]]) -> None:
    url, handler = osrm
    handler.cut_off = {tiny["orders"][0]["pickup"]["lon"]}
    with make_client(osrm_url=url) as client:
        solve = client.post("/solve", json=osrm_travel(tiny))
        check = client.post("/check", json=osrm_travel(tiny, solution=hand_solution(tiny)))
    for response in (solve, check):
        assert response.status_code == 502
        assert "OSRM found no route" in response.json()["detail"]


def test_unreachable_osrm_is_a_bad_gateway(tiny: Json) -> None:
    with make_client(osrm_url=CLOSED_PORT_URL) as client:
        response = client.post("/solve", json=osrm_travel(tiny))
    assert response.status_code == 502
    assert "could not be reached" in response.json()["detail"]
