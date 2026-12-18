# dispatchlab

[![CI](https://github.com/adamsclafani/dispatchlab/actions/workflows/ci.yml/badge.svg)](https://github.com/adamsclafani/dispatchlab/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)

An open-source dispatch and route-optimization engine for last-mile delivery.

dispatchlab assigns delivery orders to drivers and decides the order in which each driver
visits their stops. It solves the Pickup and Delivery Problem with Time Windows (PDPTW),
and it ships with a simulator that replays a full day of dynamically arriving orders,
delays and re-optimization.

> Status: early development. Milestone M0 (project setup and core models) is in
> progress. See the [roadmap](#roadmap) for what exists and what is coming.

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
| Distance/time matrix | Haversine baseline, optional OSRM road-network provider, on-disk caching | M1 |
| Solvers | Greedy insertion baseline, local search (2-opt, relocate, swap, cross-exchange), ALNS as the main solver, Google OR-Tools adapter as a reference | M1, M3, M4 |
| Benchmarks | Li & Lim PDPTW instances, a synthetic city-order generator, solver comparison reports | M2 |
| Simulator | Event-driven replay of a day with dynamic arrivals, delays and re-optimization | M5 |
| Interfaces | `dispatchlab solve orders.json` CLI and a FastAPI REST API | M1, M6 |
| Visualization | Route maps rendered to HTML with folium | M6 |

## Quick look at the model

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

```python
from dispatchlab.models import Problem

problem = Problem.from_json_file("example.json")
print(problem.vehicle_of("d1").capacity)
```

Times are seconds from the start of the planning horizon. Units and modeling rules are
documented in [docs/conventions.md](docs/conventions.md).

## Development

dispatchlab uses [uv](https://docs.astral.sh/uv/) and requires Python 3.12 or newer.

```bash
git clone https://github.com/adamsclafani/dispatchlab.git
cd dispatchlab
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
  cli.py         command-line entry point
tests/           pytest and hypothesis tests
benchmarks/      benchmark configurations and results
docs/            design notes and conventions
```

## Roadmap

Each milestone is tracked as a GitHub issue.

| Milestone | Timeline | Scope | Status |
| --- | --- | --- | --- |
| M0 | Week 1 | Project setup, CI, linting, type checking, core models | In progress |
| M1 | Weeks 2-3 | Feasibility checker, haversine matrix, greedy insertion solver, CLI | Planned |
| M2 | Week 4 | Li & Lim loader, synthetic generator, scoring report | Planned |
| M3 | Weeks 5-6 | Local search operators with property-based tests | Planned |
| M4 | Weeks 7-9 | ALNS solver and comparison against OR-Tools | Planned |
| M5 | Weeks 10-11 | Event-driven simulator with dynamic re-optimization | Planned |
| M6 | Weeks 12-13 | FastAPI service, route maps, Docker image | Planned |

## License

MIT. See [LICENSE](LICENSE).
