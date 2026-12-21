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
- Under the hierarchical objective the search can reheat: go back to the best
  solution and restart the temperature where a 5% longer solution is accepted half
  the time. `reheat_after=n` reheats the distance stage after n iterations without a
  new best or reheat, cooling to 1% over the next n iterations so the search settles
  before the next reheat; `reheat_on_vehicle=True` reheats whenever the best solution
  saves a vehicle. Both are off by default: neither gave a reliable gain (see
  [Reheating](#reheating)).
- Each new best solution is polished by M3 local search. Under the hierarchical
  objective local search may not open new routes, since it minimizes distance only.
- A run stops at a time limit, an iteration limit or a number of iterations without a
  new best, whichever comes first.

`ALNS.last_stats` reports what a run did: iterations, the stopping reason, every new
best with its time, a trace per segment (current and best cost, temperature), per
operator its uses, new bests, improvements, acceptances and final weight, and for
`alns-vehicles` what the fleet stage did and every reheat with its iteration, reason
and temperature.

## Fleet-minimization stage

Under the hierarchical objective, a solution with an unassigned order is worse than
any complete one, so the search above cannot pass through the partial solutions that
getting rid of a route needs: it only saves a vehicle when one destroy and repair
happen to empty a route in a single step. `alns-vehicles` therefore starts with a
separate stage, as in Ropke and Pisinger (2006):

1. Remove the route with the fewest stops (ties broken at random) and cap the fleet at
   the vehicles left: repairs may not open a route beyond the cap.
2. Run the usual iterations on that partial solution until the unassigned orders are
   back to where they were before the removal (zero on Li & Lim; an order that fits
   no route stays unassigned). The objective is unchanged, so an attempt prefers
   fewer unassigned orders, then fewer vehicles, then less distance.
3. On success, polish the result with local search, keep it as the best solution and
   go back to step 1. An attempt fails after `fleet_patience` (1000) iterations
   without fewer unassigned orders; the next attempt then removes another route of
   the same solution, chosen at random among those not tried yet.

The stage gets at most `fleet_share` (0.5) of the time limit and of `max_iterations`,
and ends early when every route has failed or one vehicle is left. An attempt still
running when the share is used up is dropped. The distance stage then runs the search
described above from the stage's result, with a fresh temperature schedule and fresh
operator weights, for the rest of the budget. Under an iteration limit both stages count
iterations, so a seed still gives the same run. Plain `alns` has no fleet stage.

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

### Fleet stage

The fleet stage was tuned the same way for `alns-vehicles`, on lc1_2_3, lc1_2_7,
lc2_2_2, lc2_2_6, lr1_2_4, lr1_2_10, lr2_2_3, lr2_2_9, lrc1_2_2, lrc1_2_6, lrc2_2_4
and lrc2_2_8 (2 seeds, 30 s, 6 runs at a time). The fewest vehicles any run found add
up to 120. Distance is compared two ways: with the shortest solution any configuration
found, and with the shortest found with the same number of vehicles, which separates
longer routes caused by saving a vehicle from a weaker distance search.

| Configuration | Vehicles (12 instances) | Distance gap | Gap at the same vehicles |
| --- | ---: | ---: | ---: |
| Share 0.5, patience 1000 (chosen) | 120.5 | +5.88% | +3.89% |
| Share 0.75, patience 1000 | 120.5 | +7.20% | +5.22% |
| Share 0.4, patience 1000 | 121.0 | +4.22% | +2.42% |
| Share 0.5, patience 500 | 121.0 | +5.74% | +3.92% |
| Share 0.75, patience 500 | 121.0 | +5.91% | +4.10% |
| Share 0.5, patience 1000, random route | 121.0 | +6.04% | +4.34% |
| Share 0.5, patience 500, random route | 121.0 | +6.05% | +4.35% |
| Share 0.25, patience 500 | 121.5 | +3.32% | +2.18% |
| Share 0.25, patience 1000 | 121.5 | +3.85% | +2.70% |
| Share 0.5, patience 250 | 121.5 | +5.18% | +3.93% |
| Share 0.75, patience 250 | 121.5 | +6.70% | +5.44% |
| Share 0.25, patience 250 | 122.0 | +2.84% | +1.87% |
| No fleet stage | 123.0 | +2.52% | +1.72% |

Every fleet stage saves vehicles, and the larger its share, the more it saves and the
less time is left to shorten the routes. On these instances 30 s is only 300 to 2000
iterations, so most stages end at their share of the time, not by patience, and
removing the smallest route works as well as a random one. Share 0.5 with patience
1000 has the fewest vehicles and is never worse on vehicles than no fleet stage on
any instance and seed; share 0.4 is shorter at the same vehicles but loses a vehicle
to no fleet stage on lrc1_2_2 with one seed. Vehicles come first under this
objective, so 0.5 was chosen. The cost is distance: on lr2_2_3, where 30 s is about
320 iterations, some runs end with as many vehicles as without the stage but 25%
longer routes.

A rerun of Li & Lim 100 with this setting (404.3 vehicles against 407) still lost a
vehicle on two instances with one seed. On lr112 the stage ended at the first failed
attempt with most of its share unused; on lr207 the attempt that would have saved the
vehicle was still running when the share ran out (alone on the machine it succeeds
at 12 s of 15). Two changes were then tried on the 200-task instances, with 4 seeds;
gaps are to the best solutions of this round, so they do not compare with the table
above:

| Configuration | Vehicles (12 instances) | Distance gap | Gap at the same vehicles |
| --- | ---: | ---: | ---: |
| Retry another route after a failure (chosen) | 120.5 | +3.26% | +2.64% |
| As tuned above, ending at the first failure | 120.8 | +3.31% | +2.79% |
| Let the attempt running at the end of the share finish | 120.0 | +11.00% | +10.07% |
| Both | 120.0 | +11.00% | +10.07% |

Retrying uses the rest of the share and fixes the lrc1_2_2 run that lost a vehicle.
Letting an attempt run past the share saves half a vehicle more, but on these
instances an attempt can take most of the run, leaving the distance stage almost no
time.

### Reheating

Simulated annealing cools per iteration, so a search that has cooled stays near the
best solution even when that solution's routes are long. Under the vehicle objective
this happens after a saved vehicle: on the 100-task lrc203, every seed ends at the
best known 3 vehicles with routes 24% to 26% longer than the best known solution.
Tracing it showed that the vehicles are not saved late: the fleet stage gets to 3
vehicles within its first 40 iterations, spends the rest of its share failing to
reach 2, and the distance stage then has about 1700 iterations with a fresh
temperature. It accepts often but stays in a basin of long routes.

Two triggers were tried, on the same 12 instances, 4 seeds, 30 s, 6 runs at a time:
reheating whenever the best solution saves a vehicle (in the fleet stage, before the
attempt after a success), and reheating after a number of iterations without a new
best. Gaps are to the best solutions of this round, as in the tables above. Seed
spread is the longest minus the shortest distance over the seeds of an instance,
relative to the shortest distance any configuration found, averaged over the
instances and at its worst.

| Configuration | Vehicles (12 instances) | Distance gap | Gap at the same vehicles | Seed spread | Worst spread |
| --- | ---: | ---: | ---: | ---: | ---: |
| After 250 iterations without a new best, cooling over 250 | 120.50 | +1.15% | +1.87% | 3.8% | 25.1% |
| After 500, cooling over 500 | 120.50 | +1.86% | +2.57% | 6.9% | 35.8% |
| After 250, cooling over 2000 | 120.75 | +1.41% | +2.20% | 5.6% | 23.4% |
| No reheat | 120.75 | +1.88% | +2.68% | 6.6% | 27.8% |
| After a saved vehicle | 120.25 | +2.18% | +2.80% | 5.7% | 24.6% |
| After a saved vehicle, and after 500 cooling over 500 | 120.25 | +2.03% | +2.64% | 6.9% | 33.5% |
| After a saved vehicle, and after 250 cooling over 250 | 120.25 | +2.17% | +2.79% | 6.8% | 33.7% |
| After a saved vehicle, and after 250 cooling over 2000 | 120.25 | +2.45% | +3.07% | 6.9% | 33.2% |
| After a saved vehicle, and after 500 cooling over 2000 | 120.25 | +2.47% | +3.08% | 6.9% | 31.0% |

Restarting the usual 2000-iteration schedule every few hundred iterations keeps the
search hot for good, so a reheat after no improvement cools over its own window. The
reheat after a saved vehicle saves half a vehicle here, all on lrc1_2_2, but in a
Li & Lim 100 run it cost lr207 a vehicle with one seed: with a fixed budget of 1500
fleet-stage iterations, seed 0 finds the 2-vehicle solution at iteration 254 without
it and never with it, since the attempt after a success starts hot. No instance may
lose a vehicle, so it was dropped.

The best reheat, after 250 iterations, was checked on 4 more seeds (4 to 7) against
no reheat, with gaps to the best of these runs:

| Seeds | Configuration | Vehicles | Gap at the same vehicles | Seed spread | Worst spread |
| --- | --- | ---: | ---: | ---: | ---: |
| 4 to 7 | After 250, cooling over 250 | 120.50 | +3.19% | 6.8% | 34.9% |
| 4 to 7 | No reheat | 120.50 | +3.72% | 7.4% | 31.7% |
| 0 to 7 | After 250, cooling over 250 | 120.50 | +2.44% | 7.3% | 34.9% |
| 0 to 7 | No reheat | 120.62 | +3.11% | 8.6% | 31.7% |

Routes stay about 0.6 points shorter at the same vehicles and the mean spread
narrower, but the worst spread is not: lr2_2_3 and lrc2_2_4, where the distance stage
gets only about 200 iterations in 30 s, end 20% to 35% apart between seeds with or
without reheats. The reheat only acts in the distance stage, which never adds a
vehicle, so it cannot cost one.

It was then run on Li & Lim 100 with every solver, 3 seeds and 30 s, as for the
results below:

| `alns-vehicles` | Vehicles (BKS 402) | At BKS, per seed | Mean distance gap | Seed spread | Worst spread |
| --- | ---: | ---: | ---: | ---: | ---: |
| No reheat (reported below) | 403.7 | 46 to 49 | +1.0% | 1.0% | 26% (lr209) |
| After 250, cooling over 250 | 403.7 | 48 to 50 | +0.9% | 1.2% | 25% (lr209) |

Here seed spread is relative to the best known distance. lr112 gained a vehicle with
one seed and lr207 lost one; lr207 is the timing race described under the fleet
stage: with 6 runs at a time, seeds 0 and 2 leave the fleet stage at 3 vehicles and
the distance stage removes the third route only at 16 to 21 s, with or without
reheats. One lrc203 seed got shorter (13% above the best known instead of 26%), but
lr206 got a new outlier, 20% above the best known with one seed. Plain `alns`, whose
search is unchanged, moved by as much between the two runs (416.7 vehicles instead of
416.3), so these differences are within the timing noise of a 30 s run, and the wider
mean spread is the opposite of what reheating was for. Both reheats therefore stay off
by default, so `alns-vehicles` runs exactly as before, and remain available as
options. The outliers come from the fleet stage leaving a solution in a basin of long
routes that no temperature schedule escaped in the time left; that is tracked in #23.

### Fleet stage and long routes

For #23 the fleet stage was traced on the same 12 instances (30 s, 6 runs at a time).
Every stage ended at its share of the budget, inside an attempt that failed: that last
attempt took on average 80% of the stage's time after construction, while the complete
solution waited, polished only by local search. On lr2_2_3 the stage saved its
vehicles within 9 iterations (about 5 s), spent about 10 s failing to save one more,
and left the distance stage about 220 iterations; a plain `alns` run gets about 490 in
all. Seeds 0 to 2 ended at 4 vehicles, 0%, 21% and 31% above the shortest of them,
and the final distance followed the length the stage handed over (3340, 4207 and 4441
became 3098, 3755 and 4061). Plain `alns` reached 4 vehicles too, with two of the
seeds, within 2% of the shortest. lrc2_2_4 behaves the same, with about 210 iterations
left.

Four ways of using the time of the failing attempt were tried:

- Shorten after each success: up to n iterations of the usual search on the complete
  solution, the fleet capped at its vehicles, before the next attempt.
- End hopeless attempts: give up an attempt that still misses more than half of the
  orders it removed after 100 iterations, leaving the rest of the share to the distance
  stage. A rule on unassigned orders that stop falling cannot tell hopeless attempts
  apart: attempts that succeeded sat at one unassigned order for 400 to 520 iterations,
  just like attempts that failed.
- Distance first: a distance stage for a share of the time limit, then the fleet stage
  with its usual share, then the distance stage again.
- Interleave: a share of the attempts' iterations goes to a separate search for shorter
  routes from the complete solution, which the distance stage then starts from;
  attempts still remove routes from the unshortened solution.

Seeds 0 to 7; gaps are to the shortest solution with the same number of vehicles found
by any run, and a long run is one more than 10% above it. The current setting ran
twice, in different sessions, to show the noise.

| Configuration | Vehicles (12 instances) | Gap at the same vehicles | Long runs | Long runs on lr2_2_3 | Long runs on lrc2_2_4 | lc1_2_3 runs with 18 vehicles |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Current setting | 120.75 | +3.93% | 12 of 96 | 4 of 8 | 6 of 8 | 0 of 8 |
| Current setting, again | 120.50 | +4.04% | 11 | 4 | 6 | 0 |
| Shorten for 100 iterations after each success | 121.12 | +2.44% | 6 | 0 | 6 | 3 |
| Distance first, 0.1 of the time | 120.50 | +4.33% | 14 | 5 | 7 | 0 |
| Distance first, 0.2 | 120.62 | +2.98% | 8 | 1 | 4 | 1 |
| Distance first, 0.3 | 121.00 | +4.25% | 10 | 1 | 7 | 1 |
| Distance first 0.2, and shorten for 100 | 120.50 | +2.51% | 4 | 1 | 1 | 2 |
| Interleave 0.1 | 121.12 | +3.38% | 9 | 4 | 5 | 1 |
| Interleave 0.2 | 120.88 | +2.96% | 8 | 4 | 3 | 1 |
| Interleave 0.33 | 121.12 | +2.96% | 9 | 4 | 4 | 2 |

With seeds 0 to 3 only, shortening for 50 iterations left as many long runs as the
current setting (5 of 48 against 4), shortening for 200 left one but used 5 vehicles
instead of 4 on lrc2_2_4 with two seeds, and ending hopeless attempts left 5.

- Shortening after each success is the only change that removes the lr2_2_3 basin,
  but it costs lc1_2_3 a vehicle with 3 seeds of 8. A shortened solution packs its
  routes more tightly: from it the attempt at 17 vehicles fails, where from the
  unshortened one it succeeds with every seed.
- Interleaving keeps the unshortened solution for the attempts, but only 8 to 38
  iterations of shortening fit into lr2_2_3's last attempt, too few to change the
  result, and lc1_2_3 still loses its vehicle with 1 or 2 seeds.
- Distance first looked best with seeds 0 to 3 and not with 4 to 7, and shares of 0.1
  and 0.3 are no better than the current setting. Combined with shortening it has the
  fewest long runs, but lc1_2_3 loses its vehicle with 2 seeds.
- Ending hopeless attempts changes nothing on lr2_2_3 and lrc2_2_4, whose attempts are
  still placing orders when the share runs out.
- Nothing helps lrc2_2_4 reliably: its vehicles are saved within 4 iterations, and the
  result depends on the 210 iterations that follow.

The two runs of the current setting differ by 2 vehicles on lrc1_2_2 over 8 seeds, so
differences of that size there are noise; lc1_2_3 used 18 vehicles in none of its 16
runs. Every way found of giving the long routes more distance iterations takes them
from the attempts or tightens the routes the attempts remove from, the same trade-off
as the fleet share. No instance may lose a vehicle, so `alns-vehicles` is unchanged
and #23 stays open.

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

Every OR-Tools solution is re-simulated with dispatchlab's scheduler. Without breaks,
or under the flexible break policy (the default since #16), the two models agree:
OR-Tools also lets a break start anywhere on a leg, takes breaks in the same order (by
window start; it is told to, #29), and leaves one until after the route only while its
window is still open. Under the earliest-break policy they do not
([conventions](conventions.md#break-policies)): there OR-Tools routes may break later
than dispatchlab allows. A route that fails the check drops the order at its first
violation until it passes, and dropped orders are put back by cheapest insertion. On
the city instances that happened to 3 to 9 of the 60 orders per instance under the
earliest policy, and to none under the flexible one.

## Testing

- Hypothesis property tests on small random instances with windows, loads, shifts and
  breaks: ALNS solutions, under both objectives, always pass the M1 checker, never
  assign fewer orders or cost more than greedy, and report consistent statistics.
- Every repair operator, after any destroy, gives a solution that passes the checker;
  the regret choice rule, the shared empty route for identical drivers and the
  lexicographic weights are tested directly.
- The same seed gives the same solution and the same statistics, with and without
  the fleet stage.
- Reheats: each trigger fires when it should and is recorded, a reheat after no
  improvement restarts from the best solution and cools within its window, plain
  `alns` never reheats, and the same seed still gives the same run with reheats.
- Repairs never open a route beyond the fleet cap. The fleet stage removes routes
  until one is left when everything fits in one, and stops at its share of the budget
  and at its patience.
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
| alns-vehicles | 403.7 | 54.3 | 46 to 49 | +1.0% (+0.7% to +1.2%) | -38.2% |
| ortools | 447 | 24 | 15 | +4.4% | -36.3% |
| ortools-vehicles | 431 | 33 | 16 | +5.7% | -35.6% |

"At BKS" counts instances matching both the best known vehicles and distance (within
0.01). Ranges are over seeds. Every run of every solver passes the checker.

- `alns-vehicles` matches the best known solution exactly on 44 of 56 instances with
  every seed, and on 50 with at least one. It needs 1.7 vehicles more than the best
  known solutions in all, against 29 for `ortools-vehicles` and 86 for local search.
  Before the fleet stage it needed 5 (407 vehicles, 46 instances at the best known
  solution per seed); it now reaches the best known vehicle count on every instance
  with at least one seed except lrc202.
- `alns` minimizes distance only. It is 0.2% shorter than the best known solutions on
  average because it uses 14 more vehicles; where its vehicle count matches, its
  routes are 0.2% longer.
- OR-Tools with guided local search does well on the clustered lc instances (3
  vehicles over the best known in all, as many as `alns`) but trails on the random and
  mixed ones: 22 and 20 extra vehicles on lr and lrc, against 5.7 and 5.7 for `alns`
  and 0.7 and 1 for `alns-vehicles`.
- No ALNS run is worse than local search by vehicles then distance. They tie on 7 to 9
  easy instances where local search already finds the best known solution or close to
  it; everywhere else ALNS is better.

### City, 60 orders (10 instances)

| Solver | Vehicles | Unassigned | Distance vs greedy |
| --- | ---: | ---: | ---: |
| greedy | 51 | 1 | - |
| ls | 53 | 1 | -18.2% |
| alns | 48 | 1 | -28.6% |
| alns-vehicles | 39.3 | 1 | -26.3% |
| ortools | 48 | 1 | -24.9% |
| ortools-vehicles | 41 | 1 | -21.9% |

Breaks are placed flexibly, the default since #16. One order of instance s10 fits no
route for any solver. On city instances `alns-vehicles` saves 8.7 vehicles over `alns`
at some cost in distance (26.3% below greedy instead of 28.6%), since drivers have room
to spare. `ortools-vehicles` needs 1.7 vehicles more than `alns-vehicles`, and its
routes are longer.

With the earliest-break policy (before #16) the same runs gave `alns` 49 vehicles at
26.4% below greedy, `alns-vehicles` 40.7 at 23.9%, `ortools` 54 at 16.4% and
`ortools-vehicles` 52 at 14.1%. Flexible placement fits more into each route, and it
removed a bias against OR-Tools: under the earliest policy the two models disagreed,
and 3 to 9 of the 60 orders per instance failed dispatchlab's check and had to be
reinserted by cheapest insertion. Under the flexible policy none do.

## Where ALNS is weaker

- Fleet minimization. With the fleet stage, `alns-vehicles` still never reaches the
  best known vehicle count on lrc202 (4 instead of 3), and misses it with one seed on
  lr112 and lr211. An attempt still running when the stage's share of the time runs
  out is dropped, so a busy machine can cost a vehicle (lr207 lost one this way with one
  seed in an earlier benchmark run).
- Distance after a vehicle is saved. The fleet stage takes half of the time, so the
  distance stage has less time to shorten routes that the vehicle search left long:
  the mean gap is +1.0% instead of +0.8% before the stage. lrc203 ends at the best
  known 3 vehicles with distance 24% to 26% above the best known solution with every
  seed, as do one seed each of lr209 (+26%) and lrc206 (+19%). The seed spread (1.0%
  of the best known distance on average, 26% at worst) is narrower than before the
  fleet stage (1.7%, 31%) but still wider than for `alns` (0.4%, 9%). Reheating did
  not help ([Reheating](#reheating)): the fleet stage saves these vehicles early and
  leaves routes in a basin the distance stage does not escape in the time left.
  Shortening routes between fleet attempts, ending hopeless attempts, a distance stage
  first and interleaving both searches were tried for #23, which stays open: each
  either left the basins or cost a vehicle on the tuning instances
  ([Fleet stage and long routes](#fleet-stage-and-long-routes)).
- Speed. ALNS is pure Python and runs about 2000 to 7700 iterations in 30 s on the
  100-task instances measured, and 400 to 2000 on the 200-task ones. Local search gives
  a +12.8% answer in 0.25 s per instance; for a quick plan it is the better choice.
- OR-Tools is not beaten everywhere. On lr205 it finds the best known solution while
  `alns` ends one vehicle over with seed 0. And OR-Tools ran with default settings: a
  tuned first solution strategy or a vehicle-minimizing setup would close some of the
  gap.
- Under a time limit, results depend on the machine: the schedule is per iteration, but
  where the run stops is not. Runs with an iteration limit are exactly reproducible.
