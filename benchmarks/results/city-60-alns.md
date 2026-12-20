# Benchmark: city-60-alns

Solvers: greedy, ls, alns, alns-vehicles, ortools, ortools-vehicles. Seeds 0 to 2. Time limit: 30.0. Parallel runs: 6. dispatchlab 0.1.0.

Vehicles and distance are compared with the best known solution (BKS) where one is known. Li & Lim ranks solutions by vehicles first, then distance, so a distance gap is only a like-for-like comparison when the vehicle counts match.

Distances are in instance units: Euclidean units for Li & Lim, meters for dispatchlab problems. Runtimes are wall-clock seconds for the solve alone.

## Summary

Solvers that use a seed ran once per seed; the others ran once. Columns are means over seeds. Gap range is the lowest and highest per-seed mean distance gap. Distance vs greedy is the mean change in distance per instance relative to greedy. Runtime is the total per seed.

| Solver | Seeds | Instances | Feasible runs | Unassigned | Vehicles | BKS vehicles | Same vehicles as BKS | Mean distance gap | Gap range | Distance vs greedy | Runtime |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| greedy | 1 | 10 | 10 / 10 | 1 | 55 | - | - | - | - | 0.0% | 0.3 s |
| ls | 1 | 10 | 10 / 10 | 1 | 54 | - | - | - | - | -15.5% | 3.3 s |
| alns | 3 | 10 | 30 / 30 | 1 | 49 | - | - | - | - | -26.4% | 300.2 s |
| alns-vehicles | 3 | 10 | 30 / 30 | 1 | 40.7 | - | - | - | - | -23.9% | 300.3 s |
| ortools | 1 | 10 | 10 / 10 | 1 | 54 | - | - | - | - | -16.4% | 300.5 s |
| ortools-vehicles | 1 | 10 | 10 / 10 | 1 | 52 | - | - | - | - | -14.1% | 300.4 s |

## Per instance

Means over seeds, and the best run by vehicles then distance.

