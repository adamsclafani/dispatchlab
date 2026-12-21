# Modeling conventions

These rules apply to every module so that solvers, the simulator and the API agree on
what a number means.

## Units

| Quantity | Unit | Notes |
| --- | --- | --- |
| Time | seconds | Relative to the start of the planning horizon, t = 0 |
| Duration | seconds | Service times, break lengths, travel times |
| Distance | meters | Matrices store meters; reports may show km |
| Weight | kilograms | `Load.weight_kg` |
| Volume | cubic meters | `Load.volume_m3` |
| Coordinates | WGS84 decimal degrees | `Location(lat, lon)` |
| Planar coordinates | instance-defined | `PlanarLocation(x, y)`, for benchmarks |

Times are floats. Benchmark instances such as Li & Lim use Euclidean travel times, and
rounding them would make results incomparable with published best-known solutions.

## Two kinds of coordinates

Real-world problems use `Location(lat, lon)`. Academic benchmarks such as Li & Lim
place stops on a plane with x/y coordinates and Euclidean distances, so a problem may
use `PlanarLocation(x, y)` instead. In JSON the keys decide the kind: `{"lat", "lon"}`
or `{"x", "y"}`.

A problem must use one kind throughout. `Instance.build` picks the matching matrix
provider: haversine for lat/lon, Euclidean with travel time equal to distance for x/y.
Distances and times in planar problems are in the instance's own units.

This was chosen over a problem-level coordinate flag because the location type alone
says how to read the numbers, and latitude range checks stay strict for real-world
data.

## Time windows

A `TimeWindow(start, end)` is closed on both ends and constrains when service may
begin. Arriving early means waiting until `start`; starting service after `end` is a
violation. Service time is added after service begins and may run past `end`.

## Orders

Each `Order` is a pickup and delivery pair. Both stops must be on the same route, and
the pickup must come first. `release_time` is when the dispatcher learns about the
order; it is 0 for static problems and used by the simulator for dynamic arrivals.

An order with a `driver_id` may only be served by that driver. The simulator uses this
for orders already on board when it re-plans; it is also useful for orders that need a
particular vehicle. Every solver respects it because the check lives in the shared
feasibility code, and the checker reports a `wrong_driver` violation otherwise.

## Drivers and vehicles

Each driver operates exactly one vehicle, and a vehicle belongs to at most one driver.
A route starts at the driver's `start_location` at `shift.start` and must end at the
driver's `return_location` by `shift.end`. A `Break` must start inside its window and
lasts `duration` seconds. Breaks are not written into routes as stops; the scheduler
places them. A driver's breaks are taken in order of window start (ties in the order
given), so each must be able to start inside its window after the ones before it, each
of those starting no earlier than its own window start; otherwise the problem is
rejected, since every route of that driver would miss a break.

## Schedule rules

The same scheduler (`dispatchlab.feasibility.schedule`) is used by the feasibility
checker and by every solver, so they always agree on what is feasible.

- Arriving early at a stop means waiting until it is ready. A pickup is ready at the
  later of its window start and the order's release time.
- The driver leaves each stop as soon as service ends.
- Breaks are taken in order of window start. Where they go depends on the problem's
  `break_policy` (see below).
- Times in messages and reports are shown as `HH:MM` since the horizon start.

## Break policies

`Problem.break_policy` is `"flexible"` (the default) or `"earliest"`. The two agree for
drivers without breaks, so Li & Lim results do not depend on it.

Flexible: a break may go anywhere on a leg between two points of the route, the depots
included. It can start at the point the driver leaves, partway through the drive (the
driver pulls over), or while the driver waits at the next stop before service. Within
its leg it starts as early as it can: when the driver leaves, or when its window opens
if that is later. The driver drives whenever it is not on a break, so it is ready for
service at the next stop at the later of the end of its breaks and its departure plus
travel time plus break time. Starting a break earlier on the same leg never makes
anything later, so the only choice is which leg each break goes on.

- A route is feasible if some choice of legs keeps every stop, every break and the
  shift end on time.
- Breaks still pending at the end depot are allowed only if they can still be taken
  after the return, one after another, each starting inside its window. Otherwise a
  driver could put off every break until the shift is over.
- The schedule reported for a feasible route is the one that gets the driver back
  earliest. Ties go to the choice that takes breaks on the earliest legs.
- For an infeasible route, the schedule follows the choice that gets furthest along the
  route. From the first point that no choice reaches on time, a break goes on a leg
  only if postponing it past the leg's end would make it, or a break behind it, start
  too late. Violations are reported from that point.

The scheduler finds the choice with labels: for each point of the route and each
number of breaks taken, the earliest time service there can end. Drivers have few
breaks, so this costs little more than a plain simulation.
(`dispatchlab.feasibility.breaks` has the details.) This matches how OR-Tools models
breaks, so OR-Tools routes pass the checker unchanged. OR-Tools would take breaks in any
order, so the adapter tells it to take them in order of window start too (#29).

Earliest: breaks are taken at the current stop or depot, before departing. A break is
taken as soon as its window is open. If the window is not open yet, the driver waits
for it only when postponing the break to the next stop would make it start too late,
or would make a break behind it, which waits too, start too late. Otherwise the break
is postponed. With valid problems, breaks are never missed. Breaks still pending when
the driver reaches the end depot are not required. This was the only policy before
flexible placement and is kept for comparison and to reproduce older results.

In `RouteSchedule.breaks` (and in exported schedules) a break's position is the number
of stops served before it: 0 means on the leg from the start depot.

## Node numbering

Solvers use integer nodes (see `dispatchlab.instance`). With `D` drivers and `N`
orders: nodes `0..D-1` are start depots, `D..2D-1` end depots, and order `k` has its
pickup at `2D + 2k` and its delivery at `2D + 2k + 1`. The travel matrix uses the same
numbering.

## Cost

`Cost` reports total distance and total route duration (from shift start to return,
including waiting and breaks) over the drivers that have at least one stop, the number
of vehicles used, and the number of unassigned orders. Greedy insertion (M1) and local
search (M3) minimize total distance; richer objectives come with ALNS in M4.

## Models versus solver state

The pydantic models in `dispatchlab.models` are immutable and are the exchange format
for files, the CLI and the API. Solvers convert a `Problem` into array-based internal
state for speed and convert back to a `Solution` at the end.
