# Benchmark: city-60-alns

Solvers: greedy, ls, alns, alns-vehicles, ortools, ortools-vehicles. Seeds 0 to 2. Time limit: 30.0. Parallel runs: 6. dispatchlab 0.1.0.

Vehicles and distance are compared with the best known solution (BKS) where one is known. Li & Lim ranks solutions by vehicles first, then distance, so a distance gap is only a like-for-like comparison when the vehicle counts match.

Distances are in instance units: Euclidean units for Li & Lim, meters for dispatchlab problems. Runtimes are wall-clock seconds for the solve alone.

## Summary

Solvers that use a seed ran once per seed; the others ran once. Columns are means over seeds. Gap range is the lowest and highest per-seed mean distance gap. Distance vs greedy is the mean change in distance per instance relative to greedy. Runtime is the total per seed.

| Solver | Seeds | Instances | Feasible runs | Unassigned | Vehicles | BKS vehicles | Same vehicles as BKS | Mean distance gap | Gap range | Distance vs greedy | Runtime |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| greedy | 1 | 10 | 10 / 10 | 1 | 51 | - | - | - | - | 0.0% | 0.4 s |
| ls | 1 | 10 | 10 / 10 | 1 | 53 | - | - | - | - | -18.2% | 5.3 s |
| alns | 3 | 10 | 30 / 30 | 1 | 48 | - | - | - | - | -28.6% | 300.1 s |
| alns-vehicles | 3 | 10 | 30 / 30 | 1 | 39.3 | - | - | - | - | -26.3% | 300.2 s |
| ortools | 1 | 10 | 10 / 10 | 1 | 48 | - | - | - | - | -24.9% | 300.4 s |
| ortools-vehicles | 1 | 10 | 10 / 10 | 1 | 41 | - | - | - | - | -21.9% | 300.4 s |

## Per instance

Means over seeds, and the best run by vehicles then distance.

