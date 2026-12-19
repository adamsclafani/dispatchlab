# ALNS and the OR-Tools comparison

ALNS (`dispatchlab.solvers.alns`, solver names `alns` and `alns-vehicles`) is
dispatchlab's main solver. It follows Ropke and Pisinger (2006): each iteration removes
some orders from the current solution, puts them back, and keeps the result by
simulated annealing. Google OR-Tools (`dispatchlab.solvers.ortools`, solver names
`ortools` and `ortools-vehicles`) is wrapped as a reference. This note covers the design
choices, how the parameters were tuned, and how both compare with local search and
greedy insertion.

## Objective

Every solution is scored as

```
cost = distance + vehicle_cost * vehicles + unassigned_penalty * unassigned
```

The weights are lexicographic. With `B = (2N + D) * max_distance + 1`, where N is the
number of orders, D the number of drivers and `max_distance` the longest arc, no
solution can be `B` long. So:

- `unassigned_penalty = (D + 2) * B`: one more assigned order outweighs any change in
  vehicles and distance.
- `alns` sets `vehicle_cost = 0` and minimizes distance.
- `alns-vehicles` sets `vehicle_cost = B`: fewer vehicles first, then distance, the
  ranking Li & Lim results use.

An unassigned order is a large penalty rather than infeasible, so destroy and repair
never have to produce a complete solution. In practice every order fits on Li & Lim,
and all but one (which fits no route at all) on the city instances.

## Destroy operators

Each iteration removes q orders, drawn uniformly between 4 and
`min(100, 0.4 * N)` (`removal=(4, 0.4, 100)`).

| Name | Removes |
| --- | --- |
| `random` | q orders chosen uniformly |
| `worst` | Orders whose removal saves the most distance, chosen with a bias `y^p`, p = 3, over the sorted list, so the choice is not always the same |
| `shaw` | Related orders: a random seed order, then orders close to it in pickup and delivery location, service start time and size (weights 9, 3, 2), chosen with `y^p`, p = 6 |
| `route` | Every order on one random route, a direct attempt to save a vehicle |

`worst` computes each order's saving from the cached route, without re-simulating it.

## Repair operators

| Name | Inserts |
| --- | --- |
| `greedy` | Repeatedly the order whose cheapest feasible insertion is cheapest |
| `regret2`, `regret3` | Repeatedly the order with the largest regret: the gap between its best insertion and its k-th best insertion, over different routes |
| `+noise` variants | The same, with each insertion cost perturbed by up to ±2.5% of the longest arc |

Orders with fewer than k feasible routes go first, fewest options first, since they are
the likeliest to end up unassigned. A new route counts as one option per group of
identical drivers (same start, return, shift, breaks and capacity), so a fleet of 25
identical vehicles does not look like 25 different places to put an order.

The repair keeps each order's best insertion per route in a table. After an insertion
only the changed route is recomputed, plus the next spare empty route of the same group
when an empty one was used. Insertions are found with the M3 insertion walk, which now
also prunes on distance: a pickup position is skipped when even the cheapest delivery
after it cannot beat the best insertion found so far. That made 150 ALNS iterations
on lr204 about 5 times faster (10.8 s to 2.2 s), with exactly the same solutions.

## Search

- Operators are drawn by roulette wheel. Every 100 iterations (a segment), each weight
  moves 10% of the way toward the operator's average score in that segment: 33 for a
  new best, 9 for an improvement, 13 for an accepted worse solution. The last two
  count only for solutions not seen before, using a hash of the routes. A weight never
  falls below 0.01, so every operator keeps being tried.
- Simulated annealing accepts a solution `delta` worse with probability
  `exp(-delta / T)`. T starts where a solution 5% longer than the initial one is
  accepted half the time.
- The temperature falls geometrically to 1% of its start over the first 2000
  iterations, then stays there. It falls per iteration, not per second, so a run is
  deterministic for a fixed seed. Under a time limit only the stopping point depends on
  the machine.
- Each new best solution is polished by M3 local search. Under the hierarchical
  objective local search may not open new routes, since it minimizes distance only.
- A run stops at a time limit, an iteration limit or a number of iterations without a
  new best, whichever comes first.

