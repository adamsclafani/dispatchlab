# Benchmark: city-60-greedy

Solvers: greedy. Seed 0. Time limit: none. Parallel runs: 1. dispatchlab 0.1.0.

Vehicles and distance are compared with the best known solution (BKS) where one is known. Li & Lim ranks solutions by vehicles first, then distance, so a distance gap is only a like-for-like comparison when the vehicle counts match.

Distances are in instance units: Euclidean units for Li & Lim, meters for dispatchlab problems. Runtimes are wall-clock seconds for the solve alone.

## Summary

| Solver | Instances | Feasible | Unassigned | Vehicles | BKS vehicles | Same vehicles as BKS | Mean distance gap | Runtime |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| greedy | 10 | 10 | 1 | 51 | - | - | - | 0.2 s |

## Per instance

| Instance | Solver | Orders | Feasible | Unassigned | Vehicles (BKS) | Distance (BKS) | Distance gap | Runtime |
| --- | --- | ---: | :---: | ---: | ---: | ---: | ---: | ---: |
| city-60o-10d-s1 | greedy | 60 | yes | 0 | 5 (-) | 448850.98 (-) | - | 0.02 s |
| city-60o-10d-s10 | greedy | 60 | yes | 1 | 5 (-) | 493009.36 (-) | - | 0.02 s |
| city-60o-10d-s2 | greedy | 60 | yes | 0 | 5 (-) | 432999.03 (-) | - | 0.03 s |
| city-60o-10d-s3 | greedy | 60 | yes | 0 | 5 (-) | 480701.27 (-) | - | 0.03 s |
| city-60o-10d-s4 | greedy | 60 | yes | 0 | 4 (-) | 440487.55 (-) | - | 0.02 s |
| city-60o-10d-s5 | greedy | 60 | yes | 0 | 5 (-) | 433612.04 (-) | - | 0.02 s |
| city-60o-10d-s6 | greedy | 60 | yes | 0 | 5 (-) | 473787.12 (-) | - | 0.02 s |
| city-60o-10d-s7 | greedy | 60 | yes | 0 | 6 (-) | 481717.50 (-) | - | 0.02 s |
| city-60o-10d-s8 | greedy | 60 | yes | 0 | 6 (-) | 480958.36 (-) | - | 0.02 s |
| city-60o-10d-s9 | greedy | 60 | yes | 0 | 5 (-) | 474533.30 (-) | - | 0.02 s |
