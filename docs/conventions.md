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

Times are floats. Benchmark instances such as Li & Lim use Euclidean travel times, and
rounding them would make results incomparable with published best-known solutions.

## Time windows

A `TimeWindow(start, end)` is closed on both ends and constrains when service may
begin. Arriving early means waiting until `start`; starting service after `end` is a
violation. Service time is added after service begins and may run past `end`.

## Orders

Each `Order` is a pickup and delivery pair. Both stops must be on the same route, and
the pickup must come first. `release_time` is when the dispatcher learns about the
order; it is 0 for static problems and used by the simulator for dynamic arrivals.

## Drivers and vehicles

Each driver operates exactly one vehicle, and a vehicle belongs to at most one driver.
A route starts at the driver's `start_location` at or after `shift.start` and must end
at the driver's `return_location` by `shift.end`. A `Break` must start inside its
window and lasts `duration` seconds; breaks are scheduled by the feasibility checker,
not written into routes as stops.

## Models versus solver state

The pydantic models in `dispatchlab.models` are immutable and are the exchange format
for files, the CLI and the API. Solvers convert a `Problem` into array-based internal
state for speed and convert back to a `Solution` at the end.
