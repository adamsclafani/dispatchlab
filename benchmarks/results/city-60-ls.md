# Benchmark: city-60-ls

Solvers: greedy, ls, ls-best. Seed 0. Time limit: none. Parallel runs: 1. dispatchlab 0.1.0.

Vehicles and distance are compared with the best known solution (BKS) where one is known. Li & Lim ranks solutions by vehicles first, then distance, so a distance gap is only a like-for-like comparison when the vehicle counts match.

Distances are in instance units: Euclidean units for Li & Lim, meters for dispatchlab problems. Runtimes are wall-clock seconds for the solve alone.

## Summary

Distance vs greedy is the mean change in distance per instance relative to greedy.

| Solver | Instances | Feasible | Unassigned | Vehicles | BKS vehicles | Same vehicles as BKS | Mean distance gap | Distance vs greedy | Runtime |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| greedy | 10 | 10 | 1 | 51 | - | - | - | 0.0% | 0.2 s |
| ls | 10 | 10 | 1 | 53 | - | - | - | -18.2% | 3.6 s |
| ls-best | 10 | 10 | 1 | 51 | - | - | - | -18.6% | 4.8 s |

## Per instance

| Instance | Solver | Orders | Feasible | Unassigned | Vehicles (BKS) | Distance (BKS) | Distance gap | Runtime |
| --- | --- | ---: | :---: | ---: | ---: | ---: | ---: | ---: |
| city-60o-10d-s1 | greedy | 60 | yes | 0 | 5 (-) | 448850.98 (-) | - | 0.02 s |
| city-60o-10d-s1 | ls | 60 | yes | 0 | 5 (-) | 370052.82 (-) | - | 0.32 s |
| city-60o-10d-s1 | ls-best | 60 | yes | 0 | 5 (-) | 377491.89 (-) | - | 0.46 s |
| city-60o-10d-s10 | greedy | 60 | yes | 1 | 5 (-) | 493009.36 (-) | - | 0.02 s |
| city-60o-10d-s10 | ls | 60 | yes | 1 | 5 (-) | 421094.89 (-) | - | 0.44 s |
| city-60o-10d-s10 | ls-best | 60 | yes | 1 | 5 (-) | 417670.52 (-) | - | 0.58 s |
| city-60o-10d-s2 | greedy | 60 | yes | 0 | 5 (-) | 432999.03 (-) | - | 0.03 s |
| city-60o-10d-s2 | ls | 60 | yes | 0 | 5 (-) | 338184.83 (-) | - | 0.37 s |
| city-60o-10d-s2 | ls-best | 60 | yes | 0 | 5 (-) | 331011.00 (-) | - | 0.54 s |
| city-60o-10d-s3 | greedy | 60 | yes | 0 | 5 (-) | 480701.27 (-) | - | 0.03 s |
| city-60o-10d-s3 | ls | 60 | yes | 0 | 6 (-) | 361141.72 (-) | - | 0.46 s |
| city-60o-10d-s3 | ls-best | 60 | yes | 0 | 5 (-) | 364791.81 (-) | - | 0.55 s |
| city-60o-10d-s4 | greedy | 60 | yes | 0 | 4 (-) | 440487.55 (-) | - | 0.02 s |
| city-60o-10d-s4 | ls | 60 | yes | 0 | 5 (-) | 371521.04 (-) | - | 0.49 s |
| city-60o-10d-s4 | ls-best | 60 | yes | 0 | 4 (-) | 384259.92 (-) | - | 0.45 s |
| city-60o-10d-s5 | greedy | 60 | yes | 0 | 5 (-) | 433612.04 (-) | - | 0.02 s |
| city-60o-10d-s5 | ls | 60 | yes | 0 | 5 (-) | 360260.21 (-) | - | 0.27 s |
| city-60o-10d-s5 | ls-best | 60 | yes | 0 | 5 (-) | 350113.12 (-) | - | 0.47 s |
| city-60o-10d-s6 | greedy | 60 | yes | 0 | 5 (-) | 473787.12 (-) | - | 0.02 s |
| city-60o-10d-s6 | ls | 60 | yes | 0 | 5 (-) | 365836.92 (-) | - | 0.40 s |
| city-60o-10d-s6 | ls-best | 60 | yes | 0 | 5 (-) | 356544.26 (-) | - | 0.53 s |
| city-60o-10d-s7 | greedy | 60 | yes | 0 | 6 (-) | 481717.50 (-) | - | 0.02 s |
| city-60o-10d-s7 | ls | 60 | yes | 0 | 6 (-) | 361980.39 (-) | - | 0.52 s |
| city-60o-10d-s7 | ls-best | 60 | yes | 0 | 6 (-) | 381577.93 (-) | - | 0.48 s |
| city-60o-10d-s8 | greedy | 60 | yes | 0 | 6 (-) | 480958.36 (-) | - | 0.02 s |
| city-60o-10d-s8 | ls | 60 | yes | 0 | 6 (-) | 440649.69 (-) | - | 0.14 s |
| city-60o-10d-s8 | ls-best | 60 | yes | 0 | 6 (-) | 428249.79 (-) | - | 0.26 s |
| city-60o-10d-s9 | greedy | 60 | yes | 0 | 5 (-) | 474533.30 (-) | - | 0.03 s |
| city-60o-10d-s9 | ls | 60 | yes | 0 | 5 (-) | 405691.08 (-) | - | 0.22 s |
| city-60o-10d-s9 | ls-best | 60 | yes | 0 | 5 (-) | 386341.91 (-) | - | 0.47 s |
