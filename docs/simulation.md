# Simulation and dynamic re-optimization

`dispatchlab.sim` replays a day in which orders become known over time and travel takes
longer or shorter than planned, and measures how well a re-optimization policy copes.

```bash
uv run dispatchlab generate --orders 60 --drivers 10 --dynamic-share 0.5 -o day.json
uv run dispatchlab simulate day.json --policy periodic:10m --seed 7 \
    --spread 0.2 --incident-rate 0.05 --log day.jsonl
```

```
Scenario: city-60o-10d-s1 (60 orders, 10 drivers), policy periodic:10m, seed 7
Delivered 60 of 60 orders (0 rejected, 0 missed), 58 on time (96.7%)
Lateness: 5.8 min in total, 4.0 min at worst; late breaks: 0; overtime: 0 s
Distance: 430.0 km
Decisions: 81 (48 with ALNS), 26.2 s deciding, 1.41 s at most
```

The same scenario, policy and seed always give the same log.

## Scenarios

A scenario is a problem plus a delay model:

```json
{
  "problem": { "orders": [...], "vehicles": [...], "drivers": [...] },
  "delays": { "spread": 0.2, "incident_rate": 0.05, "incident_minutes": [10, 30] }
}
```

A plain problem file works too and has no delays. An order's `release_time` is when the
dispatcher learns about it; `dispatchlab generate --dynamic-share 0.5` releases half the
orders during the day, up to two hours before their pickup window opens.

Delays: a leg's actual travel time is its planned time times a log-normal factor with
mean 1 and log standard deviation `spread`. With probability `incident_rate` an incident
adds a uniform 10 to 30 minutes. The draws for a leg depend only on the seed and the
leg's two endpoints, never on when or in which order legs are driven, so every policy
run with the same seed meets the same delay on the same leg (common random numbers).
That makes policy comparisons paired rather than noisy.

## How a day runs

An event queue holds order releases, periodic ticks and driver events (depart, arrive,
start of service, end of service, break). At equal times, releases come first, then
ticks, then drivers.

Drivers follow the same rules as the scheduler (`dispatchlab.feasibility.schedule`), so
a plan that is feasible on paper runs exactly as scheduled when there are no delays:

- A driver leaves a stop as soon as service ends and waits at the next stop if it is
  early ("drive first").
- Breaks follow the problem's break policy, decided with planned travel times, since
  the driver cannot know the delay on the next leg. Under the flexible policy (the
  default), each time a driver sets off it places its remaining breaks on the rest of
  its plan as the scheduler would, from where and when it is, and takes the ones on the
  leg ahead. A break starts as early as it can on its leg: before setting off if its
  window is open, otherwise on the way (the driver pulls over, and the leg is split
  around the break) or at the next stop, before service, if the driver gets there
  first. If delays leave no placement that keeps the plan on time, a break goes on the
  leg ahead only when postponing it would make it late. The engine and the scheduler
  share the placement code (`dispatchlab.feasibility.breaks`). Under the earliest
  policy, both use `break_start`.
- A driver whose plan runs out drives to its end depot. If it gets new work later it
  starts from there, and breaks it could have taken in full while idle, one after
  another, count as taken.

A dispatcher decides which orders to accept and the remaining plan of each driver. It
is called when orders are released (all orders released at the same moment together)
and on periodic ticks. Decisions take no simulated time. The engine refuses a decision
that breaks a commitment:

- The stop a driver is driving to, waiting at or serving is fixed, and so is a break it
  has started or is waiting for. Under the flexible policy, so are the breaks placed on
  the leg it is driving.
- A stop that has been served never appears in a plan again.
- An order that has been picked up stays with its driver until it is delivered.
- An accepted order is never left out of every plan.

## Re-optimization

### The residual problem

Each decision turns the open work into an ordinary `Problem`, so every solver works on
it unchanged (`dispatchlab.sim.residual`):

- Each driver starts where it is next free (after its committed stop or break) at the
  time it expects to be free, using planned travel times for the leg it is driving.
  Its shift and the breaks it still owes carry over. A break window that has opened
  is moved to open at the new start, and an overdue one to start then. Under the
  earliest policy a driver with orders on board takes an open break before the
  residual route starts, as the engine would; under the flexible policy it may still
  go on any leg.
- An order on board becomes a stand-in pickup at the driver's start, due exactly at
  its start time, with no service time, and pinned to that driver with the new
  `Order.driver_id` field. Pinning is enforced in the shared feasibility code, so
  greedy, local search, ALNS and OR-Tools all respect it without changes.
- A driver already out on the road gets an anchor: a pinned order of zero size at its
  start. Solvers count an empty route as free, which is right for a driver still at its
  depot, but a driver on the road has to drive home whatever it is given. Without the
  anchor, re-planning could take a driver's last orders away for a saving that did not
  exist; a property test found a case where this made re-planning drive 200 m further
  than the plan it replaced.
- Orders not picked up yet keep their own data. With nothing done yet, the residual
  problem is the original problem, which is why a day with every order known at the
  start reproduces the offline solve exactly.

