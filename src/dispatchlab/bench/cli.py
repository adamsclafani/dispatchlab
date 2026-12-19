"""CLI commands for benchmarks: ``bench download``, ``bench run``, ``bench simulate`` and
``generate``."""

import argparse
import sys
from pathlib import Path
from typing import Any

from dispatchlab import __version__
from dispatchlab.bench.download import DATASETS, download
from dispatchlab.bench.generator import CityConfig, generate_city
from dispatchlab.bench.runner import (
    RunResult,
    collect_instances,
    render_markdown,
    run_benchmark,
    write_csv,
)
from dispatchlab.bench.simulation import (
    SimRunResult,
    parse_delays,
    render_sim_markdown,
    run_simulations,
    write_sim_csv,
)
from dispatchlab.sim import Policy
from dispatchlab.solvers import SOLVERS, get_solver

DEFAULT_INSTANCE_ROOT = Path("benchmarks/instances")


def add_bench_commands(commands: "argparse._SubParsersAction[Any]") -> None:
    bench = commands.add_parser("bench", help="download benchmark sets and run solvers on them")
    bench_commands = bench.add_subparsers(dest="bench_command", metavar="COMMAND", required=True)

    dl = bench_commands.add_parser(
        "download",
        help="download a benchmark instance set",
        description="Download an instance set and verify its checksum.",
    )
    dl.add_argument("dataset", choices=list(DATASETS))
    dl.add_argument(
        "--dest",
        type=Path,
        default=DEFAULT_INSTANCE_ROOT,
        help="parent directory (default: %(default)s)",
    )
    dl.set_defaults(handler=_download)

    run = bench_commands.add_parser(
        "run",
        help="run solvers on instances and write a report",
        description="Run solvers on instance files or directories (.txt for Li & Lim, "
        ".json for dispatchlab problems) and write CSV and Markdown reports.",
    )
    run.add_argument("paths", nargs="+", type=Path, metavar="PATH")
    run.add_argument(
        "--solver",
        dest="solvers",
        action="append",
        choices=sorted(SOLVERS),
        help="solver to run; repeat for several (default: greedy)",
    )
    run.add_argument("--seed", type=int, default=0, help="first seed (default: %(default)s)")
    run.add_argument(
        "--seeds",
        type=int,
        default=1,
        help="number of seeds for solvers that use one (default: %(default)s)",
    )
    run.add_argument(
        "--jobs",
        type=int,
        default=1,
        help="parallel runs; at most the number of physical cores (default: %(default)s)",
    )
    run.add_argument("--time-limit", type=float, help="per-instance time limit in seconds")
    run.add_argument("--out", type=Path, help="directory for <name>.csv and <name>.md")
    run.add_argument("--name", help="report name (default: derived from the first path)")
    run.set_defaults(handler=_run)

    sim = bench_commands.add_parser(
        "simulate",
        help="compare re-optimization policies over scenarios",
        description="Simulate every scenario under every delay setting, policy and seed, "
        "and write CSV and Markdown reports. The first policy is the baseline.",
    )
    sim.add_argument("paths", nargs="+", type=Path, metavar="PATH")
    sim.add_argument(
        "--policy",
        dest="policies",
        action="append",
        help="policy to compare; repeat for several (default: insert and periodic:10m)",
    )
    sim.add_argument(
        "--delays",
        action="append",
        help="'none' or SPREAD:RATE, e.g. 0.2:0.05; repeat for several (default: none)",
    )
    sim.add_argument("--seed", type=int, default=0, help="first seed (default: %(default)s)")
    sim.add_argument("--seeds", type=int, default=1, help="number of seeds (default: 1)")
    sim.add_argument(
        "--iterations", type=int, default=300, help="ALNS iterations per run (default: 300)"
    )
    sim.add_argument("--jobs", type=int, default=1, help="parallel runs (default: 1)")
    sim.add_argument("--out", type=Path, help="directory for <name>.csv and <name>.md")
    sim.add_argument("--name", help="report name (default: derived from the first path)")
    sim.set_defaults(handler=_simulate)

    gen = commands.add_parser(
        "generate",
        help="generate synthetic city problems",
        description="Generate realistic last-mile problems around a city center.",
    )
    gen.add_argument("--orders", type=int, default=CityConfig.n_orders)
    gen.add_argument("--drivers", type=int, default=CityConfig.n_drivers)
    gen.add_argument("--radius-km", type=float, default=CityConfig.radius_km)
    gen.add_argument(
        "--dynamic-share",
        type=float,
        default=CityConfig.dynamic_share,
        help="fraction of orders released during the day (default: %(default)s)",
    )
    gen.add_argument("--seed", type=int, default=1, help="first seed (default: %(default)s)")
    gen.add_argument("--count", type=int, default=1, help="number of problems, one per seed")
    target = gen.add_mutually_exclusive_group(required=True)
    target.add_argument("-o", "--out", type=Path, help="output file (with --count 1)")
    target.add_argument("--out-dir", type=Path, help="output directory, one file per problem")
    gen.set_defaults(handler=_generate)


def _download(args: argparse.Namespace) -> int:
    files = download(args.dataset, args.dest)
    print(f"Wrote {len(files)} instances to {args.dest / args.dataset}")
    return 0


