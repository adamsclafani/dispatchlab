# Benchmark: li-lim-100-greedy

Solvers: greedy. Seed 0. Time limit: none. dispatchlab 0.1.0.dev0.

Vehicles and distance are compared with the best known solution (BKS) where one is known. Li & Lim ranks solutions by vehicles first, then distance, so a distance gap is only a like-for-like comparison when the vehicle counts match.

Distances are in instance units: Euclidean units for Li & Lim, meters for dispatchlab problems. Runtimes are wall-clock seconds for the solve alone.

## Summary

| Solver | Instances | Feasible | Unassigned | Vehicles | BKS vehicles | Same vehicles as BKS | Mean distance gap | Runtime |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| greedy | 56 | 56 | 0 | 592 | 402 | 2 | +71.7% | 4.2 s |

## Per instance

| Instance | Solver | Orders | Feasible | Unassigned | Vehicles (BKS) | Distance (BKS) | Distance gap | Runtime |
| --- | --- | ---: | :---: | ---: | ---: | ---: | ---: | ---: |
| lc101 | greedy | 53 | yes | 0 | 10 (10) | 828.94 (828.94) | 0.0% | 0.01 s |
| lc102 | greedy | 53 | yes | 0 | 13 (10) | 1194.95 (828.94) | +44.2% | 0.02 s |
| lc103 | greedy | 52 | yes | 0 | 13 (9) | 1686.89 (1035.35) | +62.9% | 0.05 s |
| lc104 | greedy | 53 | yes | 0 | 11 (9) | 2075.06 (860.01) | +141.3% | 0.07 s |
| lc105 | greedy | 53 | yes | 0 | 13 (10) | 1216.89 (828.94) | +46.8% | 0.02 s |
| lc106 | greedy | 53 | yes | 0 | 13 (10) | 1435.17 (828.94) | +73.1% | 0.02 s |
| lc107 | greedy | 53 | yes | 0 | 11 (10) | 1039.55 (828.94) | +25.4% | 0.01 s |
| lc108 | greedy | 53 | yes | 0 | 12 (10) | 1538.73 (826.44) | +86.2% | 0.03 s |
| lc109 | greedy | 53 | yes | 0 | 10 (9) | 1574.84 (1000.6) | +57.4% | 0.03 s |
| lc201 | greedy | 51 | yes | 0 | 3 (3) | 591.56 (591.56) | 0.0% | 0.02 s |
| lc202 | greedy | 51 | yes | 0 | 4 (3) | 1106.12 (591.56) | +87.0% | 0.04 s |
| lc203 | greedy | 51 | yes | 0 | 5 (3) | 1598.97 (591.17) | +170.5% | 0.10 s |
| lc204 | greedy | 51 | yes | 0 | 5 (3) | 1549.78 (590.6) | +162.4% | 0.13 s |
| lc205 | greedy | 51 | yes | 0 | 4 (3) | 955.26 (588.88) | +62.2% | 0.02 s |
| lc206 | greedy | 51 | yes | 0 | 4 (3) | 807.49 (588.49) | +37.2% | 0.02 s |
| lc207 | greedy | 51 | yes | 0 | 4 (3) | 853.05 (588.29) | +45.0% | 0.02 s |
| lc208 | greedy | 51 | yes | 0 | 4 (3) | 1235.69 (588.32) | +110.0% | 0.05 s |
| lr101 | greedy | 53 | yes | 0 | 23 (19) | 2025.08 (1650.8) | +22.7% | 0.04 s |
| lr102 | greedy | 55 | yes | 0 | 21 (17) | 1889.26 (1487.57) | +27.0% | 0.05 s |
| lr103 | greedy | 52 | yes | 0 | 20 (13) | 2088.15 (1292.68) | +61.5% | 0.06 s |
| lr104 | greedy | 52 | yes | 0 | 14 (9) | 1731.54 (1013.39) | +70.9% | 0.05 s |
| lr105 | greedy | 53 | yes | 0 | 18 (14) | 1659.59 (1377.11) | +20.5% | 0.03 s |
| lr106 | greedy | 52 | yes | 0 | 17 (12) | 1752.96 (1252.62) | +39.9% | 0.04 s |
| lr107 | greedy | 52 | yes | 0 | 17 (10) | 1938.19 (1111.31) | +74.4% | 0.06 s |
| lr108 | greedy | 50 | yes | 0 | 17 (9) | 2058.85 (968.97) | +112.5% | 0.07 s |
| lr109 | greedy | 53 | yes | 0 | 19 (11) | 1948.05 (1208.96) | +61.1% | 0.04 s |
| lr110 | greedy | 52 | yes | 0 | 16 (10) | 1734.83 (1159.35) | +49.6% | 0.05 s |
| lr111 | greedy | 54 | yes | 0 | 16 (10) | 1822.10 (1108.9) | +64.3% | 0.05 s |
| lr112 | greedy | 53 | yes | 0 | 15 (9) | 1879.80 (1003.77) | +87.3% | 0.06 s |
| lr201 | greedy | 51 | yes | 0 | 7 (4) | 1656.56 (1253.23) | +32.2% | 0.07 s |
| lr202 | greedy | 50 | yes | 0 | 5 (3) | 1884.84 (1197.67) | +57.4% | 0.17 s |
| lr203 | greedy | 51 | yes | 0 | 5 (3) | 1951.45 (949.4) | +105.5% | 0.20 s |
| lr204 | greedy | 50 | yes | 0 | 4 (2) | 1594.81 (849.05) | +87.8% | 0.30 s |
| lr205 | greedy | 51 | yes | 0 | 5 (3) | 1770.65 (1054.02) | +68.0% | 0.09 s |
| lr206 | greedy | 50 | yes | 0 | 4 (3) | 1613.39 (931.63) | +73.2% | 0.12 s |
| lr207 | greedy | 51 | yes | 0 | 4 (2) | 1774.44 (903.06) | +96.5% | 0.20 s |
| lr208 | greedy | 50 | yes | 0 | 4 (2) | 1584.05 (734.85) | +115.6% | 0.26 s |
| lr209 | greedy | 51 | yes | 0 | 5 (3) | 1625.59 (930.59) | +74.7% | 0.11 s |
| lr210 | greedy | 51 | yes | 0 | 5 (3) | 1686.51 (964.22) | +74.9% | 0.08 s |
| lr211 | greedy | 50 | yes | 0 | 3 (2) | 1597.99 (911.52) | +75.3% | 0.15 s |
| lrc101 | greedy | 53 | yes | 0 | 19 (14) | 2188.14 (1708.8) | +28.1% | 0.03 s |
| lrc102 | greedy | 53 | yes | 0 | 19 (12) | 2362.65 (1558.07) | +51.6% | 0.04 s |
| lrc103 | greedy | 53 | yes | 0 | 17 (11) | 2012.06 (1258.74) | +59.8% | 0.05 s |
| lrc104 | greedy | 54 | yes | 0 | 16 (10) | 2214.58 (1128.4) | +96.3% | 0.06 s |
| lrc105 | greedy | 54 | yes | 0 | 21 (13) | 2401.79 (1637.62) | +46.7% | 0.04 s |
| lrc106 | greedy | 53 | yes | 0 | 18 (11) | 2117.52 (1424.73) | +48.6% | 0.04 s |
| lrc107 | greedy | 53 | yes | 0 | 20 (11) | 2648.45 (1230.14) | +115.3% | 0.05 s |
| lrc108 | greedy | 52 | yes | 0 | 16 (10) | 2032.05 (1147.43) | +77.1% | 0.04 s |
| lrc201 | greedy | 51 | yes | 0 | 5 (4) | 1803.64 (1406.94) | +28.2% | 0.05 s |
| lrc202 | greedy | 51 | yes | 0 | 5 (3) | 1903.82 (1374.27) | +38.5% | 0.06 s |
| lrc203 | greedy | 51 | yes | 0 | 5 (3) | 1932.38 (1089.07) | +77.4% | 0.12 s |
| lrc204 | greedy | 51 | yes | 0 | 4 (3) | 1923.94 (818.66) | +135.0% | 0.19 s |
| lrc205 | greedy | 51 | yes | 0 | 7 (4) | 2406.56 (1302.2) | +84.8% | 0.08 s |
| lrc206 | greedy | 51 | yes | 0 | 5 (3) | 1754.61 (1159.03) | +51.4% | 0.04 s |
| lrc207 | greedy | 51 | yes | 0 | 6 (3) | 2461.74 (1062.05) | +131.8% | 0.12 s |
| lrc208 | greedy | 51 | yes | 0 | 6 (3) | 2392.02 (852.76) | +180.5% | 0.17 s |