Delays can make the current plan late. Its orders are accepted, so they must still be
served: deadlines, shift ends and break windows that the current plan misses are
relaxed to what it achieves. The solver may then improve the plan but never make an
accepted stop later than it already is.

### Policies

Every decision starts with cheapest insertion of the new orders into the current plan,
leaving everything else in place. The policy then decides when ALNS re-plans the
whole residual problem, warm-started from that plan:

| Policy | ALNS runs |
| --- | --- |
| `insert` | Never after the first decision |
| `arrival` | Whenever orders are released |
| `periodic:10m` | Every 10 minutes |
| `periodic:10m,arrival` | Both |

The first decision of the day always runs ALNS, so every policy starts from the same
plan for the orders known in the morning. An order that does not fit is rejected at
once, or with `--wait` kept for a later try and counted as missed if it never fits.
An ALNS result that leaves out an order accepted earlier is discarded: ALNS's
objective only counts unassigned orders, so it could trade an accepted order for a
new one.

The budget is `--iterations` (300 by default) per ALNS run. A time limit is available
but makes runs depend on the machine. Each run uses its own seed, derived from the
simulation seed and the number of runs so far.

## Output

The event log is JSON Lines, one event per line, in time order:

```json
{"t": 0.0, "event": "release", "order": "o003"}
{"t": 0.0, "event": "plan", "trigger": "release", "solver": "alns", "iterations": 300, "orders": 27, "relaxed": 0, "waiting": 0, "routes": {"d01": ["o004 pickup", ...], ...}}
{"t": 0.0, "event": "accept", "order": "o004", "driver": "d01"}
{"t": 900.0, "event": "depart", "driver": "d01", "order": "o004", "stop": "pickup", "distance": 7256.095240100736}
{"t": 1884.0129579519248, "event": "arrive", "driver": "d01", "order": "o004", "stop": "pickup"}
{"t": 1884.0129579519248, "event": "start", "driver": "d01", "order": "o004", "stop": "pickup", "late": 0.0}
{"t": 1996.0129579519248, "event": "complete", "driver": "d01", "order": "o004", "stop": "pickup"}
```

Other events are `complete`, `break`, `rest`, `reject` and `missed`; arriving at the
end depot records the overtime. A `break` gives where the driver takes it (`at`: `stop`
before setting off, `road` partway through a drive, or `arrival` at the stop it drove
to), since when it has been stopped for it (`since`, before `t` if it waited for the
window to open), when it ends and how late it started. A break on arrival at the end
depot comes before the `arrive` event, which records check-in after the break. Each `plan` event lists every driver's
remaining stops after its committed one, so a day can be replayed or drawn.

Metrics are computed from the log alone (`dispatchlab.sim.compute_metrics`): delivered,
rejected and missed orders; on-time rate (delivered orders whose pickup and delivery
both started inside their windows); total and maximum lateness; late breaks; overtime;
distance. Wall-clock decision times are the only numbers that vary between runs, so
they are reported with the metrics but kept out of the log.

## Replay

A day can be replayed on a map from its log (needs the `viz` extra):

```bash
uv run dispatchlab generate --orders 24 --drivers 4 --dynamic-share 0.5 --seed 3 -o day.json
uv run dispatchlab simulate day.json --policy periodic:30m --seed 1 \
    --spread 0.2 --incident-rate 0.05 --log day.jsonl
uv run dispatchlab map --log day.jsonl day.json -o replay.html
```

[maps/city-replay.html](maps/city-replay.html) is the page these commands write. A time
slider runs over the day, with a tick at each decision; play runs the day in 20 s to 10
minutes, and the step buttons jump from decision to decision. At each moment the map
shows:

- Each driver where it is, the path it has driven (solid) and its plan ahead (dashed):
  through the stop it is committed to, the stops of the latest plan it has not left
  for yet, and its end depot.
- Each order's pickup (filled) and delivery (outlined): hidden until the order is
  released, gray until it is planned, then in the color of the driver whose plan it is
  in, large while it is the driver's next stop, small once served, and red and dashed
  once rejected or missed.
- A panel with the clock, the last decision (its trigger, solver, and the orders it
  accepted and rejected), order counts and what each driver is doing.

`#t=<seconds>` at the end of the address opens the page at that time.

Positions come from the log alone (`dispatchlab.sim.build_replay`). A driver drives in a
straight line at constant speed over each leg; its driving time is the time from
`depart` to `arrive` without the breaks it took on the road, and it stands still where
it pulled over. A break after `arrive`, or before `depart` under the earliest policy,
keeps it at the stop. At the end depot, the `arrive` event records check-in after the
breaks taken there, so the driver is at the depot from the first one's `since`. Logs from before break events had `at` and `since` replay
too, except that a driver who waited at the end depot for a break seems to drive until
the break starts.

The positions in between are the replay's: the dispatcher does not know them (see
Limitations). Replays draw straight lines between stops; they do not follow roads,
which would take an OSRM request for every planned leg of every decision.