def _run(args: argparse.Namespace) -> int:
    paths = collect_instances(args.paths)
    if not paths:
        raise ValueError("no instance files found")
    solvers = [get_solver(name) for name in args.solvers or ["greedy"]]
    if args.seeds < 1 or args.jobs < 1:
        raise ValueError("--seeds and --jobs must be at least 1")
    seeds = list(range(args.seed, args.seed + args.seeds))

    def progress(r: RunResult) -> None:
        status = "ok" if r.feasible else "INFEASIBLE"
        print(
            f"{r.instance:>12} {r.solver:>13} {r.seed:3d}  vehicles {r.vehicles:3d}  "
            f"distance {r.distance:12.2f}  {r.runtime_s:6.2f} s  {status}",
            file=sys.stderr,
        )

    results = run_benchmark(
        paths,
        solvers,
        seeds=seeds,
        time_limit=args.time_limit,
        jobs=args.jobs,
        progress=progress,
    )
    name = args.name or args.paths[0].resolve().name
    solver_list = ", ".join(s.name for s in solvers)
    notes = [
        f"Solvers: {solver_list}. "
        + (f"Seed {args.seed}. " if len(seeds) == 1 else f"Seeds {seeds[0]} to {seeds[-1]}. ")
        + f"Time limit: {args.time_limit or 'none'}. Parallel runs: {args.jobs}. "
        f"dispatchlab {__version__}.",
        "Vehicles and distance are compared with the best known solution (BKS) where one "
        "is known. Li & Lim ranks solutions by vehicles first, then distance, so a distance "
        "gap is only a like-for-like comparison when the vehicle counts match.",
        "Distances are in instance units: Euclidean units for Li & Lim, meters for "
        "dispatchlab problems. Runtimes are wall-clock seconds for the solve alone.",
    ]
    markdown = render_markdown(results, title=f"Benchmark: {name}", notes=notes)
    if args.out is not None:
        write_csv(results, args.out / f"{name}.csv")
        (args.out / f"{name}.md").write_text(markdown, encoding="utf-8")
        print(f"Wrote {args.out / name}.csv and .md", file=sys.stderr)
    sys.stdout.write(markdown)
    return 0 if all(r.feasible for r in results) else 1


def _simulate(args: argparse.Namespace) -> int:
    paths = collect_instances(args.paths)
    if not paths:
        raise ValueError("no scenario files found")
    if args.seeds < 1 or args.jobs < 1:
        raise ValueError("--seeds and --jobs must be at least 1")
    specs = args.policies or ["insert", "periodic:10m"]
    policies = [Policy.parse(spec, iterations=args.iterations) for spec in specs]
    delays = [parse_delays(text) for text in args.delays or ["none"]]
    seeds = list(range(args.seed, args.seed + args.seeds))

    def progress(r: SimRunResult) -> None:
        print(
            f"{r.scenario:>16} {r.policy:>20} {r.seed:3d}  {r.delays:>24}  "
            f"on time {100 * r.on_time_rate:5.1f}%  distance {r.distance / 1000:7.1f} km  "
            f"{r.runtime_total:6.1f} s",
            file=sys.stderr,
        )

    results = run_simulations(
        paths, policies, delays, seeds=seeds, jobs=args.jobs, progress=progress
    )
    name = args.name or args.paths[0].resolve().name
    notes = [
        f"Policies: {', '.join(p.name for p in policies)}, with {args.iterations} ALNS "
        f"iterations per run. Delays: {'; '.join(label for label, _ in delays)}. "
        + (f"Seed {args.seed}. " if len(seeds) == 1 else f"Seeds {seeds[0]} to {seeds[-1]}. ")
        + f"Parallel runs: {args.jobs}. dispatchlab {__version__}.",
        "Every policy plans the orders known at the start of the day with ALNS, inserts "
        "new orders by cheapest insertion and rejects those that do not fit; they differ in "
        "when ALNS re-plans. A seed sets the delays and the solver, so policies on the same "
        "scenario and seed meet the same delays on the same legs.",
    ]
    markdown = render_sim_markdown(results, title=f"Simulation: {name}", notes=notes)
    if args.out is not None:
        write_sim_csv(results, args.out / f"{name}.csv")
        (args.out / f"{name}.md").write_text(markdown, encoding="utf-8")
        print(f"Wrote {args.out / name}.csv and .md", file=sys.stderr)
    sys.stdout.write(markdown)
    return 0


def _generate(args: argparse.Namespace) -> int:
    if args.count < 1:
        raise ValueError("--count must be at least 1")
    if args.out is not None and args.count != 1:
        raise ValueError("use --out-dir to write more than one problem")
    config = CityConfig(
        n_orders=args.orders,
        n_drivers=args.drivers,
        radius_km=args.radius_km,
        dynamic_share=args.dynamic_share,
    )
    for seed in range(args.seed, args.seed + args.count):
        problem = generate_city(config, seed)
        path = args.out or args.out_dir / f"{problem.name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        problem.to_json_file(path)
        print(f"Wrote {path}", file=sys.stderr)
    return 0
