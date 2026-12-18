# Benchmark: city-60-greedy

Solvers: greedy. Seed 0. Time limit: none. dispatchlab 0.1.0.dev0.

Vehicles and distance are compared with the best known solution (BKS) where one is known. Li & Lim ranks solutions by vehicles first, then distance, so a distance gap is only a like-for-like comparison when the vehicle counts match.

Distances are in instance units: Euclidean units for Li & Lim, meters for dispatchlab problems. Runtimes are wall-clock seconds for the solve alone.

## Summary

| Solver | Instances | Feasible | Unassigned | Vehicles | BKS vehicles | Same vehicles as BKS | Mean distance gap | Runtime |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| greedy | 10 | 10 | 1 | 55 | - | - | - | 2.0 s |

## Per instance

| Instance | Solver | Orders | Feasible | Unassigned | Vehicles (BKS) | Distance (BKS) | Distance gap | Runtime |
| --- | --- | ---: | :---: | ---: | ---: | ---: | ---: | ---: |
| city-60o-10d-s1 | greedy | 60 | yes | 0 | 6 (-) | 481164.53 (-) | - | 0.19 s |
| city-60o-10d-s10 | greedy | 60 | yes | 1 | 5 (-) | 526397.76 (-) | - | 0.24 s |
| city-60o-10d-s2 | greedy | 60 | yes | 0 | 5 (-) | 421472.76 (-) | - | 0.22 s |
| city-60o-10d-s3 | greedy | 60 | yes | 0 | 6 (-) | 469169.25 (-) | - | 0.21 s |
| city-60o-10d-s4 | greedy | 60 | yes | 0 | 5 (-) | 419157.26 (-) | - | 0.16 s |
| city-60o-10d-s5 | greedy | 60 | yes | 0 | 5 (-) | 433665.94 (-) | - | 0.20 s |
| city-60o-10d-s6 | greedy | 60 | yes | 0 | 6 (-) | 479495.45 (-) | - | 0.26 s |
| city-60o-10d-s7 | greedy | 60 | yes | 0 | 5 (-) | 439757.01 (-) | - | 0.20 s |
| city-60o-10d-s8 | greedy | 60 | yes | 0 | 6 (-) | 469620.55 (-) | - | 0.15 s |
| city-60o-10d-s9 | greedy | 60 | yes | 0 | 6 (-) | 473940.76 (-) | - | 0.19 s |
