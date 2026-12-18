# dispatchlab

[![CI](https://github.com/adamsclafani/dispatchlab/actions/workflows/ci.yml/badge.svg)](https://github.com/adamsclafani/dispatchlab/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)

An open-source dispatch and route-optimization engine for last-mile delivery.

dispatchlab assigns delivery orders to drivers and decides the order in which each driver
visits their stops. It solves the Pickup and Delivery Problem with Time Windows (PDPTW),
and it ships with a simulator that replays a full day of dynamically arriving orders,
delays and re-optimization.

> Status: early development. The core models, feasibility checker, travel matrices,
> greedy and local search solvers, CLI and benchmark tooling work today. See the [roadmap](#roadmap) for
> what is coming.

## What it handles

A solution is feasible only if it respects all of the following:

- Pickup before delivery, in the same vehicle
- Pickup and drop-off time windows
- Vehicle capacity in two dimensions (weight and volume)
- Driver shifts, start and end depots, and mandatory breaks
- Service time at every stop

## Components

| Component | Description | Milestone |
| --- | --- | --- |
| Core models | `Order`, `Driver`, `Vehicle`, `Stop`, `Route`, `Solution`, `Problem` as validated, immutable pydantic models | M0 |
| Feasibility checker | Validates a solution and explains every violation in plain language | M1 |
| Distance/time matrix | Haversine and planar Euclidean providers, on-disk caching; OSRM road-network provider planned (#9) | M1, M2 |
| Solvers | Greedy insertion baseline, local search (pair relocate, pair swap, 2-opt, cross-exchange, stop relocate), ALNS as the main solver, Google OR-Tools adapter as a reference | M1, M3, M4 |
| Benchmarks | Li & Lim PDPTW loader and downloads, a synthetic city generator, solver comparison reports | M2 |
| Simulator | Event-driven replay of a day with dynamic arrivals, delays and re-optimization | M5 |
| Interfaces | `dispatchlab solve orders.json` CLI and a FastAPI REST API | M1, M6 |
| Visualization | Route maps rendered to HTML with folium | M6 |

## Quick start

```bash
git clone https://github.com/adamsclafani/dispatchlab.git
cd dispatchlab
uv sync

uv run dispatchlab solve examples/tiny_problem.json -o solution.json
uv run dispatchlab check examples/tiny_problem.json solution.json
```

`solve` prints a per-driver timeline:

```
Problem: tiny (3 orders, 2 drivers)
Solver: greedy
Assigned 3 of 3 orders using 1 vehicle, 9.4 km, 2.1 h on the road

d1 (van-1): 6 stops, 9.4 km, 00:00-02:07
    #  arrive  start   stop                  window         load
    1  00:01   00:01   o1 pickup             00:00-01:00    12.5 kg
    2  00:06   00:15   o2 pickup             00:15-01:30    15.5 kg
    3  00:20   01:00   o2 delivery           01:00-03:00    12.5 kg
    ...
Unassigned: none
Feasible: yes
```

`check` validates any solution, including ones produced by other tools, and explains
each problem it finds, for example
`[time_window] d2: starts o3 delivery at 02:42, 12.0 min after the window closes at 02:30`.
It exits with status 1 when the solution is infeasible.

Travel times default to straight-line distance times a detour factor of 1.3 at
25 km/h; see `dispatchlab solve --help` for the options.

`--solver` picks the solver: `greedy` (cheapest insertion), `ls` (greedy followed by
first-improvement local search) or `ls-best` (best-improvement local search).

## Benchmarks

dispatchlab reads the Li & Lim PDPTW benchmark and generates realistic synthetic city
instances. All 56 published best known solutions for the 100-task set pass the
feasibility checker with exactly their published scores.

```bash
uv run dispatchlab bench download li-lim-100
uv run dispatchlab bench run benchmarks/instances/li-lim-100 --out benchmarks/results
uv run dispatchlab generate --orders 60 --drivers 10 --seed 1 -o city.json
```

Current results are in [benchmarks/](benchmarks/README.md). On the Li & Lim 100-task
set, local search shortens greedy's routes by 31.8% on average, bringing the mean gap to
the best known distances from +71.7% to +12.8%, and needs 488 vehicles where greedy uses
592 and the best known solutions 402. All 56 instances take 11.5 s in total. How the
moves are checked quickly and tested is described in
[docs/local-search.md](docs/local-search.md).

## The problem format

Problems are plain JSON validated by pydantic. A minimal instance with one order, one
vehicle and one driver:

```json
{
  "name": "example",
  "orders": [
    {
      "id": "o1",
      "pickup": {"lat": 52.3702, "lon": 4.8952},
      "delivery": {"lat": 52.3584, "lon": 4.8810},
      "pickup_window": {"start": 0, "end": 3600},
      "delivery_window": {"start": 1800, "end": 7200},
      "pickup_service_time": 120,
      "delivery_service_time": 180,
      "load": {"weight_kg": 12.5, "volume_m3": 0.08}
    }
  ],
  "vehicles": [{"id": "van-1", "capacity": {"weight_kg": 600, "volume_m3": 4.0}}],
  "drivers": [
    {
      "id": "d1",
      "vehicle_id": "van-1",
      "start_location": {"lat": 52.3667, "lon": 4.8945},
      "shift": {"start": 0, "end": 28800},
      "breaks": [{"window": {"start": 12600, "end": 16200}, "duration": 1800}]
    }
  ]
}
```

From Python:

```python
from dispatchlab.feasibility import check_solution
from dispatchlab.instance import Instance
from dispatchlab.models import Problem
from dispatchlab.solvers import LocalSearch

problem = Problem.from_json_file("examples/tiny_problem.json")
instance = Instance.build(problem)  # haversine travel matrix by default
solution = LocalSearch(mode="first", time_limit=10).solve(instance)
report = check_solution(instance, solution)
print(report.is_feasible, report.cost)
```

Times are seconds from the start of the planning horizon. Locations can also be planar
`{"x": ..., "y": ...}` points, as in academic benchmarks. Units and modeling rules are
documented in [docs/conventions.md](docs/conventions.md).

## Development

dispatchlab uses [uv](https://docs.astral.sh/uv/) and requires Python 3.12 or newer.

```bash
uv sync                      # create .venv and install dependencies
uv run pytest                # tests, including hypothesis property tests
uv run ruff check .          # lint
uv run ruff format .         # format
uv run mypy                  # strict type checking
```

CI runs lint, formatting, mypy and the test suite on Python 3.12 and 3.13 for every
push to `main` and every pull request.

### Project layout

```
src/dispatchlab/
  models/        core domain models
  feasibility/   solution validation and violation reports
  matrix/        distance and travel-time providers
  solvers/       greedy, local search, ALNS, OR-Tools adapter
  sim/           event-driven dynamic simulator
  bench/         instance loaders, generators, reports
  api/           FastAPI service
  instance.py    integer node indexing used by solvers
  cli.py         command-line entry point
examples/        sample problems
tests/           pytest and hypothesis tests
benchmarks/      benchmark configurations and results
docs/            design notes and conventions
```

## Roadmap

Each milestone is tracked as a GitHub issue.

| Milestone | Timeline | Scope | Status |
| --- | --- | --- | --- |
| M0 | Week 1 | Project setup, CI, linting, type checking, core models | Done |
| M1 | Weeks 2-3 | Feasibility checker, haversine matrix, greedy insertion solver, CLI | Done |
| M2 | Week 4 | Li & Lim loader, synthetic generator, scoring report | Done |
| M3 | Weeks 5-6 | Local search operators with property-based tests | Done |
| M4 | Weeks 7-9 | ALNS solver and comparison against OR-Tools | Planned |
| M5 | Weeks 10-11 | Event-driven simulator with dynamic re-optimization | Planned |
| M6 | Weeks 12-13 | FastAPI service, route maps, Docker image | Planned |

## License

MIT. See [LICENSE](LICENSE).