`ALNS.last_stats` reports what a run did: iterations, the stopping reason, every new
best with its time, a trace per segment (current and best cost, temperature), and per
operator its uses, new bests, improvements, acceptances and final weight.

## Tuning

Parameters were tuned on 12 instances of the Li & Lim 200-task set (two from each of
lc1, lc2, lr1, lr2, lrc1, lrc2), which is disjoint from the 100-task set reported below.
Each configuration ran with 2 seeds and a 30 s limit, 6 runs at a time on 8 cores, and
was scored by its mean distance gap to the shortest solution any configuration found.

| Configuration | Vehicles (12 instances) | Distance gap |
| --- | ---: | ---: |
| Cooling over 2000 iterations (chosen) | 141.0 | +0.31% |
| Cooling over 1000 iterations | 142.0 | +0.36% |
| Cooling over 1000, segments of 50 iterations | 142.0 | +0.48% |
| Cooling over 1000, removing at most 30% of the orders | 142.5 | +0.48% |
| Start temperature for 2% worse instead of 5% | 143.5 | +0.63% |
| Cooling over 500 iterations | 141.5 | +0.67% |
| Cooling over 1000 to 0.1% instead of 1% | 140.0 | +0.75% |
| Cooling over 5000 iterations | 143.0 | +0.87% |
| Cooling over 20000 iterations | 144.0 | +0.94% |
| Start temperature for 10% worse | 143.5 | +0.95% |
| Cooling over 5000, no local search on new bests | 143.0 | +1.30% |
| Cooling over 1000, removing at most 15% and 30 orders | 140.0 | +1.54% |

The schedule matters most. In 30 s ALNS runs about 400 to 2000 iterations on these
instances, so a long cooling horizon spends the whole run hot and never settles; a
horizon of 1000 to 2000 iterations cools within the run and then keeps searching near
the best solution. Local search on new bests helps, and smaller removals trade
distance for vehicles. Running the 1000-iteration configuration twice gave the same
numbers, so timing noise under a time limit is small next to these differences; seed
noise is not, and differences below about 0.2% should not be read as real.

## OR-Tools adapter

The routing model uses dispatchlab's node numbering, one vehicle per driver, distance
as arc cost, a time dimension with windows, shifts and fixed-duration breaks, weight
and volume capacity dimensions, pickup and delivery pairs, and a disjunction per stop
so orders can be dropped at a penalty. `ortools-vehicles` adds a fixed cost per used
vehicle. The search is parallel cheapest insertion followed by guided local search.

OR-Tools works in integers. Times and distances are scaled by 1000 and rounded
conservatively: durations, loads and window starts up, window ends and capacities
down. Each quantity is then off by less than 0.001 of its unit, which is safe but may
reject a route that fits with less slack than that. Arc costs round to nearest; they
only steer the search, and the reported distance is recomputed in double precision.

Every OR-Tools solution is re-simulated with dispatchlab's scheduler. Without breaks
the two models agree. With breaks they do not: OR-Tools may start a break anywhere in
its window, while dispatchlab takes it as soon as the window opens
([conventions](conventions.md)). Such a route drops the order at its first violation
until it passes, and dropped orders are put back by cheapest insertion.

## Testing

- Hypothesis property tests on small random instances with windows, loads, shifts and
  breaks: ALNS solutions, under both objectives, always pass the M1 checker, never
  assign fewer orders or cost more than greedy, and report consistent statistics.
- Every repair operator, after any destroy, gives a solution that passes the checker;
  the regret choice rule, the shared empty route for identical drivers and the
  lexicographic weights are tested directly.
- The same seed gives the same solution and the same statistics.
- OR-Tools solutions pass the checker on random instances. These tests skip when the
  `ortools` extra is not installed; CI runs them in a separate job with it.

## Results

Every solver had the same 30 s limit per instance. Greedy and local search stop at a
local optimum well before that; ALNS and OR-Tools use the whole limit. ALNS ran with
seeds 0, 1 and 2; OR-Tools takes no seed and ran once. Runs went 6 at a time on an AMD
Ryzen 7 5700U (8 cores). Full reports:
[li-lim-100-alns](../benchmarks/results/li-lim-100-alns.md),
[city-60-alns](../benchmarks/results/city-60-alns.md).

### Li & Lim, 100 tasks (56 instances)

