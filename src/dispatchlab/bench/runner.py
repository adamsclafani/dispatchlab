"""Run solvers over sets of instances and report results against best known solutions."""

import csv
import statistics
import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor, as_completed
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
    seed: int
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


def uses_seed(solver: Solver) -> bool:
    """Whether different seeds can give a solver different results (default: yes)."""
    return bool(getattr(solver, "uses_seed", True))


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
        seed=seed,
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
    seeds: Sequence[int] = (0,),
    time_limit: float | None = None,
    jobs: int = 1,
    progress: Callable[[RunResult], None] | None = None,
) -> list[RunResult]:
    """Run every solver on every instance, once per seed for solvers that use one.

    Solvers without randomness (``uses_seed = False``) run once, with the first seed.
    With ``jobs > 1`` runs go to that many worker processes; keep it at or below the
    number of physical cores so time-limited solvers get comparable CPU time. Results
    come back in a fixed order: by instance, then solver, then seed.
    """
    tasks = [
        (path, solver, seed)
        for path in paths
        for solver in solvers
        for seed in (seeds if uses_seed(solver) else seeds[:1])
    ]
    results: list[RunResult | None] = [None] * len(tasks)
    if jobs <= 1:
        for k, task in enumerate(tasks):
            results[k] = _run_task(*task, time_limit)
            if progress is not None:
                progress(results[k])  # type: ignore[arg-type]
    else:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            futures = {pool.submit(_run_task, *task, time_limit): k for k, task in enumerate(tasks)}
            for future in as_completed(futures):
                results[futures[future]] = result = future.result()
                if progress is not None:
                    progress(result)
    return [r for r in results if r is not None]


def _run_task(path: Path, solver: Solver, seed: int, time_limit: float | None) -> RunResult:
    return run_one(load_problem(path), solver, seed=seed, time_limit=time_limit)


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
    if len({(r.instance, r.solver) for r in results}) < len(results):
        return _render_seeded(results, lines)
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


def _render_seeded(results: Sequence[RunResult], lines: list[str]) -> str:
    """Report for runs over several seeds: means over seeds, with their spread."""
    solvers = list(dict.fromkeys(r.solver for r in results))
    runs: dict[str, dict[int, list[RunResult]]] = defaultdict(lambda: defaultdict(list))
    for r in results:
        runs[r.solver][r.seed].append(r)
    base_runs = [r for r in results if r.solver == solvers[0]]
    baseline = {
        inst: statistics.fmean(r.distance for r in base_runs if r.instance == inst)
        for inst in {r.instance for r in base_runs}
    }
    lines += [
        "## Summary",
        "",
        "Solvers that use a seed ran once per seed; the others ran once. Columns are means "
        "over seeds. Gap range is the lowest and highest per-seed mean distance gap. "
        f"Distance vs {solvers[0]} is the mean change in distance per instance relative to "
        f"{solvers[0]}. Runtime is the total per seed.",
        "",
        "| Solver | Seeds | Instances | Feasible runs | Unassigned | Vehicles | BKS vehicles "
        "| Same vehicles as BKS | Mean distance gap | Gap range "
        f"| Distance vs {solvers[0]} | Runtime |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for solver in solvers:
        per_seed = list(runs[solver].values())
        everything = [r for rs in per_seed for r in rs]
        with_bks = [r for r in per_seed[0] if r.bks_vehicles is not None]

        def mean(metric: Callable[[list[RunResult]], float], rows: list[list[RunResult]]) -> float:
            return statistics.fmean(metric(rs) for rs in rows)

        gaps = [
            statistics.fmean(g for r in rs if (g := r.distance_gap_pct) is not None)
            for rs in per_seed
            if any(r.distance_gap_pct is not None for r in rs)
        ]
        changes = [
            100 * (r.distance - base) / base
            for r in everything
            if (base := baseline.get(r.instance))
        ]
        same = (
            _num(mean(lambda rs: sum(r.vehicle_gap == 0 for r in rs), per_seed))
            if with_bks
            else "-"
        )
        lines.append(
            f"| {solver} | {len(per_seed)} | {len(per_seed[0])} "
            f"| {sum(r.feasible for r in everything)} / {len(everything)} "
            f"| {_num(mean(lambda rs: sum(r.unassigned for r in rs), per_seed))} "
            f"| {_num(mean(lambda rs: sum(r.vehicles for r in rs), per_seed))} "
            f"| {sum(r.bks_vehicles or 0 for r in with_bks) if with_bks else '-'} "
            f"| {same} "
            f"| {_pct(statistics.fmean(gaps) if gaps else None)} "
            f"| {_pct(min(gaps)) + ' to ' + _pct(max(gaps)) if gaps else '-'} "
            f"| {_pct(statistics.fmean(changes) if changes else None)} "
            f"| {mean(lambda rs: sum(r.runtime_s for r in rs), per_seed):.1f} s |"
        )
    lines += [
        "",
        "## Per instance",
        "",
        "Means over seeds, and the best run by vehicles then distance.",
        "",
        "| Instance | Solver | Orders | Feasible runs | Unassigned | Vehicles (BKS) "
        "| Distance (BKS) | Distance gap | Best run | Runtime |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    rows: dict[tuple[str, str], list[RunResult]] = defaultdict(list)
    for r in results:
        rows[r.instance, r.solver].append(r)
    for (inst, solver), rs in rows.items():
        first = rs[0]
        gaps = [g for r in rs if (g := r.distance_gap_pct) is not None]
        best = min(rs, key=lambda r: (r.unassigned, r.vehicles, r.distance))
        lines.append(
            f"| {inst} | {solver} | {first.orders} | {sum(r.feasible for r in rs)} / {len(rs)} "
            f"| {_num(statistics.fmean(r.unassigned for r in rs))} "
            f"| {_num(statistics.fmean(r.vehicles for r in rs))} ({_or_dash(first.bks_vehicles)}) "
            f"| {statistics.fmean(r.distance for r in rs):.2f} ({_or_dash(first.bks_distance)}) "
            f"| {_pct(statistics.fmean(gaps) if gaps else None)} "
            f"| {best.vehicles}, {best.distance:.2f} "
            f"| {statistics.fmean(r.runtime_s for r in rs):.2f} s |"
        )
    return "\n".join(lines) + "\n"


def _num(value: float) -> str:
    """A mean: as an integer when it is one, otherwise with one decimal."""
    return str(round(value)) if abs(value - round(value)) < 1e-9 else f"{value:.1f}"


def _or_dash(value: object) -> str:
    return "-" if value is None else str(value)


def _pct(value: float | None) -> str:
    if value is None:
        return "-"
    if abs(value) < 0.05:  # avoid "-0.0%" from rounding in published distances
        return "0.0%"
    return f"{value:+.1f}%"