| Instance | Solver | Orders | Feasible runs | Unassigned | Vehicles (BKS) | Distance (BKS) | Distance gap | Best run | Runtime |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| city-60o-10d-s1 | greedy | 60 | 1 / 1 | 0 | 5 (-) | 448850.98 (-) | - | 5, 448850.98 | 0.03 s |
| city-60o-10d-s1 | ls | 60 | 1 / 1 | 0 | 5 (-) | 370052.82 (-) | - | 5, 370052.82 | 0.41 s |
| city-60o-10d-s1 | alns | 60 | 3 / 3 | 0 | 5 (-) | 321484.22 (-) | - | 5, 312370.64 | 30.02 s |
| city-60o-10d-s1 | alns-vehicles | 60 | 3 / 3 | 0 | 4 (-) | 334190.68 (-) | - | 4, 318663.82 | 30.02 s |
| city-60o-10d-s1 | ortools | 60 | 1 / 1 | 0 | 5 (-) | 362942.61 (-) | - | 5, 362942.61 | 30.10 s |
| city-60o-10d-s1 | ortools-vehicles | 60 | 1 / 1 | 0 | 4 (-) | 383146.69 (-) | - | 4, 383146.69 | 30.10 s |
| city-60o-10d-s10 | greedy | 60 | 1 / 1 | 1 | 5 (-) | 493009.36 (-) | - | 5, 493009.36 | 0.04 s |
| city-60o-10d-s10 | ls | 60 | 1 / 1 | 1 | 5 (-) | 421094.89 (-) | - | 5, 421094.89 | 0.67 s |
| city-60o-10d-s10 | alns | 60 | 3 / 3 | 1 | 5 (-) | 353972.96 (-) | - | 5, 351337.47 | 30.01 s |
| city-60o-10d-s10 | alns-vehicles | 60 | 3 / 3 | 1 | 4 (-) | 371959.64 (-) | - | 4, 358410.16 | 30.02 s |
| city-60o-10d-s10 | ortools | 60 | 1 / 1 | 1 | 6 (-) | 377999.01 (-) | - | 6, 377999.01 | 30.03 s |
| city-60o-10d-s10 | ortools-vehicles | 60 | 1 / 1 | 1 | 4 (-) | 402876.00 (-) | - | 4, 402876.00 | 30.01 s |
| city-60o-10d-s2 | greedy | 60 | 1 / 1 | 0 | 5 (-) | 432999.03 (-) | - | 5, 432999.03 | 0.04 s |
| city-60o-10d-s2 | ls | 60 | 1 / 1 | 0 | 5 (-) | 338184.83 (-) | - | 5, 338184.83 | 0.52 s |
| city-60o-10d-s2 | alns | 60 | 3 / 3 | 0 | 4 (-) | 299643.83 (-) | - | 4, 295852.27 | 30.01 s |
| city-60o-10d-s2 | alns-vehicles | 60 | 3 / 3 | 0 | 4 (-) | 308779.50 (-) | - | 4, 296778.79 | 30.01 s |
| city-60o-10d-s2 | ortools | 60 | 1 / 1 | 0 | 4 (-) | 310370.95 (-) | - | 4, 310370.95 | 30.08 s |
| city-60o-10d-s2 | ortools-vehicles | 60 | 1 / 1 | 0 | 4 (-) | 317456.86 (-) | - | 4, 317456.86 | 30.09 s |
| city-60o-10d-s3 | greedy | 60 | 1 / 1 | 0 | 5 (-) | 480701.27 (-) | - | 5, 480701.27 | 0.04 s |
| city-60o-10d-s3 | ls | 60 | 1 / 1 | 0 | 6 (-) | 361141.72 (-) | - | 6, 361141.72 | 0.68 s |
| city-60o-10d-s3 | alns | 60 | 3 / 3 | 0 | 5.3 (-) | 328628.56 (-) | - | 4, 325432.43 | 30.01 s |
| city-60o-10d-s3 | alns-vehicles | 60 | 3 / 3 | 0 | 4 (-) | 335633.73 (-) | - | 4, 330829.50 | 30.01 s |
| city-60o-10d-s3 | ortools | 60 | 1 / 1 | 0 | 5 (-) | 344121.43 (-) | - | 5, 344121.43 | 30.01 s |
| city-60o-10d-s3 | ortools-vehicles | 60 | 1 / 1 | 0 | 4 (-) | 362632.03 (-) | - | 4, 362632.03 | 30.02 s |
| city-60o-10d-s4 | greedy | 60 | 1 / 1 | 0 | 4 (-) | 440487.55 (-) | - | 4, 440487.55 | 0.03 s |
| city-60o-10d-s4 | ls | 60 | 1 / 1 | 0 | 5 (-) | 371521.04 (-) | - | 5, 371521.04 | 0.71 s |
| city-60o-10d-s4 | alns | 60 | 3 / 3 | 0 | 4.3 (-) | 331431.63 (-) | - | 4, 327075.60 | 30.01 s |
| city-60o-10d-s4 | alns-vehicles | 60 | 3 / 3 | 0 | 3.3 (-) | 346295.78 (-) | - | 3, 349831.52 | 30.06 s |
| city-60o-10d-s4 | ortools | 60 | 1 / 1 | 0 | 5 (-) | 337174.06 (-) | - | 5, 337174.06 | 30.09 s |
| city-60o-10d-s4 | ortools-vehicles | 60 | 1 / 1 | 0 | 4 (-) | 327432.34 (-) | - | 4, 327432.34 | 30.01 s |
| city-60o-10d-s5 | greedy | 60 | 1 / 1 | 0 | 5 (-) | 433612.04 (-) | - | 5, 433612.04 | 0.04 s |
| city-60o-10d-s5 | ls | 60 | 1 / 1 | 0 | 5 (-) | 360260.21 (-) | - | 5, 360260.21 | 0.37 s |
| city-60o-10d-s5 | alns | 60 | 3 / 3 | 0 | 4 (-) | 319474.58 (-) | - | 4, 316815.57 | 30.02 s |
| city-60o-10d-s5 | alns-vehicles | 60 | 3 / 3 | 0 | 3.7 (-) | 331093.34 (-) | - | 3, 343103.61 | 30.01 s |
| city-60o-10d-s5 | ortools | 60 | 1 / 1 | 0 | 4 (-) | 316503.89 (-) | - | 4, 316503.89 | 30.01 s |
| city-60o-10d-s5 | ortools-vehicles | 60 | 1 / 1 | 0 | 4 (-) | 348517.22 (-) | - | 4, 348517.22 | 30.09 s |
| city-60o-10d-s6 | greedy | 60 | 1 / 1 | 0 | 5 (-) | 473787.12 (-) | - | 5, 473787.12 | 0.04 s |
| city-60o-10d-s6 | ls | 60 | 1 / 1 | 0 | 5 (-) | 365836.92 (-) | - | 5, 365836.92 | 0.56 s |
| city-60o-10d-s6 | alns | 60 | 3 / 3 | 0 | 5 (-) | 329309.16 (-) | - | 5, 325432.32 | 30.01 s |
| city-60o-10d-s6 | alns-vehicles | 60 | 3 / 3 | 0 | 4 (-) | 334082.86 (-) | - | 4, 323707.51 | 30.01 s |
| city-60o-10d-s6 | ortools | 60 | 1 / 1 | 0 | 5 (-) | 349417.72 (-) | - | 5, 349417.72 | 30.01 s |
| city-60o-10d-s6 | ortools-vehicles | 60 | 1 / 1 | 0 | 4 (-) | 349461.57 (-) | - | 4, 349461.57 | 30.01 s |
| city-60o-10d-s7 | greedy | 60 | 1 / 1 | 0 | 6 (-) | 481717.50 (-) | - | 6, 481717.50 | 0.05 s |
| city-60o-10d-s7 | ls | 60 | 1 / 1 | 0 | 6 (-) | 361980.39 (-) | - | 6, 361980.39 | 0.82 s |
| city-60o-10d-s7 | alns | 60 | 3 / 3 | 0 | 5 (-) | 343001.02 (-) | - | 5, 335313.68 | 30.02 s |
| city-60o-10d-s7 | alns-vehicles | 60 | 3 / 3 | 0 | 4 (-) | 347879.12 (-) | - | 4, 345723.41 | 30.01 s |
| city-60o-10d-s7 | ortools | 60 | 1 / 1 | 0 | 5 (-) | 352324.51 (-) | - | 5, 352324.51 | 30.01 s |
| city-60o-10d-s7 | ortools-vehicles | 60 | 1 / 1 | 0 | 4 (-) | 367392.78 (-) | - | 4, 367392.78 | 30.01 s |
| city-60o-10d-s8 | greedy | 60 | 1 / 1 | 0 | 6 (-) | 480958.36 (-) | - | 6, 480958.36 | 0.03 s |
| city-60o-10d-s8 | ls | 60 | 1 / 1 | 0 | 6 (-) | 440649.69 (-) | - | 6, 440649.69 | 0.21 s |
| city-60o-10d-s8 | alns | 60 | 3 / 3 | 0 | 5.7 (-) | 361900.95 (-) | - | 5, 366297.16 | 30.02 s |
| city-60o-10d-s8 | alns-vehicles | 60 | 3 / 3 | 0 | 4.7 (-) | 376016.07 (-) | - | 4, 380292.52 | 30.01 s |
| city-60o-10d-s8 | ortools | 60 | 1 / 1 | 0 | 5 (-) | 403259.36 (-) | - | 5, 403259.36 | 30.02 s |
| city-60o-10d-s8 | ortools-vehicles | 60 | 1 / 1 | 0 | 5 (-) | 416027.19 (-) | - | 5, 416027.19 | 30.01 s |
| city-60o-10d-s9 | greedy | 60 | 1 / 1 | 0 | 5 (-) | 474533.30 (-) | - | 5, 474533.30 | 0.04 s |
| city-60o-10d-s9 | ls | 60 | 1 / 1 | 0 | 5 (-) | 405691.08 (-) | - | 5, 405691.08 | 0.32 s |
| city-60o-10d-s9 | alns | 60 | 3 / 3 | 0 | 4.7 (-) | 324374.65 (-) | - | 4, 326411.57 | 30.01 s |
| city-60o-10d-s9 | alns-vehicles | 60 | 3 / 3 | 0 | 3.7 (-) | 331314.61 (-) | - | 3, 345629.58 | 30.01 s |
| city-60o-10d-s9 | ortools | 60 | 1 / 1 | 0 | 4 (-) | 334004.38 (-) | - | 4, 334004.38 | 30.01 s |
| city-60o-10d-s9 | ortools-vehicles | 60 | 1 / 1 | 0 | 4 (-) | 350894.56 (-) | - | 4, 350894.56 | 30.01 s |
