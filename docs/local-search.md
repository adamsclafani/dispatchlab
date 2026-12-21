# Local search

Local search (`dispatchlab.solvers.localsearch`, solver names `ls` and `ls-best`)
starts from a greedy solution and applies improving moves until none is left. This note
explains how moves are checked quickly and how the operators and the search fit
together. ALNS (M4) builds on the same pieces.

## Fast feasibility

Greedy used to re-simulate a whole route for every candidate insertion. Local search
looks at far more candidates, so routes now carry a cached schedule
(`dispatchlab.feasibility.incremental.RouteState`). For every position in the route
(start depot and end depot included) it stores:

- the time service ends, and how many breaks have been taken by then;
- the weight and volume on board;
- the cumulative distance;
- the latest arrival that keeps the rest of the route on time, computed backward as
  `latest[m] = min(due[m], latest[m+1] - travel(m, m+1) - service[m])`.

Every move is described as a splice: keep the route up to position `i`, visit some new
stops, then continue with the original route from position `k`. Checking a splice
costs time proportional to the new stops only:

1. The state after position `i` comes from the cache.
2. The new stops are simulated with the same rules as the full scheduler.
3. The original suffix is joined in constant time. If all breaks have been taken,
   arriving at `k` no later than `latest[k]` is exactly the condition for the rest to
   stay on time. If a break is still pending, the break rule (take it early, wait only
   when postponing would miss it) depends on the next stop, so the suffix is simulated
   one stop at a time, until the time and the breaks taken match the cached schedule.
   From there on the rest is known to be unchanged and feasible.

That describes the earliest-break policy. Under the flexible break policy (the default,
see [conventions](conventions.md#break-policies)), a driver with breaks gets a
`FlexibleRouteState` instead. For each position and each number of breaks taken, it
caches the earliest time service there can end, and the latest time it may end for the
rest of the route to stay feasible. The latest times are computed backward, from closed
forms for the timing of a leg with breaks on it. The join then compares the new
earliest times at `k` with the cached latest ones, in constant time (quadratic in the
number of breaks), whether or not a break is pending.

Load needs no check on the suffix. Each order's two stops move together, so the stops
before the suffix are the same set as before and the load on the suffix is unchanged.

Inserting an order at every pair of positions shares work. For each pickup position,
the walk carries the pickup through the route once and tries the delivery at each
step, so all O(L^2) insertions into a route of L stops cost O(L^2) steps in total. If
carrying the pickup past a stop fails, every later delivery position fails too, and
the walk stops early.

Greedy now uses these checks and produces exactly the same solutions as before, about
5 times faster on Li & Lim.

## Operators

Every operator keeps each order's pickup and delivery on one route, pickup first.

| Name | Move |
| --- | --- |
| `relocate` | Move an order's pickup and delivery to any feasible positions in any route, its own included |
| `swap` | Exchange two orders between two routes, each inserted at its cheapest feasible position |
| `2opt` | Reverse a segment of one route; skipped when the segment holds both stops of an order |
| `cross` | Swap segments of whole orders between two routes, one side possibly empty (moves a block) |
| `stop` | Move one stop within its route, keeping it on the right side of its partner |

Operators yield only feasible moves whose distance change is below a bound. The cheap
distance change is computed first, and feasibility is checked only for moves that beat
the bound. `relocate` and `swap` first compare a distance-only lower bound on the
insertion cost, computed in O(L), so most route pairs are ruled out before any
schedule is walked.

Relocate and swap need the order's route to stay feasible without it. That always holds
when travel times obey the triangle inequality and there are no breaks. With breaks,
removing a stop can in rare cases make a later break impossible, and such moves are not
considered.

## Search

The driver is a variable neighborhood descent. Operators are tried in order (by
default `2opt`, `stop`, `relocate`, `cross`, `swap`: cheap intra-route moves first).
When one finds an improving move, it is applied and the search starts again from the
first operator. The search ends at a local optimum for all operators, or at an
iteration or time limit.

- First-improvement (`ls`) applies the first improving move an operator finds.
- Best-improvement (`ls-best`) scans the whole neighborhood. Each move it finds lowers
  the bound, so the rest of the scan only checks feasibility for moves that would be
  better still.

The objective is total distance. Fewer vehicles is not a goal in itself yet; it comes
with ALNS.

## Testing

The operators are meant to be trusted by ALNS, so they are tested against the M1
checker, not against themselves. Hypothesis generates small instances with random
windows, loads, shifts and up to two breaks per driver, and starts from greedy or from
random feasible solutions.

- The splice check, the cached schedule and the insertion walk agree with the full
  route evaluator on random edits of feasible routes.
- Every move an operator yields passes the checker once applied (no lost, duplicated,
  split or out-of-order orders), and its delta equals the recomputed change in distance.
- Each operator yields exactly the feasible neighbors that a brute-force enumeration
  finds with the full evaluator. For swap, it finds the best exchange of every pair of
  orders.
- Local search results always pass the checker, are never worse than greedy, and are
  local optima for every operator.

The tests were checked by mutation: off-by-one changes to each operator's ranges and
to the join's time tolerance all make a test fail.
