# Changelog

All notable changes to dispatchlab are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- OSRM road-network travel matrix (#9): `OsrmProvider` builds distances and driving
  times from an OSRM server's table service, in blocks that fit the server's table
  limit, and works with the matrix cache. Pairs without a route are a clear error. Use
  it with `--matrix osrm --osrm-url ...` on `solve`, `check`, `simulate` and `map`, or
  `"travel": {"matrix": "osrm"}` in API requests on a server with `DISPATCHLAB_OSRM_URL`
  (422 without one, 502 when OSRM fails). This lifts the 0.1.0 limitation that travel
  times came only from straight-line distances. It uses the standard library's HTTP
  client, so no new dependency or extra is needed.
- `--osrm-profile` for the profile name in OSRM request URLs.
- Fleet-minimization stage for `alns-vehicles` (#14), as in Ropke and Pisinger (2006):
  it removes the route with the fewest stops, caps the fleet at the vehicles left and
  searches until the removed orders fit again, retrying with another route after a
  failure. It gets up to half of the time or iteration budget (`fleet_share`,
  `fleet_patience`); `ALNS.last_stats.fleet` reports what it did. On Li & Lim 100 with
  30 s and 3 seeds, `alns-vehicles` now needs 403.7 vehicles instead of 407 (best known:
  402), no instance uses more vehicles, and the mean distance gap goes from +0.8% to
  +1.0%. Repairs take a vehicle cap (`Context.max_vehicles`).
- Optional reheats for `alns-vehicles` (#15): `reheat_after=n` restarts the
  temperature schedule from the best solution after n iterations without a new best,
  cooling within those n iterations, and `reheat_on_vehicle=True` restarts it whenever
  the best solution saves a vehicle. `ALNS.last_stats.reheats` records each one. Both
  are off by default, so results are unchanged: on Li & Lim 100 with 30 s and 3 seeds
  the best setting from tuning did not narrow the seed spread (1.2% of the best known
  distance against 1.0%), and the reheat after a saved vehicle cost lr207 a vehicle
  with one seed. See "Reheating" in docs/alns.md.
- Flexible break placement (#16): a break may go anywhere on a leg (at the stop the
  driver leaves, partway through the drive, or while waiting at the next stop) where it
  keeps the route feasible. The scheduler chooses the legs exactly and reports the
  schedule that returns earliest; breaks pending at the end depot are allowed only
  while their windows are still open. The incremental evaluator checks splices in
  constant time with breaks pending, and the simulator follows the placement, pulling
  over on the way when a break starts during a drive. OR-Tools routes now pass the
  checker unchanged: on the city instances the adapter no longer drops any orders
  (3 to 9 of 60 per instance before).
- `Problem.break_policy`: `"flexible"` (the default) or `"earliest"`, the policy of
  0.1.0, kept for comparison.
- Replay maps of simulated days (#19): `dispatchlab map --log day.jsonl scenario.json
  -o replay.html` draws a simulation log with a time slider (ticks at each decision,
  play, step from decision to decision). Drivers move along their legs and stop where
  they take their breaks, on the road or at a stop; their driven paths and remaining
  plans are drawn, and the orders' stops show when they are released, planned, served,
  rejected or missed. A panel gives the clock, the last decision, order counts and what
  each driver is doing. `#t=<seconds>` opens the page at a given time. From Python:
  `dispatchlab.viz.replay_map`, built on `dispatchlab.sim.build_replay`, which needs
  no extra. Replays draw straight lines between stops.
  [docs/maps/city-replay.html](docs/maps/city-replay.html) is an example.
- `break` events in simulation logs give where the break is taken (`at`: `stop`,
  `road` or `arrival`) and since when the driver has been stopped for it (`since`), so
  a replay can place the driver; logs without them still replay.

### Changed

- Breaks are placed flexibly by default (#16). Problems without breaks, including all
  Li & Lim instances, are unaffected. On the city instances (30 s, 3 seeds) greedy
  needs 51 vehicles instead of 55, `alns-vehicles` 39.3 instead of 40.7 and
  `ortools-vehicles` 41 instead of 52. Checking moves for drivers with breaks costs
  more: ALNS runs about 1.3 times slower per iteration there. In simulated days with
  delays, a break started late on 2 to 6 of 30 days per policy, where none did before:
  a break placed late in its window has less room for delays. Set
  `"break_policy": "earliest"` for the old behavior.

- `--osrm-url` is now a travel-matrix option of `solve`, `check`, `simulate` and `map`,
  not only `map`.
- `map` takes scenario files as well as plain problem files, and its solution argument
  is optional when `--log` is given (#19).
- Problems are rejected when a driver's breaks cannot be taken one after another, in
  order of window start, each inside its window (#21). Every route of such a driver
  missed a break.
- The earliest-break lookahead also checks the breaks queued behind the next one: a
  break is only postponed to the next stop if the breaks after it can still start in
  their windows there (#21). Drivers with at most one break, and so all benchmark
  results, are unchanged.

### Fixed

- OR-Tools could drop an order under the flexible break policy when a driver's break
  windows overlapped (#29): it took the breaks in whichever order fit, while
  dispatchlab takes them in order of window start, so the checker rejected its route.
  OR-Tools now takes breaks in dispatchlab's order. On the city instances, where each
  driver has one break, results are unchanged.
- The simulator could run a plan that the checker rejected with `break_missed` when a
  driver's break windows overlapped (#21): the checker replays a route from the shift
  start, and starting earlier could make the old lookahead postpone a break that a
  later one then had to follow too late. Idle drivers also counted overlapping breaks
  as taken at the same time.

## [0.1.0] - 2026-12-19

The first release: a pickup and delivery solver with time windows, capacities, shifts
and breaks, a simulator for dynamic days, and a command line, REST API, route maps and
Docker image to use them.

### Added

- Core models (M0, #1): orders, vehicles, drivers, breaks, problems and solutions as
  immutable, validated pydantic models, readable from and written to JSON. Locations are
  lat/lon or planar x/y.
- Feasibility checker (M1, #2): validates any solution and explains every violation
  (precedence, time windows, weight and volume capacity, shift ends, breaks, pinned
  drivers, and structural errors) in plain language. One shared route scheduler is used
  by the checker and every solver, so they never disagree.
- Travel matrices (M1, M2): haversine with a detour factor and average speed, planar
  Euclidean, and on-disk caching.
- Solvers: greedy cheapest insertion (M1, #2); local search with pair relocate, pair
  swap, 2-opt, cross-exchange and stop relocate, checked incrementally (M3, #4); ALNS as
  the main solver, minimizing distance or vehicles first (M4, #5); a Google OR-Tools
  adapter as a reference (M4, `ortools` extra).
- Benchmarks (M2, #3): Li & Lim PDPTW loader and downloads, a synthetic city generator,
  and solver comparison reports. All 56 published best known solutions for the 100-task
  set pass the checker with their published scores. With 30 s per instance, ALNS matches
  the best known vehicle count on 51 of 56 instances.
- Simulator (M5, #6): event-driven replay of a day with orders released over time,
  seeded travel-time delays and incidents, and re-optimization policies (`insert`,
  `arrival`, `periodic:<duration>`), with a JSON Lines event log, metrics and invariant
  checks. Re-planning drives 15% to 21% less than insertion alone on simulated days.
- Command line: `solve`, `check`, `simulate`, `generate`, `bench download`, `bench run`
  and `bench simulate` (M1 to M5), and `map` and `serve` (M6, #7).
- REST API (M6, #7, `api` extra): `POST /solve`, `POST /check`, background jobs with
  `POST /jobs` and `GET /jobs/{id}`, `POST /map`, `GET /health` and `GET /version`.
  Request size, problem size and time limits are set by environment variables; invalid
  input gets 422 responses with the model validation messages and their locations; the
  OpenAPI schema is generated from the models.
- Route maps (M6, #7, `viz` extra): interactive folium maps with one color and layer
  per route, numbered stops, depots and unassigned orders, and popups with planned
  arrival, time window, load and violations. Routes follow the roads when an OSRM server
  is given.
- Docker (M6, #7): a multi-stage image built with uv, running as a non-root user with a
  healthcheck; a compose file with an optional OSRM service; a CI job that builds the
  image and smoke-tests it over HTTP.
- Documentation: usage of the CLI, API, maps and Docker (`docs/usage.md`), modeling
  conventions, and design notes on local search, ALNS and the simulator.

### Known limitations

- Travel times come from straight-line distances; an OSRM road-network matrix is
  planned (#9). OSRM is used only to draw routes.
- ALNS has no separate fleet-minimization stage (#14) and no reheating after a vehicle
  is saved (#15).
- Breaks follow an earliest-break policy; flexible breaks are planned (#16).
- The simulator's objective is distance only, without slack for later orders.
- API jobs live in memory, and solves that time out keep running until their time limit.

[Unreleased]: https://github.com/adamsclafani/dispatchlab/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/adamsclafani/dispatchlab/releases/tag/v0.1.0
