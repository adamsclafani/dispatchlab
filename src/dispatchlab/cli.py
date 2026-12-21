"""Command-line interface: ``solve``, ``check``, ``simulate``, ``map``, ``serve`` and the
benchmark commands."""

import argparse
import json
import os
import sys
from collections import defaultdict
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TextIO

from pydantic import ValidationError

from dispatchlab import __version__
from dispatchlab.bench.cli import add_bench_commands
from dispatchlab.feasibility import BreakVisit, FeasibilityReport, RouteSchedule, check_solution
from dispatchlab.feasibility.violations import clock, duration
from dispatchlab.instance import Instance
from dispatchlab.matrix import (
    CachedProvider,
    EuclideanProvider,
    HaversineProvider,
    MatrixProvider,
    OsrmProvider,
)
from dispatchlab.models import Problem, Solution
from dispatchlab.sim import DelayModel, Policy, Scenario, SimulationResult, read_log, simulate
from dispatchlab.solvers import SOLVERS, get_solver
from dispatchlab.solvers.ortools import MissingDependencyError

EXIT_OK = 0
EXIT_INFEASIBLE = 1
EXIT_USAGE = 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dispatchlab",
        description="Dispatch and route optimization for last-mile delivery.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")

    matrix = argparse.ArgumentParser(add_help=False)
    group = matrix.add_argument_group(
        "travel matrix",
        "Lat/lon problems use straight-line distances with the speed and detour below, "
        "or road distances and times from an OSRM server with --matrix osrm. Problems "
        "with x/y coordinates use Euclidean distance with travel time equal to distance.",
    )
    group.add_argument(
        "--matrix",
        choices=["haversine", "osrm"],
        default="haversine",
        help="where travel distances and times come from (default: %(default)s)",
    )
    group.add_argument(
        "--speed-kmh", type=float, default=25.0, help="average speed (default: %(default)s)"
    )
    group.add_argument(
        "--detour-factor",
        type=float,
        default=1.3,
        help="road distance / straight-line distance (default: %(default)s)",
    )
    group.add_argument(
        "--osrm-url",
        default=os.environ.get("DISPATCHLAB_OSRM_URL") or None,
        help="OSRM server, e.g. http://localhost:5000 (default: $DISPATCHLAB_OSRM_URL); "
        "used by --matrix osrm, and by map to draw routes along the roads",
    )
    group.add_argument(
        "--osrm-profile",
        default="driving",
        help="OSRM profile in request URLs (default: %(default)s)",
    )
    group.add_argument("--cache-dir", type=Path, help="cache matrices in this directory")

    solve = commands.add_parser(
        "solve",
        parents=[matrix],
        help="solve a problem",
        description="Solve a problem and write the solution as JSON.",
    )
    solve.add_argument("problem", type=Path, help="problem JSON file")
    solve.add_argument(
        "--solver", choices=sorted(SOLVERS), default="greedy", help="(default: %(default)s)"
    )
    solve.add_argument("--seed", type=int, default=0, help="random seed (default: %(default)s)")
    solve.add_argument("--time-limit", type=float, help="time limit in seconds")
    solve.add_argument(
        "-o",
        "--out",
        type=Path,
        help="write the solution here; without it, the solution JSON goes to stdout "
        "and the summary to stderr",
    )

    check = commands.add_parser(
        "check",
        parents=[matrix],
        help="validate a solution",
        description="Check a solution against its problem. Exits with 1 if it is infeasible.",
    )
    check.add_argument("problem", type=Path, help="problem JSON file")
    check.add_argument("solution", type=Path, help="solution JSON file")

    sim = commands.add_parser(
        "simulate",
        parents=[matrix],
        help="replay a day with orders arriving over time",
        description="Simulate a day: orders arrive at their release times, travel times "
        "vary, and the policy decides when to re-optimize. Same scenario, policy and seed "
        "give the same log.",
    )
    sim.add_argument("scenario", type=Path, help="scenario JSON file, or a plain problem file")
    sim.add_argument(
        "--policy",
        default="periodic:10m",
        help="insert, arrival, periodic:<duration> or a combination such as "
        "periodic:10m,arrival (default: %(default)s)",
    )
    sim.add_argument("--seed", type=int, default=0, help="delays and solver (default: 0)")
    sim.add_argument(
        "--iterations", type=int, default=300, help="ALNS iterations per run (default: 300)"
    )
    sim.add_argument(
        "--time-limit", type=float, help="ALNS seconds per run; makes runs machine-dependent"
    )
    sim.add_argument(
        "--wait", action="store_true", help="keep orders that do not fit for a later try"
    )
    delays = sim.add_argument_group("delays", "Override the scenario's delay model.")
    delays.add_argument("--spread", type=float, help="log-normal spread of travel times")
    delays.add_argument("--incident-rate", type=float, help="incident probability per leg")
    sim.add_argument("--log", type=Path, help="write the event log here (JSON Lines)")
    sim.add_argument("--metrics", type=Path, help="write the metrics here (JSON)")
    sim.add_argument("--solution", type=Path, help="write the stops served here (JSON)")

    fmap = commands.add_parser(
        "map",
        parents=[matrix],
        help="draw routes or a simulated day on a map",
        description="Draw a solution as an interactive HTML map (needs the viz extra). "
        "Works for the stops served in a simulation too (simulate --solution). With "
        "--osrm-url, routes follow the roads; without it, they are straight lines. With "
        "--log instead of a solution, draw a replay of a simulated day (simulate --log) "
        "with a time slider; replays use straight lines.",
    )
    fmap.add_argument("problem", type=Path, help="problem or scenario JSON file")
    fmap.add_argument("solution", type=Path, nargs="?", help="solution JSON file")
    fmap.add_argument(
        "--log", type=Path, help="simulation event log (JSON Lines) to replay instead"
    )
    fmap.add_argument("-o", "--out", type=Path, required=True, help="HTML file to write")
    fmap.add_argument(
        "--tiles",
        help="background tiles: a folium tile name or a URL template with {z}/{x}/{y}",
    )

    serve = commands.add_parser(
        "serve",
        help="run the REST API",
        description="Run the REST API (needs the api extra). Limits are read from "
        "DISPATCHLAB_* environment variables; see docs/usage.md.",
    )
    serve.add_argument(
        "--host", default="127.0.0.1", help="address to listen on (default: %(default)s)"
    )
    serve.add_argument("--port", type=int, default=8000, help="(default: %(default)s)")

    solve.set_defaults(handler=_solve)
    check.set_defaults(handler=_check)
    sim.set_defaults(handler=_simulate)
    fmap.set_defaults(handler=_map)
    serve.set_defaults(handler=_serve)
    add_bench_commands(commands)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return EXIT_OK
    try:
        handler: Callable[[argparse.Namespace], int] = args.handler
        return handler(args)
    except (OSError, ValidationError, ValueError, MissingDependencyError) as exc:
        print(f"dispatchlab: error: {exc}", file=sys.stderr)
        return EXIT_USAGE


