"""Compare re-optimization policies by simulating days over sets of scenarios."""

import csv
import statistics
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from dispatchlab.sim import DelayModel, Policy, Scenario, simulate


@dataclass(frozen=True)
class SimRunResult:
    """One simulated day. Times in seconds, distance in meters (problem units if planar)."""

    scenario: str
    policy: str
    delays: str
    seed: int
    orders: int
    delivered: int
    rejected: int
    missed: int
    on_time: int
    total_lateness: float
    max_lateness: float
    late_breaks: int
    overtime: float
    distance: float
    decisions: int
    solver_runs: int
    runtime_total: float
    runtime_max: float

    @property
    def on_time_rate(self) -> float:
        return self.on_time / self.delivered if self.delivered else 1.0


def parse_delays(text: str) -> tuple[str, DelayModel]:
    """``none``, or ``SPREAD:RATE`` such as ``0.2:0.05``, with its label."""
    if text == "none":
        return "none", DelayModel()
    try:
        spread, rate = (float(part) for part in text.split(":"))
    except ValueError:
        message = f"delays must be 'none' or SPREAD:RATE, e.g. 0.2:0.05; got {text!r}"
        raise ValueError(message) from None
    return f"spread {spread:g}, incidents {rate:g}", DelayModel(spread=spread, incident_rate=rate)


def run_simulations(
    paths: Sequence[Path],
    policies: Sequence[Policy],
    delays: Sequence[tuple[str, DelayModel]],
    *,
    seeds: Sequence[int] = (0,),
    jobs: int = 1,
    progress: Callable[[SimRunResult], None] | None = None,
) -> list[SimRunResult]:
    """Simulate every scenario under every delay setting, policy and seed.

    Results come back in a fixed order: by scenario, delays, policy, then seed.
    """
    tasks = [
        (path, label, model, policy, seed)
        for path in paths
        for label, model in delays
        for policy in policies
        for seed in seeds
    ]
    results: list[SimRunResult | None] = [None] * len(tasks)
    if jobs <= 1:
        for k, task in enumerate(tasks):
            results[k] = result = _run_task(*task)
            if progress is not None:
                progress(result)
    else:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            futures = {pool.submit(_run_task, *task): k for k, task in enumerate(tasks)}
            for future in as_completed(futures):
                results[futures[future]] = result = future.result()
                if progress is not None:
                    progress(result)
    return [r for r in results if r is not None]


def _run_task(
    path: Path, label: str, delays: DelayModel, policy: Policy, seed: int
) -> SimRunResult:
    scenario = Scenario.from_json_file(path)
    scenario = scenario.model_copy(update={"delays": delays})
    m = simulate(scenario, policy, seed=seed).metrics
    return SimRunResult(
        scenario=scenario.problem.name,
        policy=policy.name,
        delays=label,
        seed=seed,
        orders=m.orders,
        delivered=m.delivered,
        rejected=m.rejected,
        missed=m.missed,
        on_time=m.on_time,
        total_lateness=m.total_lateness,
        max_lateness=m.max_lateness,
        late_breaks=m.late_breaks,
        overtime=m.overtime,
        distance=m.distance,
        decisions=m.decisions,
        solver_runs=m.solver_runs,
        runtime_total=m.runtime_total,
        runtime_max=m.runtime_max,
    )


def write_sim_csv(results: Sequence[SimRunResult], path: Path) -> None:
    names = [f.name for f in fields(SimRunResult)]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=names)
        writer.writeheader()
        for r in results:
            row = asdict(r)
            writer.writerow({k: f"{v:.4f}" if isinstance(v, float) else v for k, v in row.items()})


def render_sim_markdown(
    results: Sequence[SimRunResult], *, title: str, notes: Sequence[str] = ()
) -> str:
    lines = [f"# {title}", ""]
    for note in notes:
        lines += [note, ""]
    policies = list(dict.fromkeys(r.policy for r in results))
    settings = list(dict.fromkeys(r.delays for r in results))
    base = policies[0]
    baseline = {(r.scenario, r.delays, r.seed): r for r in results if r.policy == base}
    lines += [
        "## Summary",
        "",
        "Means per simulated day. On time is the share of delivered orders whose pickup "
        "and delivery both started inside their windows. Lateness adds up, over all stops, "
        "how long after its window closed service started; worst is the largest single "
        f"delay over all days. Distance vs {base} is the mean change against {base} on the "
        "same scenario, delays and seed. Decision time is wall-clock time spent deciding, "
        "per day; slowest is the longest single decision.",
        "",
    ]
    for setting in settings:
        lines += [
            f"### Delays: {setting}",
            "",
            "| Policy | Days | Delivered | Rejected | On time | Lateness | Worst | Late breaks "
            f"| Distance | vs {base} | ALNS runs | Decision time | Slowest |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: "
            "| ---: |",
        ]
        for policy in policies:
            rs = [r for r in results if r.policy == policy and r.delays == setting]
            if not rs:
                continue
            changes = [
                100 * (r.distance - b.distance) / b.distance
                for r in rs
                if (b := baseline.get((r.scenario, r.delays, r.seed))) and b.distance
            ]
            delivered = sum(r.delivered for r in rs)
            on_time = 100 * sum(r.on_time for r in rs) / delivered if delivered else 100.0
            lines.append(
                f"| {policy} | {len(rs)} | {_mean(r.delivered for r in rs):.1f} "
                f"| {_mean(r.rejected + r.missed for r in rs):.1f} | {on_time:.1f}% "
                f"| {_minutes(_mean(r.total_lateness for r in rs))} "
                f"| {_minutes(max(r.max_lateness for r in rs))} "
                f"| {_mean(r.late_breaks for r in rs):.1f} "
                f"| {_mean(r.distance for r in rs) / 1000:.1f} km "
                f"| {_pct(statistics.fmean(changes)) if changes else '-'} "
                f"| {_mean(r.solver_runs for r in rs):.1f} "
                f"| {_mean(r.runtime_total for r in rs):.1f} s "
                f"| {max(r.runtime_max for r in rs):.2f} s |"
            )
        lines.append("")
    lines += [
        "## Per scenario",
        "",
        "Means over seeds.",
        "",
        "| Scenario | Delays | Policy | Delivered | On time | Lateness | Distance |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: |",
    ]
    rows: dict[tuple[str, str, str], list[SimRunResult]] = defaultdict(list)
    for r in results:
        rows[r.scenario, r.delays, r.policy].append(r)
    for (scenario, setting, policy), rs in rows.items():
        delivered = sum(r.delivered for r in rs)
        on_time = 100 * sum(r.on_time for r in rs) / delivered if delivered else 100.0
        lines.append(
            f"| {scenario} | {setting} | {policy} | {_mean(r.delivered for r in rs):.1f} "
            f"| {on_time:.1f}% | {_minutes(_mean(r.total_lateness for r in rs))} "
            f"| {_mean(r.distance for r in rs) / 1000:.1f} km |"
        )
    return "\n".join(lines) + "\n"


def _mean(values: Iterable[float]) -> float:
    return statistics.fmean(values)


def _minutes(seconds: float) -> str:
    return f"{seconds / 60:.1f} min"


def _pct(value: float) -> str:
    return "0.0%" if abs(value) < 0.05 else f"{value:+.1f}%"
