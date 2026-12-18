# Benchmarks

Solver results on standard and synthetic instances. Reports in `results/` are
committed; instance files are downloaded or generated and are not.

## Instance sets

| Set | Source | Size |
| --- | --- | --- |
| `li-lim-100` ... `li-lim-1000` | Li & Lim PDPTW benchmark, via [SINTEF](https://www.sintef.no/projectweb/top/pdptw/li-lim-benchmark/) | 56 or 60 instances per size, 50 to 529 orders |
| `city-60` | `dispatchlab generate`, seeds 1 to 10 | 10 instances, 60 orders, 10 drivers |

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
```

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

Greedy insertion is a baseline: it matches the best known vehicle count on only 2 of
56 Li & Lim instances. Local search (`ls`, M3) starts from greedy and applies
improving moves until none is left. It cuts distance by about a third on Li & Lim and
matches the best known vehicle count on 9 instances.

Local search minimizes total distance only. Vehicles drop as a side effect when a
route is emptied, but a move may also open a vehicle if that shortens the total, as
`ls-best` does on city seed 3 (7 vehicles where greedy uses 6). Since Li & Lim ranks by
vehicles first, a vehicle-aware objective is left to ALNS (M4).

First- and best-improvement end in similar places: best-improvement scans whole
neighborhoods per move, but its tightening bound skips most feasibility checks, so it
is only slightly slower.
