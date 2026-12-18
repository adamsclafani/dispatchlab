import hashlib
import io
import zipfile
from pathlib import Path

import pytest

from dispatchlab.bench.bks import best_known
from dispatchlab.bench.download import DATASETS, download, extract_instances
from dispatchlab.bench.lilim import load_instance, parse_instance, parse_solution
from dispatchlab.feasibility import check_solution
from dispatchlab.instance import Instance
from dispatchlab.models import PlanarLocation, StopKind

DATA = Path(__file__).parent / "data" / "lilim"

TINY = """2\t50\t1
0\t0\t0\t0\t0\t1000\t0\t0\t0
1\t3\t4\t10\t0\t100\t5\t0\t2
2\t6\t8\t-10\t0\t200\t5\t1\t0
"""


def test_parse_small_instance() -> None:
    inst = parse_instance(TINY, "tiny")
    problem = inst.problem
    assert problem.name == "tiny"
    assert problem.is_planar
    (order,) = problem.orders
    assert order.id == "1"
    assert order.pickup == PlanarLocation(x=3, y=4)
    assert order.load.weight_kg == 10
    assert order.pickup_service_time == 5
    assert [d.id for d in problem.drivers] == ["v1", "v2"]
    assert problem.vehicle("v1").capacity.weight_kg == 50
    assert problem.driver("v1").shift.end == 1000
    assert inst.stops[2].kind is StopKind.DELIVERY
    assert inst.stops[2].order_id == "1"


@pytest.mark.parametrize(
    ("text", "match"),
    [
        ("", "empty instance"),
        ("2\t50\t1\n0\t0\t0\n", "malformed"),
        ("2\t50\t1\n1\t3\t4\t10\t0\t100\t5\t0\t2\n2\t6\t8\t-10\t0\t200\t5\t1\t0\n", "no depot"),
        (TINY + "3\t1\t1\t-5\t0\t100\t0\t1\t0\n", "without a partner"),
        (TINY.replace("5\t0\t2", "5\t0\t9"), "no matching delivery"),
    ],
)
def test_rejects_malformed_instances(text: str, match: str) -> None:
    with pytest.raises(ValueError, match=match):
        parse_instance(text, "bad")


def test_parse_solution_rejects_unknown_tasks() -> None:
    inst = parse_instance(TINY, "tiny")
    with pytest.raises(ValueError, match="unknown task"):
        parse_solution("Route 1 : 1 7\n", inst)


def test_parse_solution_rejects_too_many_routes() -> None:
    inst = parse_instance(TINY, "tiny")
    with pytest.raises(ValueError, match="more routes than vehicles"):
        parse_solution("Route 1 : 1 2\nRoute 2 :\nRoute 3 :\n", inst)


@pytest.mark.parametrize("name", ["lc101", "lr101", "lrc201"])
def test_published_best_solution_scores_as_published(name: str) -> None:
    inst = load_instance(DATA / f"{name}.txt")
    solution = parse_solution((DATA / f"{name}.sol.txt").read_text(), inst)
    report = check_solution(Instance.build(inst.problem), solution)
    assert report.is_feasible, [v.message for v in report.violations]
    bks = best_known()[name]
    assert report.cost.vehicles_used == bks.vehicles
    assert round(report.cost.distance, 2) == pytest.approx(bks.distance, abs=0.005)


def test_best_known_table() -> None:
    table = best_known()
    assert len([n for n in table if n.startswith("l") and len(n) <= 6]) == 56
    assert table["lc101"].vehicles == 10
    assert table["lrc208"].distance == 852.76


def _zip(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_extract_flattens_and_filters(tmp_path: Path) -> None:
    archive = _zip({"pdp_100/LC101.txt": b"x", "pdp_100/readme.pdf": b"y", "../evil.txt": b"z"})
    written = extract_instances(archive, hashlib.sha256(archive).hexdigest(), tmp_path)
    assert [p.name for p in written] == ["evil.txt", "lc101.txt"]
    assert all(p.parent == tmp_path for p in written)


def test_extract_rejects_bad_checksum(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="checksum mismatch"):
        extract_instances(_zip({"a.txt": b"x"}), "0" * 64, tmp_path)


def test_download_uses_the_pinned_checksum(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    archive = _zip({"lc101.txt": b"x"})
    monkeypatch.setattr("dispatchlab.bench.download.fetch", lambda url: archive)
    monkeypatch.setitem(
        DATASETS, "li-lim-100", DATASETS["li-lim-100"].__class__(
            "li-lim-100", "https://example.invalid", hashlib.sha256(archive).hexdigest()
        )
    )  # fmt: skip
    (path,) = download("li-lim-100", tmp_path)
    assert path == tmp_path / "li-lim-100" / "lc101.txt"


def test_download_unknown_dataset(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unknown dataset"):
        download("solomon", tmp_path)