| Instance | Solver | Orders | Feasible runs | Unassigned | Vehicles (BKS) | Distance (BKS) | Distance gap | Best run | Runtime |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| city-60o-10d-s1 | greedy | 60 | 1 / 1 | 0 | 6 (-) | 481164.53 (-) | - | 6, 481164.53 | 0.02 s |
| city-60o-10d-s1 | ls | 60 | 1 / 1 | 0 | 5 (-) | 382167.96 (-) | - | 5, 382167.96 | 0.35 s |
| city-60o-10d-s1 | alns | 60 | 3 / 3 | 0 | 5 (-) | 332367.08 (-) | - | 5, 327526.96 | 30.01 s |
| city-60o-10d-s1 | alns-vehicles | 60 | 3 / 3 | 0 | 4 (-) | 355487.26 (-) | - | 4, 352890.14 | 30.01 s |
| city-60o-10d-s1 | ortools | 60 | 1 / 1 | 0 | 5 (-) | 401993.82 (-) | - | 5, 401993.82 | 30.10 s |
| city-60o-10d-s1 | ortools-vehicles | 60 | 1 / 1 | 0 | 5 (-) | 415050.99 (-) | - | 5, 415050.99 | 30.10 s |
| city-60o-10d-s10 | greedy | 60 | 1 / 1 | 1 | 5 (-) | 526397.76 (-) | - | 5, 526397.76 | 0.03 s |
| city-60o-10d-s10 | ls | 60 | 1 / 1 | 1 | 5 (-) | 433795.43 (-) | - | 5, 433795.43 | 0.39 s |
| city-60o-10d-s10 | alns | 60 | 3 / 3 | 1 | 5 (-) | 359642.20 (-) | - | 5, 358250.12 | 30.02 s |
| city-60o-10d-s10 | alns-vehicles | 60 | 3 / 3 | 1 | 4 (-) | 379679.36 (-) | - | 4, 372665.62 | 30.02 s |
| city-60o-10d-s10 | ortools | 60 | 1 / 1 | 1 | 6 (-) | 391616.97 (-) | - | 6, 391616.97 | 30.02 s |
| city-60o-10d-s10 | ortools-vehicles | 60 | 1 / 1 | 1 | 5 (-) | 439613.01 (-) | - | 5, 439613.01 | 30.02 s |
| city-60o-10d-s2 | greedy | 60 | 1 / 1 | 0 | 5 (-) | 421472.76 (-) | - | 5, 421472.76 | 0.03 s |
| city-60o-10d-s2 | ls | 60 | 1 / 1 | 0 | 5 (-) | 386360.64 (-) | - | 5, 386360.64 | 0.29 s |
| city-60o-10d-s2 | alns | 60 | 3 / 3 | 0 | 4.7 (-) | 315942.79 (-) | - | 4, 302605.22 | 30.04 s |
| city-60o-10d-s2 | alns-vehicles | 60 | 3 / 3 | 0 | 4 (-) | 327798.58 (-) | - | 4, 321609.32 | 30.01 s |
| city-60o-10d-s2 | ortools | 60 | 1 / 1 | 0 | 5 (-) | 340413.92 (-) | - | 5, 340413.92 | 30.12 s |
| city-60o-10d-s2 | ortools-vehicles | 60 | 1 / 1 | 0 | 5 (-) | 341972.47 (-) | - | 5, 341972.47 | 30.10 s |
| city-60o-10d-s3 | greedy | 60 | 1 / 1 | 0 | 6 (-) | 469169.25 (-) | - | 6, 469169.25 | 0.03 s |
| city-60o-10d-s3 | ls | 60 | 1 / 1 | 0 | 6 (-) | 361748.64 (-) | - | 6, 361748.64 | 0.60 s |
| city-60o-10d-s3 | alns | 60 | 3 / 3 | 0 | 5.3 (-) | 336946.83 (-) | - | 5, 331938.71 | 30.01 s |
| city-60o-10d-s3 | alns-vehicles | 60 | 3 / 3 | 0 | 4 (-) | 342203.98 (-) | - | 4, 339988.30 | 30.02 s |
| city-60o-10d-s3 | ortools | 60 | 1 / 1 | 0 | 6 (-) | 382123.01 (-) | - | 6, 382123.01 | 30.03 s |
| city-60o-10d-s3 | ortools-vehicles | 60 | 1 / 1 | 0 | 5 (-) | 394355.44 (-) | - | 5, 394355.44 | 30.02 s |
| city-60o-10d-s4 | greedy | 60 | 1 / 1 | 0 | 5 (-) | 419157.26 (-) | - | 5, 419157.26 | 0.03 s |
| city-60o-10d-s4 | ls | 60 | 1 / 1 | 0 | 5 (-) | 379465.03 (-) | - | 5, 379465.03 | 0.26 s |
| city-60o-10d-s4 | alns | 60 | 3 / 3 | 0 | 4.3 (-) | 341267.52 (-) | - | 4, 338846.39 | 30.02 s |
| city-60o-10d-s4 | alns-vehicles | 60 | 3 / 3 | 0 | 4 (-) | 346109.53 (-) | - | 4, 342603.43 | 30.02 s |
| city-60o-10d-s4 | ortools | 60 | 1 / 1 | 0 | 5 (-) | 380941.18 (-) | - | 5, 380941.18 | 30.10 s |
| city-60o-10d-s4 | ortools-vehicles | 60 | 1 / 1 | 0 | 5 (-) | 364765.70 (-) | - | 5, 364765.70 | 30.02 s |
| city-60o-10d-s5 | greedy | 60 | 1 / 1 | 0 | 5 (-) | 433665.94 (-) | - | 5, 433665.94 | 0.03 s |
| city-60o-10d-s5 | ls | 60 | 1 / 1 | 0 | 5 (-) | 362554.69 (-) | - | 5, 362554.69 | 0.33 s |
| city-60o-10d-s5 | alns | 60 | 3 / 3 | 0 | 4.3 (-) | 331066.16 (-) | - | 4, 332235.77 | 30.02 s |
| city-60o-10d-s5 | alns-vehicles | 60 | 3 / 3 | 0 | 4 (-) | 336680.38 (-) | - | 4, 336278.48 | 30.03 s |
| city-60o-10d-s5 | ortools | 60 | 1 / 1 | 0 | 5 (-) | 367126.90 (-) | - | 5, 367126.90 | 30.02 s |
| city-60o-10d-s5 | ortools-vehicles | 60 | 1 / 1 | 0 | 5 (-) | 376426.38 (-) | - | 5, 376426.38 | 30.10 s |
| city-60o-10d-s6 | greedy | 60 | 1 / 1 | 0 | 6 (-) | 479495.45 (-) | - | 6, 479495.45 | 0.03 s |
| city-60o-10d-s6 | ls | 60 | 1 / 1 | 0 | 6 (-) | 367907.56 (-) | - | 6, 367907.56 | 0.40 s |
| city-60o-10d-s6 | alns | 60 | 3 / 3 | 0 | 5 (-) | 330726.42 (-) | - | 5, 327951.89 | 30.02 s |
| city-60o-10d-s6 | alns-vehicles | 60 | 3 / 3 | 0 | 4 (-) | 342043.54 (-) | - | 4, 328713.70 | 30.07 s |
| city-60o-10d-s6 | ortools | 60 | 1 / 1 | 0 | 5 (-) | 377946.57 (-) | - | 5, 377946.57 | 30.02 s |
| city-60o-10d-s6 | ortools-vehicles | 60 | 1 / 1 | 0 | 6 (-) | 398694.25 (-) | - | 6, 398694.25 | 30.02 s |
| city-60o-10d-s7 | greedy | 60 | 1 / 1 | 0 | 5 (-) | 439757.01 (-) | - | 5, 439757.01 | 0.03 s |
| city-60o-10d-s7 | ls | 60 | 1 / 1 | 0 | 5 (-) | 390217.93 (-) | - | 5, 390217.93 | 0.19 s |
| city-60o-10d-s7 | alns | 60 | 3 / 3 | 0 | 5 (-) | 345416.16 (-) | - | 4, 344489.32 | 30.01 s |
| city-60o-10d-s7 | alns-vehicles | 60 | 3 / 3 | 0 | 4 (-) | 361597.07 (-) | - | 4, 359064.24 | 30.03 s |
| city-60o-10d-s7 | ortools | 60 | 1 / 1 | 0 | 6 (-) | 394604.71 (-) | - | 6, 394604.71 | 30.02 s |
| city-60o-10d-s7 | ortools-vehicles | 60 | 1 / 1 | 0 | 5 (-) | 404846.21 (-) | - | 5, 404846.21 | 30.02 s |
| city-60o-10d-s8 | greedy | 60 | 1 / 1 | 0 | 6 (-) | 469620.55 (-) | - | 6, 469620.55 | 0.03 s |
| city-60o-10d-s8 | ls | 60 | 1 / 1 | 0 | 6 (-) | 416818.13 (-) | - | 6, 416818.13 | 0.27 s |
| city-60o-10d-s8 | alns | 60 | 3 / 3 | 0 | 6 (-) | 361467.63 (-) | - | 5, 359285.03 | 30.01 s |
| city-60o-10d-s8 | alns-vehicles | 60 | 3 / 3 | 0 | 4.7 (-) | 370510.28 (-) | - | 4, 394047.26 | 30.03 s |
| city-60o-10d-s8 | ortools | 60 | 1 / 1 | 0 | 5 (-) | 427514.27 (-) | - | 5, 427514.27 | 30.02 s |
| city-60o-10d-s8 | ortools-vehicles | 60 | 1 / 1 | 0 | 6 (-) | 440424.02 (-) | - | 6, 440424.02 | 30.02 s |
| city-60o-10d-s9 | greedy | 60 | 1 / 1 | 0 | 6 (-) | 473940.76 (-) | - | 6, 473940.76 | 0.03 s |
| city-60o-10d-s9 | ls | 60 | 1 / 1 | 0 | 6 (-) | 406762.43 (-) | - | 6, 406762.43 | 0.25 s |
| city-60o-10d-s9 | alns | 60 | 3 / 3 | 0 | 4.3 (-) | 330490.49 (-) | - | 4, 324235.23 | 30.00 s |
| city-60o-10d-s9 | alns-vehicles | 60 | 3 / 3 | 0 | 4 (-) | 338641.49 (-) | - | 4, 330470.59 | 30.01 s |
| city-60o-10d-s9 | ortools | 60 | 1 / 1 | 0 | 6 (-) | 384611.61 (-) | - | 6, 384611.61 | 30.02 s |
| city-60o-10d-s9 | ortools-vehicles | 60 | 1 / 1 | 0 | 5 (-) | 383441.49 (-) | - | 5, 383441.49 | 30.02 s |