def _provider(args: argparse.Namespace, problem: Problem) -> MatrixProvider:
    """Haversine or OSRM for lat/lon problems; Euclidean (time = distance) for x/y."""
    provider: MatrixProvider
    if args.matrix == "osrm":
        if problem.is_planar:
            raise ValueError("--matrix osrm needs lat/lon locations; this problem uses x/y")
        if not args.osrm_url:
            raise ValueError("--matrix osrm needs --osrm-url or DISPATCHLAB_OSRM_URL")
        provider = OsrmProvider(args.osrm_url, profile=args.osrm_profile)
    elif problem.is_planar:
        provider = EuclideanProvider()
    else:
        provider = HaversineProvider(args.speed_kmh, args.detour_factor)
    if args.cache_dir is not None:
        provider = CachedProvider(provider, args.cache_dir)
    return provider


def _solve(args: argparse.Namespace) -> int:
    problem = Problem.from_json_file(args.problem)
    instance = Instance.build(problem, _provider(args, problem))
    solver = get_solver(args.solver)
    solution = solver.solve(instance, seed=args.seed, time_limit=args.time_limit)
    report = check_solution(instance, solution)

    payload = solution.model_dump_json(indent=2) + "\n"
    if args.out is not None:
        args.out.write_text(payload, encoding="utf-8")
        out = sys.stdout
    else:
        sys.stdout.write(payload)
        out = sys.stderr
    print_report(instance, solution, report, out, title=f"Solver: {solver.name}")
    if args.out is not None:
        print(f"Solution written to {args.out}", file=out)
    return EXIT_OK if report.is_feasible else EXIT_INFEASIBLE


