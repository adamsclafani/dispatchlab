# Benchmark: city-60-ls

Solvers: greedy, ls, ls-best. Seed 0. Time limit: none. dispatchlab 0.1.0.dev0.

Vehicles and distance are compared with the best known solution (BKS) where one is known. Li & Lim ranks solutions by vehicles first, then distance, so a distance gap is only a like-for-like comparison when the vehicle counts match.

Distances are in instance units: Euclidean units for Li & Lim, meters for dispatchlab problems. Runtimes are wall-clock seconds for the solve alone.

## Summary

Distance vs greedy is the mean change in distance per instance relative to greedy.

| Solver | Instances | Feasible | Unassigned | Vehicles | BKS vehicles | Same vehicles as BKS | Mean distance gap | Distance vs greedy | Runtime |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| greedy | 10 | 10 | 1 | 55 | - | - | - | 0.0% | 0.2 s |
| ls | 10 | 10 | 1 | 54 | - | - | - | -15.5% | 2.9 s |
| ls-best | 10 | 10 | 1 | 56 | - | - | - | -13.2% | 3.1 s |

## Per instance

| Instance | Solver | Orders | Feasible | Unassigned | Vehicles (BKS) | Distance (BKS) | Distance gap | Runtime |
| --- | --- | ---: | :---: | ---: | ---: | ---: | ---: | ---: |
| city-60o-10d-s1 | greedy | 60 | yes | 0 | 6 (-) | 481164.53 (-) | - | 0.02 s |
| city-60o-10d-s1 | ls | 60 | yes | 0 | 5 (-) | 382167.96 (-) | - | 0.30 s |
| city-60o-10d-s1 | ls-best | 60 | yes | 0 | 6 (-) | 433080.13 (-) | - | 0.26 s |
| city-60o-10d-s10 | greedy | 60 | yes | 1 | 5 (-) | 526397.76 (-) | - | 0.02 s |
| city-60o-10d-s10 | ls | 60 | yes | 1 | 5 (-) | 433795.43 (-) | - | 0.33 s |
| city-60o-10d-s10 | ls-best | 60 | yes | 1 | 5 (-) | 459074.01 (-) | - | 0.34 s |
| city-60o-10d-s2 | greedy | 60 | yes | 0 | 5 (-) | 421472.76 (-) | - | 0.03 s |
| city-60o-10d-s2 | ls | 60 | yes | 0 | 5 (-) | 386360.64 (-) | - | 0.24 s |
| city-60o-10d-s2 | ls-best | 60 | yes | 0 | 5 (-) | 397616.85 (-) | - | 0.12 s |
| city-60o-10d-s3 | greedy | 60 | yes | 0 | 6 (-) | 469169.25 (-) | - | 0.02 s |
| city-60o-10d-s3 | ls | 60 | yes | 0 | 6 (-) | 361748.64 (-) | - | 0.52 s |
| city-60o-10d-s3 | ls-best | 60 | yes | 0 | 7 (-) | 362162.69 (-) | - | 0.49 s |
| city-60o-10d-s4 | greedy | 60 | yes | 0 | 5 (-) | 419157.26 (-) | - | 0.02 s |
| city-60o-10d-s4 | ls | 60 | yes | 0 | 5 (-) | 379465.03 (-) | - | 0.23 s |
| city-60o-10d-s4 | ls-best | 60 | yes | 0 | 5 (-) | 375351.15 (-) | - | 0.26 s |
| city-60o-10d-s5 | greedy | 60 | yes | 0 | 5 (-) | 433665.94 (-) | - | 0.02 s |
| city-60o-10d-s5 | ls | 60 | yes | 0 | 5 (-) | 362554.69 (-) | - | 0.31 s |
| city-60o-10d-s5 | ls-best | 60 | yes | 0 | 5 (-) | 374597.19 (-) | - | 0.29 s |
| city-60o-10d-s6 | greedy | 60 | yes | 0 | 6 (-) | 479495.45 (-) | - | 0.02 s |
| city-60o-10d-s6 | ls | 60 | yes | 0 | 6 (-) | 367907.56 (-) | - | 0.35 s |
| city-60o-10d-s6 | ls-best | 60 | yes | 0 | 6 (-) | 375933.13 (-) | - | 0.38 s |
| city-60o-10d-s7 | greedy | 60 | yes | 0 | 5 (-) | 439757.01 (-) | - | 0.02 s |
| city-60o-10d-s7 | ls | 60 | yes | 0 | 5 (-) | 390217.93 (-) | - | 0.18 s |
| city-60o-10d-s7 | ls-best | 60 | yes | 0 | 5 (-) | 397796.77 (-) | - | 0.19 s |
| city-60o-10d-s8 | greedy | 60 | yes | 0 | 6 (-) | 469620.55 (-) | - | 0.02 s |
| city-60o-10d-s8 | ls | 60 | yes | 0 | 6 (-) | 416818.13 (-) | - | 0.23 s |
| city-60o-10d-s8 | ls-best | 60 | yes | 0 | 6 (-) | 408411.21 (-) | - | 0.53 s |
| city-60o-10d-s9 | greedy | 60 | yes | 0 | 6 (-) | 473940.76 (-) | - | 0.02 s |
| city-60o-10d-s9 | ls | 60 | yes | 0 | 6 (-) | 406762.43 (-) | - | 0.22 s |
| city-60o-10d-s9 | ls-best | 60 | yes | 0 | 6 (-) | 416997.01 (-) | - | 0.24 s |
