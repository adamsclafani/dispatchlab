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
```

Each run writes `<name>.csv` (one row per instance and solver) and `<name>.md`.

## Current results

| Report | Solver | Feasible | Vehicles (BKS) | Mean distance gap | Runtime |
| --- | --- | ---: | ---: | ---: | ---: |
| [li-lim-100-greedy](results/li-lim-100-greedy.md) | greedy | 56 / 56 | 592 (402) | +71.7% | 4.2 s |
| [city-60-greedy](results/city-60-greedy.md) | greedy | 10 / 10 | 55 | - | 2.0 s |

Greedy insertion is a baseline: it matches the best known vehicle count on only 2 of
56 Li & Lim instances. Local search (M3) and ALNS (M4) will be measured the same way.