def _check(args: argparse.Namespace) -> int:
    problem = Problem.from_json_file(args.problem)
    solution = Solution.model_validate_json(args.solution.read_bytes())
    instance = Instance.build(problem, _provider(args, problem))
    report = check_solution(instance, solution)
    print_report(instance, solution, report, sys.stdout, title=f"Solution: {args.solution}")
    return EXIT_OK if report.is_feasible else EXIT_INFEASIBLE


def _simulate(args: argparse.Namespace) -> int:
    scenario = Scenario.from_json_file(args.scenario)
    overrides = {
        key: value
        for key, value in (("spread", args.spread), ("incident_rate", args.incident_rate))
        if value is not None
    }
    if overrides:
        delays = DelayModel.model_validate({**scenario.delays.model_dump(), **overrides})
        scenario = scenario.model_copy(update={"delays": delays})
    policy = Policy.parse(
        args.policy, iterations=args.iterations, time_limit=args.time_limit, reject=not args.wait
    )
    result = simulate(scenario, policy, seed=args.seed, provider=_provider(args, scenario.problem))
    print_simulation(scenario, policy, args.seed, result, sys.stdout)
    if args.log is not None:
        result.write_log(args.log)
        print(f"Log written to {args.log}")
    if args.metrics is not None:
        args.metrics.write_text(json.dumps(result.metrics.as_dict(), indent=2) + "\n")
        print(f"Metrics written to {args.metrics}")
    if args.solution is not None:
        args.solution.write_text(result.executed.model_dump_json(indent=2) + "\n")
        print(f"Stops served written to {args.solution}")
    return EXIT_OK


def _map(args: argparse.Namespace) -> int:
    try:
        from dispatchlab.viz import maps, replay  # noqa: PLC0415
        from dispatchlab.viz.osrm import OsrmGeometry  # noqa: PLC0415
    except ImportError as exc:
        raise MissingDependencyError(
            f"map needs the optional dependencies: pip install 'dispatchlab[viz]' ({exc})"
        ) from exc
    if (args.solution is None) == (args.log is None):
        raise ValueError("map needs either a solution file or --log, not both")
    problem = Scenario.from_json_file(args.problem).problem
    if args.log is not None:
        fmap = replay.replay_map(problem, read_log(args.log), tiles=args.tiles or maps.TILES)
        fmap.save(str(args.out))
        print(f"Replay written to {args.out}")
        return EXIT_OK
    solution = Solution.model_validate_json(args.solution.read_bytes())
    instance = Instance.build(problem, _provider(args, problem))
    geometry = OsrmGeometry(args.osrm_url, profile=args.osrm_profile) if args.osrm_url else None
    fmap = maps.route_map(instance, solution, geometry=geometry, tiles=args.tiles or maps.TILES)
    fmap.save(str(args.out))
    print(f"Map written to {args.out}")
    if geometry is not None and geometry.failures:
        print(
            f"OSRM could not route {geometry.failures} route(s); they are drawn as straight lines",
            file=sys.stderr,
        )
    return EXIT_OK


def _serve(args: argparse.Namespace) -> int:
    try:
        import uvicorn  # noqa: PLC0415

        from dispatchlab.api import Settings, create_app  # noqa: PLC0415
    except ImportError as exc:
        raise MissingDependencyError(
            f"serve needs the optional dependencies: pip install 'dispatchlab[api]' ({exc})"
        ) from exc
    # One process: background jobs live in its memory.
    uvicorn.run(create_app(Settings.from_env()), host=args.host, port=args.port)
    return EXIT_OK