| Solver | Vehicles (BKS 402) | Same vehicles as BKS | At BKS, per seed | Mean distance gap | Distance vs greedy |
| --- | ---: | ---: | ---: | ---: | ---: |
| greedy | 592 | 2 | 2 | +71.7% | - |
| ls | 488 | 9 | 7 | +12.8% | -31.8% |
| alns | 416.3 | 41.7 | 39 to 42 | -0.2% (-0.3% to -0.1%) | -39.0% |
| alns-vehicles | 407 | 51 | 46 | +0.8% (+0.4% to +1.1%) | -38.4% |
| ortools | 448 | 24 | 15 | +4.4% | -36.3% |
| ortools-vehicles | 431 | 33 | 15 | +5.7% | -35.6% |

"At BKS" counts instances matching both the best known vehicles and distance (within
0.01). Ranges are over seeds. Every run of every solver passes the checker.

- `alns-vehicles` matches the best known solution exactly on 46 of 56 instances with
  every seed, and on 48 with at least one. It needs 5 vehicles more than the best known
  solutions in all, against 29 for `ortools-vehicles` and 86 for local search.
- `alns` minimizes distance only. It is 0.2% shorter than the best known solutions on
  average because it uses 14 more vehicles; where its vehicle count matches, its
  routes are 0.2% longer.
- OR-Tools with guided local search does well on the clustered lc instances (3
  vehicles over the best known in all, as many as `alns`) but trails on the random and
  mixed ones: 23 and 20 extra vehicles on lr and lrc, against 5.7 and 5.7 for `alns`.
- No ALNS run is worse than local search by vehicles then distance. They tie on 7 to 9
  easy instances where local search already finds the best known solution or close to
  it; everywhere else ALNS is better.

### City, 60 orders (10 instances)

| Solver | Vehicles | Unassigned | Distance vs greedy |
| --- | ---: | ---: | ---: |
| greedy | 55 | 1 | - |
| ls | 54 | 1 | -15.5% |
| alns | 49.3 | 1 | -26.4% |
| alns-vehicles | 41 | 1 | -25.7% |
| ortools | 55 | 1 | -16.3% |
| ortools-vehicles | 52 | 1 | -14.2% |

One order of instance s10 fits no route for any solver. On city instances
`alns-vehicles` saves 8 vehicles over `alns` at little cost in distance (25.7% below
greedy instead of 26.4%), since drivers have room to spare. The OR-Tools numbers are biased against it: with breaks the two models
disagree (see above), and 3 to 9 of the 60 orders per instance failed dispatchlab's
check and had to be reinserted by cheapest insertion.

## Where ALNS is weaker

- Fleet minimization. `alns-vehicles` never reaches the best known vehicle count on
  lr110, lr202, lr211 and lrc202, and misses it with one seed on lc109, lr104 and lr112.
  The hierarchical objective makes every intermediate state with an unassigned order
  worse than any complete one, so the search cannot pass through the partial solutions
  that removing a route needs. Ropke and Pisinger use a separate first stage that
  removes a whole route and searches until its orders fit into the remaining ones;
  that is the obvious next step.
- Distance after a vehicle is saved. Once `alns-vehicles` removes a vehicle late in the
  run, the temperature is already low and the distance rarely recovers: on lrc203 two
  seeds end at 3 vehicles with distance 26% and 25% above the best known solution,
  while the third seed matches it. Its seed spread (1.7% of the best known distance on
  average, 31% at worst) is much wider than for `alns` (0.4%, 9%). Reheating when the
  vehicle count drops would likely help.
- Speed. ALNS is pure Python and runs about 2000 to 7700 iterations in 30 s on the
  100-task instances measured, and 400 to 2000 on the 200-task ones. Local search gives
  a +12.8% answer in 0.25 s per instance; for a quick plan it is the better choice.
- OR-Tools is not beaten everywhere. On lr205 it finds the best known solution while
  `alns` ends one vehicle over with seed 0. And OR-Tools ran with default settings: a
  tuned first solution strategy or a vehicle-minimizing setup would close some of the
  gap.
- Under a time limit, results depend on the machine: the schedule is per iteration, but
  where the run stops is not. Runs with an iteration limit are exactly reproducible.
