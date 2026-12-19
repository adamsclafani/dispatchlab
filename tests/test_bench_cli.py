import csv
import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest

from dispatchlab.bench.download import DATASETS, Dataset
from dispatchlab.cli import main

LILIM = Path(__file__).parent / "data" / "lilim"


def test_bench_run_writes_reports(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["bench", "run", str(LILIM), "--out", str(tmp_path), "--name", "fixtures"]) == 0
    markdown = capsys.readouterr().out
    assert "# Benchmark: fixtures" in markdown
    assert "| lc101 | greedy | 53 | yes |" in markdown
    assert (tmp_path / "fixtures.md").read_text() == markdown
    with (tmp_path / "fixtures.csv").open() as fh:
        rows = list(csv.DictReader(fh))
    assert [r["instance"] for r in rows] == ["lc101", "lr101", "lrc201"]
    assert rows[0]["bks_vehicles"] == "10"
    # Published distances are rounded to 2 decimals, so a matching solution can show a
    # tiny negative gap.
    assert float(rows[0]["distance_gap_pct"]) > -0.01


def test_bench_run_on_json_problem(
    tiny_problem_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["bench", "run", str(tiny_problem_path)]) == 0
    out = capsys.readouterr().out
    # No best known solution for the tiny example: shown as dashes.
    assert "| tiny | greedy | 3 | yes | 0 | 1 (-) |" in out


def test_bench_run_with_no_instances(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["bench", "run", str(tmp_path)]) == 2
    assert "no instance files found" in capsys.readouterr().err


def test_bench_download(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("pdp_100/lc101.txt", (LILIM / "lc101.txt").read_bytes())
    archive = buf.getvalue()
    monkeypatch.setattr("dispatchlab.bench.download.fetch", lambda url: archive)
    monkeypatch.setitem(
        DATASETS,
        "li-lim-100",
        Dataset("li-lim-100", "https://example.invalid", hashlib.sha256(archive).hexdigest()),
    )
    assert main(["bench", "download", "li-lim-100", "--dest", str(tmp_path)]) == 0
    assert (tmp_path / "li-lim-100" / "lc101.txt").exists()


def test_generate_single(tmp_path: Path) -> None:
    out = tmp_path / "city.json"
    assert (
        main(["generate", "--orders", "12", "--drivers", "3", "--seed", "5", "-o", str(out)]) == 0
    )
    data = json.loads(out.read_text())
    assert data["name"] == "city-12o-3d-s5"
    assert len(data["orders"]) == 12


def test_generate_many(tmp_path: Path) -> None:
    args = ["generate", "--orders", "5", "--count", "3", "--seed", "10", "--out-dir", str(tmp_path)]
    assert main(args) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "city-5o-10d-s10.json",
        "city-5o-10d-s11.json",
        "city-5o-10d-s12.json",
    ]


def test_generate_rejects_count_with_single_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["generate", "--count", "2", "-o", str(tmp_path / "x.json")]) == 2
    assert "--out-dir" in capsys.readouterr().err


def test_bench_run_compares_solvers_with_the_first(capsys: pytest.CaptureFixture[str]) -> None:
    path = str(LILIM / "lr101.txt")
    assert main(["bench", "run", path, "--solver", "greedy", "--solver", "ls"]) == 0
    out = capsys.readouterr().out
    assert "| Distance vs greedy |" in out
    greedy_row = next(line for line in out.splitlines() if line.startswith("| greedy | 1 |"))
    ls_row = next(line for line in out.splitlines() if line.startswith("| ls | 1 |"))
    assert greedy_row.split("|")[9].strip() == "0.0%"
    assert ls_row.split("|")[9].strip().startswith("-")  # local search shortens lr101


def test_bench_run_over_seeds_in_parallel(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["bench", "run", str(LILIM / "lr101.txt"), "--solver", "greedy", "--solver", "alns"]
    args += ["--seeds", "2", "--jobs", "2", "--time-limit", "0.3", "--out", str(tmp_path)]
    assert main([*args, "--name", "seeds"]) == 0
    out = capsys.readouterr().out
    assert "Seeds 0 to 1." in out
    assert "| Gap range |" in out
    # greedy ignores the seed and runs once; ALNS runs once per seed.
    assert "| greedy | 1 | 1 | 1 / 1 |" in out
    assert "| alns | 2 | 1 | 2 / 2 |" in out
    with (tmp_path / "seeds.csv").open() as fh:
        rows = list(csv.DictReader(fh))
    assert [(r["solver"], r["seed"]) for r in rows] == [
        ("greedy", "0"),
        ("alns", "0"),
        ("alns", "1"),
    ]


def test_bench_run_rejects_zero_seeds(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["bench", "run", str(LILIM), "--seeds", "0"]) == 2
    assert "at least 1" in capsys.readouterr().err


def test_bench_simulate_compares_policies(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    gen = ["generate", "--orders", "8", "--drivers", "2", "--dynamic-share", "0.5"]
    assert main([*gen, "--count", "2", "--out-dir", str(tmp_path / "days")]) == 0
    args = ["bench", "simulate", str(tmp_path / "days"), "--policy", "insert"]
    args += ["--policy", "periodic:30m,arrival", "--delays", "none", "--delays", "0.2:0.1"]
    args += ["--seeds", "2", "--iterations", "10", "--jobs", "2"]
    args += ["--out", str(tmp_path), "--name", "sim"]
    assert main(args) == 0
    report = (tmp_path / "sim.md").read_text()
    assert "### Delays: none" in report
    assert "### Delays: spread 0.2, incidents 0.1" in report
    assert "| periodic:30m,arrival | 4 |" in report
    rows = list(csv.DictReader(io.StringIO((tmp_path / "sim.csv").read_text())))
    assert len(rows) == 2 * 2 * 2 * 2  # scenarios x delays x policies x seeds
    assert {r["policy"] for r in rows} == {"insert", "periodic:30m,arrival"}
    capsys.readouterr()
    assert main(["bench", "simulate", str(tmp_path / "days"), "--delays", "soon"]) == 2
    assert "SPREAD:RATE" in capsys.readouterr().err
