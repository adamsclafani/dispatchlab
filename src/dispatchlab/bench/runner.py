"""Run solvers over sets of instances and report results against best known solutions."""

import csv
import statistics
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from dispatchlab.bench.bks import best_known
from dispatchlab.bench.lilim import load_instance
from dispatchlab.feasibility import check_solution
from dispatchlab.instance import Instance
from dispatchlab.models import Problem
from dispatchlab.solvers import Solver


@dataclass(frozen=True)
class RunResult:
    """One solver run on one instance. Distance is in the instance's units."""

    instance: str
    solver: str
    orders: int
    feasible: bool
    vehicles: int
    distance: float
    unassigned: int
    runtime_s: float
    bks_vehicles: int | None = None
    bks_distance: float | None = None

    @property
    def vehicle_gap(self) -> int | None:
        return None if self.bks_vehicles is None else self.vehicles - self.bks_vehicles

    @property
    def distance_gap_pct(self) -> float | None:
        if self.bks_distance is None:
            return None
        return 100 * (self.distance - self.bks_distance) / self.bks_distance


def load_problem(path: Path) -> Problem:
    """Load a Li & Lim ``.txt`` instance or a dispatchlab ``.json`` problem."""
    if path.suffix.lower() == ".txt":
        return load_instance(path).problem
    return Problem.from_json_file(path)


def collect_instances(paths: Iterable[Path]) -> list[Path]:
    """Expand directories into their ``.txt`` and ``.json`` files, sorted by name."""
    out: list[Path] = []
    for path in paths:
        if path.is_dir():
            found = sorted(p for p in path.iterdir() if p.suffix.lower() in {".txt", ".json"})
            out.extend(found)
        else:
            out.append(path)
    return out


def run_one(problem: Problem, solver: Solver, *, seed: int, time_limit: float | None) -> RunResult:
    instance = Instance.build(problem)
    started = time.perf_counter()
    solution = solver.solve(instance, seed=seed, time_limit=time_limit)
    runtime = time.perf_counter() - started
    report = check_solution(instance, solution)
    bks = best_known().get(problem.name.lower())
    return RunResult(
        instance=problem.name,
        solver=solver.name,
        orders=len(problem.orders),
        feasible=report.is_feasible,
        vehicles=report.cost.vehicles_used,
        distance=report.cost.distance,
        unassigned=report.cost.unassigned,
        runtime_s=runtime,
        bks_vehicles=bks.vehicles if bks else None,
        bks_distance=bks.distance if bks else None,
    )


def run_benchmark(
    paths: Sequence[Path],
    solvers: Sequence[Solver],
    *,
    seed: int = 0,
    time_limit: float | None = None,
    progress: Callable[[RunResult], None] | None = None,
) -> list[RunResult]:
    results: list[RunResult] = []
    for path in paths:
        problem = load_problem(path)
        for solver in solvers:
            result = run_one(problem, solver, seed=seed, time_limit=time_limit)
            results.append(result)
            if progress is not None:
                progress(result)
    return results


def write_csv(results: Sequence[RunResult], path: Path) -> None:
    names = [f.name for f in fields(RunResult)] + ["vehicle_gap", "distance_gap_pct"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=names)
        writer.writeheader()
        for r in results:
            row = asdict(r) | {"vehicle_gap": r.vehicle_gap, "distance_gap_pct": r.distance_gap_pct}
            writer.writerow({k: _csv_value(v) for k, v in row.items()})


def _csv_value(value: object) -> object:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.4f}"
    return value


def render_markdown(results: Sequence[RunResult], *, title: str, notes: Sequence[str] = ()) -> str:
    lines = [f"# {title}", ""]
    for note in notes:
        lines += [note, ""]
    solvers = list(dict.fromkeys(r.solver for r in results))
    # With several solvers, each is also compared with the first, instance by instance.
    baseline = {r.instance: r.distance for r in results if r.solver == solvers[0]}
    compare = len(solvers) > 1
    lines += ["## Summary", ""]
    if compare:
        lines += [
            f"Distance vs {solvers[0]} is the mean change in distance per instance "
            f"relative to {solvers[0]}.",
            "",
        ]
    lines += [
        "| Solver | Instances | Feasible | Unassigned | Vehicles | BKS vehicles "
        "| Same vehicles as BKS | Mean distance gap "
        + (f"| Distance vs {solvers[0]} " if compare else "")
        + "| Runtime |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | "
        + ("---: | " if compare else "")
        + "---: |",
    ]
    for solver in solvers:
        rs = [r for r in results if r.solver == solver]
        with_bks = [r for r in rs if r.bks_vehicles is not None]
        gaps = [g for r in with_bks if (g := r.distance_gap_pct) is not None]
        changes = [
            100 * (r.distance - base) / base
            for r in rs
            if (base := baseline.get(r.instance))  # skips a zero-distance baseline
        ]
        lines.append(
            f"| {solver} | {len(rs)} | {sum(r.feasible for r in rs)} "
            f"| {sum(r.unassigned for r in rs)} | {sum(r.vehicles for r in rs)} "
            f"| {_or_dash(sum(r.bks_vehicles or 0 for r in with_bks) if with_bks else None)} "
            f"| {_or_dash(sum(r.vehicle_gap == 0 for r in with_bks) if with_bks else None)} "
            f"| {_pct(statistics.fmean(gaps) if gaps else None)} "
            + (f"| {_pct(statistics.fmean(changes) if changes else None)} " if compare else "")
            + f"| {sum(r.runtime_s for r in rs):.1f} s |"
        )
    lines += [
        "",
        "## Per instance",
        "",
        "| Instance | Solver | Orders | Feasible | Unassigned | Vehicles (BKS) | Distance (BKS) "
        "| Distance gap | Runtime |",
        "| --- | --- | ---: | :---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in results:
        lines.append(
            f"| {r.instance} | {r.solver} | {r.orders} | {'yes' if r.feasible else 'no'} "
            f"| {r.unassigned} | {r.vehicles} ({_or_dash(r.bks_vehicles)}) "
            f"| {r.distance:.2f} ({_or_dash(r.bks_distance)}) | {_pct(r.distance_gap_pct)} "
            f"| {r.runtime_s:.2f} s |"
        )
    return "\n".join(lines) + "\n"


def _or_dash(value: object) -> str:
    return "-" if value is None else str(value)


def _pct(value: float | None) -> str:
    if value is None:
        return "-"
    if abs(value) < 0.05:  # avoid "-0.0%" from rounding in published distances
        return "0.0%"
    return f"{value:+.1f}%"
