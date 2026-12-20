# Benchmarks

Solver results on standard and synthetic instances. Reports in `results/` are
committed; instance files are downloaded or generated and are not.

## Instance sets

| Set | Source | Size |
| --- | --- | --- |
| `li-lim-100` ... `li-lim-1000` | Li & Lim PDPTW benchmark, via [SINTEF](https://www.sintef.no/projectweb/top/pdptw/li-lim-benchmark/) | 56 or 60 instances per size, 50 to 529 orders |
| `city-60` | `dispatchlab generate`, seeds 1 to 10 | 10 instances, 60 orders, 10 drivers |
| `city-60-dynamic` | `dispatchlab generate --dynamic-share 0.5`, seeds 1 to 10 | as `city-60`, with half the orders released during the day |

Best known solutions for the 100-task set ship with dispatchlab
(`src/dispatchlab/bench/data/li_lim_100_bks.csv`). Li & Lim results are ranked by
number of vehicles first, then total distance, using double-precision Euclidean
distances. All 56 published best solutions pass dispatchlab's feasibility checker
and score exactly the published vehicles and distance.

## Reproducing the results

```bash
uv run dispatchlab bench download li-lim-100
uv run dispatchlab generate --orders 60 --drivers 10 --seed 1 --count 10 \
    --out-dir benchmarks/instances/city-60

uv run dispatchlab bench run benchmarks/instances/li-lim-100 \
    --out benchmarks/results --name li-lim-100-greedy
uv run dispatchlab bench run benchmarks/instances/city-60 \
    --out benchmarks/results --name city-60-greedy

uv run dispatchlab bench run benchmarks/instances/li-lim-100 \
    --solver greedy --solver ls --solver ls-best \
    --out benchmarks/results --name li-lim-100-ls
uv run dispatchlab bench run benchmarks/instances/city-60 \
    --solver greedy --solver ls --solver ls-best \
    --out benchmarks/results --name city-60-ls

uv sync --extra ortools
for set in li-lim-100 city-60; do
  uv run dispatchlab bench run benchmarks/instances/$set \
      --solver greedy --solver ls --solver alns --solver alns-vehicles \
      --solver ortools --solver ortools-vehicles \
      --seeds 3 --jobs 6 --time-limit 30 \
      --out benchmarks/results --name $set-alns
done
```

Policy comparison for the simulator (about an hour with 6 jobs):

```bash
uv run dispatchlab generate --orders 60 --drivers 10 --dynamic-share 0.5 --seed 1 \
    --count 10 --out-dir benchmarks/instances/city-60-dynamic
uv run dispatchlab bench simulate benchmarks/instances/city-60-dynamic \
    --policy insert --policy periodic:30m --policy periodic:10m --policy arrival \
    --policy periodic:10m,arrival --delays none --delays 0.2:0.05 \
    --seeds 3 --iterations 300 --jobs 6 \
    --out benchmarks/results --name city-60-dynamic-policies
```

`--seeds N` runs every solver that uses a seed (ALNS) with seeds 0 to N-1 and reports
means and spread. `--jobs J` runs J instances at a time; keep it at most the number
of physical cores, or time-limited solvers get less CPU each. The ALNS comparison
takes about 45 minutes with 6 jobs.

Each run writes `<name>.csv` (one row per instance and solver) and `<name>.md`. When a
run has several solvers, the summary also compares each with the first, instance by
instance.

## Current results

| Report | Solver | Feasible | Vehicles (BKS) | Mean distance gap | Distance vs greedy | Runtime |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| [li-lim-100-greedy](results/li-lim-100-greedy.md) | greedy | 56 / 56 | 592 (402) | +71.7% | - | 0.7 s |
| [li-lim-100-ls](results/li-lim-100-ls.md) | ls | 56 / 56 | 488 (402) | +12.8% | -31.8% | 11.5 s |
| [li-lim-100-ls](results/li-lim-100-ls.md) | ls-best | 56 / 56 | 484 (402) | +12.9% | -31.7% | 14.2 s |
| [city-60-greedy](results/city-60-greedy.md) | greedy | 10 / 10 | 55 | - | - | 0.2 s |
| [city-60-ls](results/city-60-ls.md) | ls | 10 / 10 | 54 | - | -15.5% | 2.9 s |
| [city-60-ls](results/city-60-ls.md) | ls-best | 10 / 10 | 56 | - | -13.2% | 3.1 s |

With a 30 s limit per instance, ALNS means over seeds 0 to 2:

| Report | Solver | Feasible | Vehicles (BKS) | Mean distance gap | Distance vs greedy | Runtime |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| [li-lim-100-alns](results/li-lim-100-alns.md) | alns | 168 / 168 | 416.3 (402) | -0.2% | -39.0% | 30 s each |
| [li-lim-100-alns](results/li-lim-100-alns.md) | alns-vehicles | 168 / 168 | 403.7 (402) | +1.0% | -38.2% | 30 s each |
| [li-lim-100-alns](results/li-lim-100-alns.md) | ortools | 56 / 56 | 447 (402) | +4.4% | -36.3% | 30 s each |
| [li-lim-100-alns](results/li-lim-100-alns.md) | ortools-vehicles | 56 / 56 | 431 (402) | +5.7% | -35.6% | 30 s each |
| [city-60-alns](results/city-60-alns.md) | alns | 30 / 30 | 49 | - | -26.4% | 30 s each |
| [city-60-alns](results/city-60-alns.md) | alns-vehicles | 30 / 30 | 40.7 | - | -23.9% | 30 s each |
| [city-60-alns](results/city-60-alns.md) | ortools | 10 / 10 | 54 | - | -16.4% | 30 s each |
| [city-60-alns](results/city-60-alns.md) | ortools-vehicles | 10 / 10 | 52 | - | -14.1% | 30 s each |

Greedy insertion is a baseline: it matches the best known vehicle count on only 2 of
56 Li & Lim instances. Local search (`ls`, M3) starts from greedy and applies
improving moves until none is left. It cuts distance by about a third on Li & Lim and
matches the best known vehicle count on 9 instances.

Local search minimizes total distance only. Vehicles drop as a side effect when a
route is emptied, but a move may also open a vehicle if that shortens the total, as
`ls-best` does on city seed 3 (7 vehicles where greedy uses 6). Since Li & Lim ranks by
vehicles first, `alns-vehicles` (M4) minimizes vehicles first, then distance.

First- and best-improvement end in similar places: best-improvement scans whole
neighborhoods per move, but its tightening bound skips most feasibility checks, so it
is only slightly slower.

`alns-vehicles` matches the best known solution exactly on 44 of 56 Li & Lim instances
with every seed and on 50 with at least one, and reaches the best known vehicle count
everywhere but lrc202 with at least one seed. `alns` minimizes distance only: it is slightly shorter than the best
known solutions on average because it uses more vehicles. On the city instances the
OR-Tools results are hurt by a mismatch in how breaks are scheduled. See
[docs/alns.md](../docs/alns.md) for the full comparison and its caveats.

### Simulated days

[city-60-dynamic-policies](results/city-60-dynamic-policies.md): five re-optimization
policies, 30 days each (10 scenarios, seeds 0 to 2), without and with travel-time
delays. Means per day:

| Policy | Distance, no delays | vs insert | On time, with delays | Lateness, with delays | Decision time |
| --- | ---: | ---: | ---: | ---: | ---: |
| insert | 461.9 km | - | 79.3% | 260 min | 1.6 s |
| periodic:30m | 391.9 km | -15.0% | 84.4% | 147 min | 15 s |
| periodic:10m | 378.6 km | -17.9% | 84.5% | 141 min | 45 s |
| arrival | 371.5 km | -19.3% | 82.0% | 187 min | 41 s |
| periodic:10m,arrival | 367.6 km | -20.2% | 83.1% | 167 min | 84 s |

What these mean, and how consistent the differences are from day to day, is discussed
in [docs/simulation.md](../docs/simulation.md#results).