## Testing

- Determinism: the same scenario, policy and seed give the same log, on a city day with
  delays and in a property test over random days and every policy.
- Without delays, a fixed plan runs at exactly the scheduler's arrival, service and
  break times (property test).
- Offline equivalence: with every order released at t = 0 and no delays, the simulated
  day is the offline ALNS solve, stop for stop and second for second, on random
  instances and on a 20-order city problem.
- Re-planning at every tick without delays never needs a relaxation and is never late;
  periodic re-planning never drives further than the offline plan.
- Invariants checked from the log alone (`tests/test_sim_invariants.py`): each driver
  is in one place at a time and never leaves a committed stop; completed and committed
  stops never reappear in a plan; a picked-up order stays in its driver's plan and is
  delivered by that driver. Corrupted logs show that the checks do fail.
- Every order ends exactly once: delivered, rejected or missed.
- Replay (`tests/test_sim_replay.py`): on random days and a city day with a break in the
  middle of a drive, each leg in the replay takes the delay model's travel time at
  constant speed, drivers are at each stop when they serve it, and the replayed plans
  match the plan events, shrinking by one stop at each departure. Hand-built days place
  drivers around each kind of break.

## Results

[benchmarks/results/city-60-dynamic-policies.md](../benchmarks/results/city-60-dynamic-policies.md)
compares five policies on the ten 60-order, 10-driver city scenarios from M2
(`dispatchlab generate --dynamic-share 0.5`, seeds 1 to 10), where 29.5 of 60 orders on
average are released during the day. Each scenario ran with seeds 0 to 2, once without
delays and once with spread 0.2 and a 5% incident rate, with 300 ALNS iterations per
run: 300 simulated days in all. Breaks are placed flexibly (the default since #16).
Means per day:

| Policy | On time (delays) | Lateness (delays) | Distance (no delays) | vs insert | ALNS runs | Decision time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `insert` | 79.3% | 252 min | 456.2 km | - | 1 | 2.0 s |
| `periodic:30m` | 84.8% | 129 min | 387.9 km | -14.9% | 16 | 19 s |
| `periodic:10m` | 82.3% | 165 min | 375.6 km | -17.5% | 48 | 56 s |
| `arrival` | 83.8% | 147 min | 365.6 km | -19.7% | 31 | 51 s |
| `periodic:10m,arrival` | 81.8% | 158 min | 363.3 km | -20.2% | 78 | 107 s |

What the numbers say:

- Re-planning pays for itself in distance. Every policy that runs ALNS during the day
  is shorter than inserting new orders into the morning plan, on all 30 days of each
  setting, by 15% to 20% on average. More re-planning gives shorter days, with
  diminishing returns.
- Without delays nothing is late under any policy: insertion and re-planning keep
  every window, as the tests require.
- With delays, re-planning also reduces lateness, but less reliably than distance.
  `periodic:30m` has less total lateness than `insert` on 20 of 30 days (123 minutes
  less on average) and more on 10; `periodic:10m` on 18 (87 minutes less on average).
  Lateness from delays varies a lot from day to day: under `insert` it ranges from 1
  minute to 15 hours, median 3.1 hours.
- Among the re-planning policies no ranking by lateness holds from day to day.
  `periodic:30m` has the least on average, and less than `periodic:10m` on 20 of 30
  days, but periodic and arrival-triggered re-planning each win on about half of the
  days. With earliest breaks (before #16), `periodic:10m` had the least lateness and
  beat `arrival` on 19 of 30 days; differences of this size are within the day-to-day
  spread. Arrival-triggered runs give the shortest routes.
- `periodic:30m` gets most of the distance benefit for a third of the computing of
  `periodic:10m`.
- With delays, a break started after its window closed on 2 to 6 of the 30 days per
  policy (none with earliest breaks). Flexible placement can put a break late in its
  window, where a delay can push it past the end; the earliest policy takes it as soon
  as possible, at the cost of routes that fit less.
- No order was rejected: with 10 drivers for 60 orders, every order fit. Rejection and
  the `--wait` option are tested, but these scenarios do not exercise them.

Decision times are wall clock with 6 runs in parallel; the slowest single decision
took 4.3 s. They are longer than with earliest breaks (107 s instead of 84 s per day
for `periodic:10m,arrival`) because checking moves with flexible breaks costs more.

## Limitations

- The objective is distance. Re-planning does not try to keep slack for delays, and
  the plans it makes are tight, which is why lateness under delays remains high
  for every policy. Penalizing lateness, or planning with padded travel times, is the
  obvious next step.
- The dispatcher learns about a delay only when the driver arrives; it plans with
  planned travel times throughout. Drivers report no position while driving.
- Drive-first departures commit a driver early: one that leaves for a stop whose window
  opens in an hour is committed to it for that hour. Waiting at the current stop until
  the latest safe departure would leave more room for new orders.
- Incident lengths are given in minutes; for planar benchmarks, whose time unit is not
  seconds, they should be scaled.
