"""The REST API, through FastAPI's test client. Skipped without the ``api`` extra."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx2")

from fastapi.testclient import TestClient

from dispatchlab import __version__
from dispatchlab.api import Settings, create_app
from dispatchlab.solvers import SOLVERS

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
    assert {"/health", "/version", "/check"} <= set(schema["paths"])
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
