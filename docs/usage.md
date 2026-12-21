# Usage

dispatchlab can be used from the command line, as a REST API, from Python, and as a
Docker container. All of them read and write the same JSON problems and solutions,
described in the [README](../README.md#the-problem-format) and
[conventions.md](conventions.md).

- [Installation](#installation)
- [Command line](#command-line)
- [REST API](#rest-api)
- [Route maps](#route-maps)
- [Road travel times with OSRM](#road-travel-times-with-osrm)
- [Docker](#docker)

## Installation

```bash
git clone https://github.com/adamsclafani/dispatchlab.git
cd dispatchlab
uv sync                                  # core: solvers, checker, simulator, CLI
uv sync --extra api --extra viz          # also the REST API and route maps
uv sync --all-extras                     # also OR-Tools
```

With pip, the same extras are `pip install 'dispatchlab[api,viz,ortools]'`.

| Extra | Adds | Needed for |
| --- | --- | --- |
| `api` | FastAPI, uvicorn | `dispatchlab serve` and `dispatchlab.api` |
| `viz` | folium | `dispatchlab map`, `POST /map` and `dispatchlab.viz` |
| `ortools` | Google OR-Tools | the `ortools` and `ortools-vehicles` solvers |

## Command line

| Command | What it does |
| --- | --- |
| `dispatchlab solve problem.json -o solution.json` | Solve and print a per-driver timeline. Exits with 1 if the result is infeasible. |
| `dispatchlab check problem.json solution.json` | Check any solution and explain each violation. Exits with 1 if it is infeasible. |
| `dispatchlab simulate day.json --policy periodic:10m` | Replay a day with orders arriving over time; see [simulation.md](simulation.md). |
| `dispatchlab map problem.json solution.json -o routes.html` | Draw a solution on a map; see [Route maps](#route-maps). |
| `dispatchlab serve --host 127.0.0.1 --port 8000` | Run the REST API. |
| `dispatchlab generate --orders 60 --drivers 10 -o city.json` | Generate a synthetic city problem. |
| `dispatchlab bench download\|run\|simulate` | Benchmarks; see [benchmarks/](../benchmarks/README.md). |

`solve` takes `--solver` (`greedy`, `ls`, `ls-best`, `alns`, `alns-vehicles`, `ortools`,
`ortools-vehicles`), `--seed` and `--time-limit`. `solve`, `check`, `simulate` and `map`
share the travel options: `--speed-kmh` (default 25) and `--detour-factor` (default 1.3)
for lat/lon problems, `--matrix osrm` with `--osrm-url` for road travel times instead
(see [Road travel times with OSRM](#road-travel-times-with-osrm)), and `--cache-dir` to
keep matrices on disk. Every command has `--help`.

## REST API

Start the server with the command line or [Docker](#docker):

```bash
uv run dispatchlab serve            # http://127.0.0.1:8000
```

Interactive documentation is served at `/docs`, and the OpenAPI schema, generated
from the same pydantic models as the JSON files, at `/openapi.json`.

| Endpoint | Purpose |
| --- | --- |
| `GET /health` | Liveness: `{"status": "ok"}` |
| `GET /version` | Version, solvers and whether each is installed, the server's limits, whether maps and OSRM are available |
| `POST /check` | Check a solution; returns the report |
| `POST /solve` | Solve a problem; returns the solution and its report |
| `POST /jobs` | Start a solve in the background; returns 202 and the job |
| `GET /jobs/{id}` | A job's status (`queued`, `running`, `done`, `failed`) and its result |
| `POST /map` | Draw a solution; returns an HTML page |

### Solving

```bash
jq '{problem: ., solver: "alns", time_limit: 5}' examples/tiny_problem.json \
  | curl -s localhost:8000/solve -H 'content-type: application/json' -d @-
```

A solve request has the problem and, all optional, `solver` (default `alns`), `seed`,
`time_limit` in seconds, and `travel` (`speed_kmh`, `detour_factor`, or
`"matrix": "osrm"` for [road travel times](#road-travel-times-with-osrm)). The response:

```json
{
  "solver": "alns",
  "seed": 0,
  "time_limit": 5.0,
  "runtime": 5.0,
  "solution": {"routes": [{"driver_id": "d1", "stops": [...]}], "unassigned": []},
  "report": {
    "feasible": true,
    "cost": {"distance": 9379.0, "duration": 7623.2, "vehicles_used": 1, "unassigned": 0},
    "violations": [],
    "schedules": [
      {
        "driver_id": "d1",
        "start_time": 0.0,
        "end_arrival": 7623.2,
        "distance": 9379.0,
        "visits": [
          {
            "order_id": "o1", "kind": "pickup",
            "arrival": 73.4, "start": 73.4, "departure": 193.4,
            "window": {"start": 0.0, "end": 3600.0},
            "weight_kg": 12.5, "volume_m3": 0.08
          }
        ],
        "breaks": []
      }
    ]
  }
}
```

Numbers are rounded here. Times are seconds from the start of the horizon; distances
are meters. ALNS and OR-Tools search until the time limit, so they take about
`time_limit` seconds even for a small problem; greedy and local search stop as soon as
they are done. When the request has no time limit, the server's default (5 s) applies.

`POST /check` takes `{"problem": ..., "solution": ...}` and returns the report alone.
An infeasible solution is still a successful check (200), with every violation listed.

### Background jobs

Solves that need longer than `POST /solve` allows go to `POST /jobs`, which takes the
same body:

```bash
jq '{problem: ., time_limit: 120}' city.json \
  | curl -s localhost:8000/jobs -H 'content-type: application/json' -d @-
# {"id": "3f2c...", "status": "queued", "submitted_at": "...", ...}
curl -s localhost:8000/jobs/3f2c...
# {"id": "3f2c...", "status": "done", ..., "result": {...same as POST /solve...}}
```

Jobs live in the server's memory: they are lost on restart, and only the most recent
finished jobs are kept. Run a single server process.

### Errors

| Status | When |
| --- | --- |
| 422 | Invalid input, a problem larger than the server allows, a time limit above its maximum, a solver that is not installed, or `"matrix": "osrm"` on a server without OSRM |
| 413 | Request body larger than the server allows |
| 429 | Too many background jobs queued or running |
| 504 | `POST /solve` did not finish within the server's timeout |
| 501 | `POST /map` on a server without the `viz` extra |
| 502 | The OSRM server could not build the travel matrix (unreachable, refused, or no route between two locations) |

A 422 lists every problem with its location in the request, using the messages of the
model validation:

```json
{
  "detail": [
    {
      "loc": ["body", "problem", "orders", 0, "pickup_window"],
      "msg": "Value error, time window ends (50.0) before it starts (100.0)",
      "type": "value_error"
    }
  ]
}
```

Other errors have a message in `detail`, such as
`"the solve did not finish within 60 s; submit long solves to POST /jobs"`.

### Limits

The server reads its limits from environment variables. `GET /version` reports the
values in effect.

| Variable | Default | Meaning |
| --- | --- | --- |
| `DISPATCHLAB_MAX_BODY_BYTES` | 10485760 | Largest request body (413 above) |
| `DISPATCHLAB_MAX_ORDERS` | 2000 | Most orders in a problem |
| `DISPATCHLAB_MAX_DRIVERS` | 500 | Most drivers in a problem |
| `DISPATCHLAB_DEFAULT_TIME_LIMIT` | 5 | Solver time limit when a request has none |
| `DISPATCHLAB_MAX_TIME_LIMIT` | 30 | Largest time limit `POST /solve` accepts |
| `DISPATCHLAB_SOLVE_TIMEOUT` | 60 | `POST /solve` answers 504 after this many seconds |
| `DISPATCHLAB_SOLVE_WORKERS` | 2 | Synchronous solves that run at the same time |
| `DISPATCHLAB_MAX_JOB_TIME_LIMIT` | 600 | Largest time limit `POST /jobs` accepts |
| `DISPATCHLAB_JOB_WORKERS` | 1 | Background jobs that run at the same time |
| `DISPATCHLAB_MAX_ACTIVE_JOBS` | 32 | Queued plus running jobs (429 above) |
| `DISPATCHLAB_KEEP_FINISHED_JOBS` | 100 | Finished jobs kept for `GET /jobs/{id}` |
| `DISPATCHLAB_OSRM_URL` | unset | OSRM server for road geometry on maps and `"matrix": "osrm"` |

Solves run in threads, which Python cannot stop. When `POST /solve` times out, the
client gets its 504 on time, but the solve itself goes on until its time limit; the
time limit cap is what bounds it.

### From Python

```python
from fastapi.testclient import TestClient
from dispatchlab.api import Settings, create_app

app = create_app(Settings(max_orders=500))
```

`create_app()` without settings reads the environment.

## Route maps

```bash
uv run dispatchlab solve examples/tiny_problem.json -o solution.json
uv run dispatchlab map examples/tiny_problem.json solution.json -o routes.html
```

Each route has its own color and layer, which can be switched on and off. Stops are
numbered in visiting order, filled for pickups and outlined for deliveries; depots are
squares. Clicking a stop shows the planned arrival and service start, the time window
and the load on board, and any violation at that stop. Unassigned orders are gray, with
a dashed line from pickup to delivery. A box in the corner sums up the solution.
[docs/maps/tiny-routes.html](maps/tiny-routes.html) is the map of the tiny example;
download it and open it in a browser.

The map works for any solution, including infeasible ones and the stops served in a
simulation (`dispatchlab simulate ... --solution served.json`). The problem argument can
be a scenario file.

Problems with x/y coordinates are drawn on a blank plane. Lat/lon problems use
OpenStreetMap's Humanitarian tiles by default, since the main OpenStreetMap tile servers
refuse pages opened from a file; `--tiles` takes another folium tile name or a URL
template such as `https://tiles.example.com/{z}/{x}/{y}.png`.

### Road geometry with OSRM

Without OSRM, routes are drawn as straight lines between stops. With
`--osrm-url http://localhost:5000` (or `DISPATCHLAB_OSRM_URL`), each route is drawn along
the roads, from one request to OSRM's route service per route. A route OSRM cannot
answer for is drawn straight, and the command says how many there were. Only the lines
change: the distances and times in the popups come from the travel matrix, which is
straight-line unless `--matrix osrm` is given too.

From Python:

```python
from dispatchlab.instance import Instance
from dispatchlab.viz import route_map
from dispatchlab.viz.osrm import OsrmGeometry

instance = Instance.build(problem)
route_map(instance, solution, geometry=OsrmGeometry("http://localhost:5000")).save("routes.html")
```

`POST /map` takes `{"problem": ..., "solution": ...}` and returns the same page; it uses
the server's `DISPATCHLAB_OSRM_URL`.

### Replaying a simulated day

```bash
uv run dispatchlab map --log day.jsonl day.json -o replay.html
```

draws the day a simulation log records (`dispatchlab simulate ... --log day.jsonl`)
with a time slider: drivers move along their legs and stop for their breaks, with the
path they have driven and the plan ahead, and orders' stops change as they are
released, planned, served, rejected or missed. Give the scenario or problem the log
was simulated on. Replays draw straight lines between stops and take `--tiles` but not
road geometry, and `POST /map` draws solutions only. See "Replay" in
[simulation.md](simulation.md); [docs/maps/city-replay.html](maps/city-replay.html) is an
example.

From Python:

```python
from dispatchlab.sim import Scenario, read_log
from dispatchlab.viz import replay_map

problem = Scenario.from_json_file("day.json").problem
replay_map(problem, read_log("day.jsonl")).save("replay.html")
```

## Road travel times with OSRM

By default, lat/lon problems use straight-line distance times a detour factor, at a
constant speed. With an [OSRM](https://project-osrm.org) server, distances and driving
times come from the road network instead, from OSRM's table service.

### A local OSRM server

OSRM needs road data prepared once for the region you work in, for example for
Noord-Holland (which has the examples' Amsterdam locations) from Geofabrik:

```bash
mkdir osrm-data
curl -L -o osrm-data/region.osm.pbf \
  https://download.geofabrik.de/europe/netherlands/noord-holland-latest.osm.pbf
osrm="docker run --rm -v $PWD/osrm-data:/data ghcr.io/project-osrm/osrm-backend:v26.11.0-debian"
$osrm osrm-extract -p /opt/car.lua /data/region.osm.pbf
$osrm osrm-partition /data/region.osrm
$osrm osrm-customize /data/region.osrm
```

Then run the server on port 5000:

```bash
docker run --rm -p 5000:5000 -v $PWD/osrm-data:/data \
  ghcr.io/project-osrm/osrm-backend:v26.11.0-debian \
  osrm-routed --algorithm mld /data/region.osrm
```

[Docker Compose](#docker-compose-and-osrm) can run it next to the API instead.

### Using it

```bash
uv run dispatchlab solve examples/tiny_problem.json \
  --matrix osrm --osrm-url http://localhost:5000 --cache-dir .matrix-cache -o solution.json
```

`--matrix osrm` works with `solve`, `check`, `simulate` and `map`, and `--osrm-url` can
come from `DISPATCHLAB_OSRM_URL`. `--speed-kmh` and `--detour-factor` do not apply: speeds
come from the OSRM profile (`car.lua` above), without traffic. `--osrm-profile` (default
`driving`) is the profile name in request URLs; a plain `osrm-routed` answers with the
profile its data was prepared with, whatever the name.

- Matrices are requested in blocks of 100 sources by 100 destinations, the default
  `--max-table-size` of `osrm-routed`. A problem with 200 orders and 10 drivers (420
  locations) takes 25 requests. With a larger `--max-table-size` on the server, pass
  a matching `chunk_size` to `OsrmProvider` from Python.
- OSRM snaps each location to the nearest road. When it finds no route between two
  locations, usually because one snapped to a road cut off from the rest of the network
  or lies outside the prepared region, the command stops with an error naming them:
  solvers need every travel time.
- `--cache-dir` keys matrices on the server URL, profile and coordinates. It cannot see
  the server's road data, so clear the cache after preparing new data.
- Problems with x/y coordinates cannot use OSRM.

From Python:

```python
from pathlib import Path

from dispatchlab.instance import Instance
from dispatchlab.matrix import CachedProvider, OsrmProvider

provider = CachedProvider(OsrmProvider("http://localhost:5000"), Path(".matrix-cache"))
instance = Instance.build(problem, provider)
```

In the API, `"travel": {"matrix": "osrm"}` in a `POST /solve`, `/jobs`, `/check` or `/map`
request uses the server's `DISPATCHLAB_OSRM_URL`. A server without one answers 422, and
an OSRM failure is answered with 502.

## Docker

```bash
docker build -t dispatchlab .
docker run --rm -p 8000:8000 dispatchlab
```

The image has the `api` and `viz` extras, runs as a non-root user, and has a
healthcheck on `/health`. Configure it with the `DISPATCHLAB_*` variables above, for
example `docker run -e DISPATCHLAB_MAX_TIME_LIMIT=60 ...`. To include OR-Tools:

```bash
docker build -t dispatchlab --build-arg EXTRAS="--extra api --extra viz --extra ortools" .
```

`scripts/docker-smoke-test.sh dispatchlab` checks a built image the way CI does: it
waits for the container to be healthy, checks that it does not run as root, and solves
the tiny example over HTTP.

### Docker Compose and OSRM

```bash
docker compose up --build
```

starts the API on port 8000. The compose file also has an OSRM service, in the `osrm`
profile. After preparing road data in `osrm-data/` as in
[A local OSRM server](#a-local-osrm-server), start both, pointing the API at OSRM:

```bash
DISPATCHLAB_OSRM_URL=http://osrm:5000 docker compose --profile osrm up --build
```

`GET /version` then reports `"osrm": true`, `POST /map` draws routes along the roads,
and requests with `"travel": {"matrix": "osrm"}` use road travel times. OSRM is also
reachable from the host at `http://localhost:5000`, for `--osrm-url` on the command
line.