def print_simulation(
    scenario: Scenario, policy: Policy, seed: int, result: SimulationResult, out: TextIO
) -> None:
    problem, m = scenario.problem, result.metrics
    planar = problem.is_planar
    print(
        f"Scenario: {problem.name} ({len(problem.orders)} orders, "
        f"{len(problem.drivers)} drivers), policy {policy.name}, seed {seed}",
        file=out,
    )
    print(
        f"Delivered {m.delivered} of {m.orders} orders ({m.rejected} rejected, "
        f"{m.missed} missed), {m.on_time} on time ({100 * m.on_time_rate:.1f}%)",
        file=out,
    )
    print(
        f"Lateness: {_amount(m.total_lateness, planar)} in total, "
        f"{_amount(m.max_lateness, planar)} at worst; late breaks: {m.late_breaks}; "
        f"overtime: {_amount(m.overtime, planar)}",
        file=out,
    )
    distance = f"{m.distance:.1f}" if planar else f"{m.distance / 1000:.1f} km"
    print(f"Distance: {distance}", file=out)
    print(
        f"Decisions: {m.decisions} ({m.solver_runs} with ALNS), {m.runtime_total:.1f} s "
        f"deciding, {m.runtime_max:.2f} s at most",
        file=out,
    )


def _amount(seconds: float, planar: bool) -> str:
    return f"{seconds:.1f}" if planar else duration(seconds)


def print_report(
    instance: Instance,
    solution: Solution,
    report: FeasibilityReport,
    out: TextIO,
    *,
    title: str,
) -> None:
    problem = instance.problem
    cost = report.cost
    n_orders = len(problem.orders)
    assigned = len(solution.assigned_order_ids() & instance.nodes.order_pos.keys())
    print(f"Problem: {problem.name} ({n_orders} orders, {len(problem.drivers)} drivers)", file=out)
    print(title, file=out)
    print(
        f"Assigned {assigned} of {n_orders} orders using {_plural(cost.vehicles_used, 'vehicle')}, "
        f"{cost.distance / 1000:.1f} km, {duration(cost.duration)} on the road",
        file=out,
    )
    for driver_id, schedule in report.schedules.items():
        print(file=out)
        _print_route(instance, driver_id, schedule, out)
    print(file=out)
    print(f"Unassigned: {', '.join(solution.unassigned) or 'none'}", file=out)
    if report.is_feasible:
        print("Feasible: yes", file=out)
        return
    print(f"Feasible: no ({len(report.violations)} violations)", file=out)
    for v in report.violations:
        print(f"  [{v.kind.value}] {v.message}", file=out)


def _plural(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def _print_route(instance: Instance, driver_id: str, schedule: RouteSchedule, out: TextIO) -> None:
    idx = instance.nodes
    drv = idx.problem.driver(driver_id)
    print(
        f"{driver_id} ({drv.vehicle_id}): {len(schedule.visits)} stops, "
        f"{schedule.distance / 1000:.1f} km, {clock(schedule.start_time)}"
        f"-{clock(schedule.end_arrival)}",
        file=out,
    )
    print(f"  {'#':>3}  {'arrive':6}  {'start':6}  {'stop':<22}{'window':<13}  load", file=out)
    breaks: dict[int, list[BreakVisit]] = defaultdict(list)
    for brk in schedule.breaks:
        breaks[brk.position].append(brk)
    for k, visit in enumerate(schedule.visits):
        _print_breaks(breaks[k], out)
        window = f"{clock(idx.ready[visit.node])}-{clock(idx.due[visit.node])}"
        print(
            f"  {k + 1:>3}  {clock(visit.arrival):6}  {clock(visit.start):6}  "
            f"{idx.describe(visit.node):<22}{window:<13}  {visit.weight:g} kg",
            file=out,
        )
    _print_breaks(breaks[len(schedule.visits)], out)


def _print_breaks(breaks: list[BreakVisit], out: TextIO) -> None:
    for brk in breaks:
        print(
            f"  {'':>3}  {'':6}  {clock(brk.start):6}  break ({duration(brk.end - brk.start)})",
            file=out,
        )


if __name__ == "__main__":
    raise SystemExit(main())
