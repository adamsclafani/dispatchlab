# Simulation: city-60-dynamic-policies

Policies: insert, periodic:30m, periodic:10m, arrival, periodic:10m,arrival, with 300 ALNS iterations per run. Delays: none; spread 0.2, incidents 0.05. Seeds 0 to 2. Parallel runs: 6. dispatchlab 0.1.0.dev0.

Every policy plans the orders known at the start of the day with ALNS, inserts new orders by cheapest insertion and rejects those that do not fit; they differ in when ALNS re-plans. A seed sets the delays and the solver, so policies on the same scenario and seed meet the same delays on the same legs.

## Summary

Means per simulated day. On time is the share of delivered orders whose pickup and delivery both started inside their windows. Lateness adds up, over all stops, how long after its window closed service started; worst is the largest single delay over all days. Distance vs insert is the mean change against insert on the same scenario, delays and seed. Decision time is wall-clock time spent deciding, per day; slowest is the longest single decision.

### Delays: none

| Policy | Days | Delivered | Rejected | On time | Lateness | Worst | Late breaks | Distance | vs insert | ALNS runs | Decision time | Slowest |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| insert | 30 | 60.0 | 0.0 | 100.0% | 0.0 min | 0.0 min | 0.0 | 461.9 km | 0.0% | 1.0 | 1.6 s | 2.14 s |
| periodic:30m | 30 | 60.0 | 0.0 | 100.0% | 0.0 min | 0.0 min | 0.0 | 391.9 km | -15.0% | 16.3 | 15.2 s | 3.58 s |
| periodic:10m | 30 | 60.0 | 0.0 | 100.0% | 0.0 min | 0.0 min | 0.0 | 378.6 km | -17.9% | 47.3 | 45.0 s | 3.22 s |
| arrival | 30 | 60.0 | 0.0 | 100.0% | 0.0 min | 0.0 min | 0.0 | 371.5 km | -19.3% | 30.5 | 40.9 s | 3.29 s |
| periodic:10m,arrival | 30 | 60.0 | 0.0 | 100.0% | 0.0 min | 0.0 min | 0.0 | 367.6 km | -20.2% | 77.7 | 83.7 s | 4.52 s |

### Delays: spread 0.2, incidents 0.05

| Policy | Days | Delivered | Rejected | On time | Lateness | Worst | Late breaks | Distance | vs insert | ALNS runs | Decision time | Slowest |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| insert | 30 | 60.0 | 0.0 | 79.3% | 259.6 min | 89.9 min | 0.0 | 463.9 km | 0.0% | 1.0 | 1.6 s | 2.10 s |
| periodic:30m | 30 | 60.0 | 0.0 | 84.4% | 147.3 min | 60.4 min | 0.0 | 387.2 km | -16.3% | 16.6 | 15.5 s | 3.20 s |
| periodic:10m | 30 | 60.0 | 0.0 | 84.5% | 140.8 min | 69.0 min | 0.0 | 383.9 km | -17.0% | 48.6 | 45.0 s | 3.30 s |
| arrival | 30 | 60.0 | 0.0 | 82.0% | 187.4 min | 83.7 min | 0.0 | 370.6 km | -19.8% | 30.5 | 41.8 s | 3.64 s |
| periodic:10m,arrival | 30 | 60.0 | 0.0 | 83.1% | 166.9 min | 83.3 min | 0.0 | 366.0 km | -20.8% | 78.1 | 86.5 s | 4.48 s |

## Per scenario

Means over seeds.

| Scenario | Delays | Policy | Delivered | On time | Lateness | Distance |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| city-60o-10d-s1 | none | insert | 60.0 | 100.0% | 0.0 min | 519.2 km |
| city-60o-10d-s1 | none | periodic:30m | 60.0 | 100.0% | 0.0 min | 412.1 km |
| city-60o-10d-s1 | none | periodic:10m | 60.0 | 100.0% | 0.0 min | 401.7 km |
| city-60o-10d-s1 | none | arrival | 60.0 | 100.0% | 0.0 min | 387.2 km |
| city-60o-10d-s1 | none | periodic:10m,arrival | 60.0 | 100.0% | 0.0 min | 391.8 km |
| city-60o-10d-s1 | spread 0.2, incidents 0.05 | insert | 60.0 | 77.8% | 295.5 min | 527.8 km |
| city-60o-10d-s1 | spread 0.2, incidents 0.05 | periodic:30m | 60.0 | 81.7% | 166.0 min | 403.6 km |
| city-60o-10d-s1 | spread 0.2, incidents 0.05 | periodic:10m | 60.0 | 84.4% | 188.9 min | 412.9 km |
| city-60o-10d-s1 | spread 0.2, incidents 0.05 | arrival | 60.0 | 83.3% | 188.0 min | 386.4 km |
| city-60o-10d-s1 | spread 0.2, incidents 0.05 | periodic:10m,arrival | 60.0 | 83.3% | 121.1 min | 390.8 km |
| city-60o-10d-s10 | none | insert | 60.0 | 100.0% | 0.0 min | 439.6 km |
| city-60o-10d-s10 | none | periodic:30m | 60.0 | 100.0% | 0.0 min | 373.4 km |
| city-60o-10d-s10 | none | periodic:10m | 60.0 | 100.0% | 0.0 min | 367.3 km |
| city-60o-10d-s10 | none | arrival | 60.0 | 100.0% | 0.0 min | 350.0 km |
| city-60o-10d-s10 | none | periodic:10m,arrival | 60.0 | 100.0% | 0.0 min | 339.7 km |
| city-60o-10d-s10 | spread 0.2, incidents 0.05 | insert | 60.0 | 88.9% | 79.5 min | 435.1 km |
| city-60o-10d-s10 | spread 0.2, incidents 0.05 | periodic:30m | 60.0 | 85.0% | 109.6 min | 376.0 km |
| city-60o-10d-s10 | spread 0.2, incidents 0.05 | periodic:10m | 60.0 | 78.3% | 204.7 min | 371.8 km |
| city-60o-10d-s10 | spread 0.2, incidents 0.05 | arrival | 60.0 | 76.7% | 239.2 min | 348.8 km |
| city-60o-10d-s10 | spread 0.2, incidents 0.05 | periodic:10m,arrival | 60.0 | 86.1% | 92.6 min | 351.0 km |
| city-60o-10d-s2 | none | insert | 60.0 | 100.0% | 0.0 min | 426.3 km |
| city-60o-10d-s2 | none | periodic:30m | 60.0 | 100.0% | 0.0 min | 376.0 km |
| city-60o-10d-s2 | none | periodic:10m | 60.0 | 100.0% | 0.0 min | 374.9 km |
| city-60o-10d-s2 | none | arrival | 60.0 | 100.0% | 0.0 min | 379.6 km |
| city-60o-10d-s2 | none | periodic:10m,arrival | 60.0 | 100.0% | 0.0 min | 376.6 km |
| city-60o-10d-s2 | spread 0.2, incidents 0.05 | insert | 60.0 | 80.6% | 139.8 min | 438.4 km |
| city-60o-10d-s2 | spread 0.2, incidents 0.05 | periodic:30m | 60.0 | 81.7% | 208.6 min | 380.0 km |
| city-60o-10d-s2 | spread 0.2, incidents 0.05 | periodic:10m | 60.0 | 85.0% | 99.6 min | 387.1 km |
| city-60o-10d-s2 | spread 0.2, incidents 0.05 | arrival | 60.0 | 79.4% | 174.1 min | 374.9 km |
| city-60o-10d-s2 | spread 0.2, incidents 0.05 | periodic:10m,arrival | 60.0 | 80.0% | 250.0 min | 371.5 km |
| city-60o-10d-s3 | none | insert | 60.0 | 100.0% | 0.0 min | 455.6 km |
| city-60o-10d-s3 | none | periodic:30m | 60.0 | 100.0% | 0.0 min | 385.5 km |
| city-60o-10d-s3 | none | periodic:10m | 60.0 | 100.0% | 0.0 min | 362.9 km |
| city-60o-10d-s3 | none | arrival | 60.0 | 100.0% | 0.0 min | 355.1 km |
| city-60o-10d-s3 | none | periodic:10m,arrival | 60.0 | 100.0% | 0.0 min | 357.1 km |
| city-60o-10d-s3 | spread 0.2, incidents 0.05 | insert | 60.0 | 77.2% | 246.0 min | 461.2 km |
| city-60o-10d-s3 | spread 0.2, incidents 0.05 | periodic:30m | 60.0 | 87.2% | 140.0 min | 363.1 km |
| city-60o-10d-s3 | spread 0.2, incidents 0.05 | periodic:10m | 60.0 | 83.9% | 127.2 min | 378.2 km |
| city-60o-10d-s3 | spread 0.2, incidents 0.05 | arrival | 60.0 | 79.4% | 198.5 min | 350.3 km |
| city-60o-10d-s3 | spread 0.2, incidents 0.05 | periodic:10m,arrival | 60.0 | 81.1% | 197.3 min | 353.2 km |
| city-60o-10d-s4 | none | insert | 60.0 | 100.0% | 0.0 min | 516.7 km |
| city-60o-10d-s4 | none | periodic:30m | 60.0 | 100.0% | 0.0 min | 454.1 km |
| city-60o-10d-s4 | none | periodic:10m | 60.0 | 100.0% | 0.0 min | 435.0 km |
| city-60o-10d-s4 | none | arrival | 60.0 | 100.0% | 0.0 min | 414.9 km |
| city-60o-10d-s4 | none | periodic:10m,arrival | 60.0 | 100.0% | 0.0 min | 411.6 km |
| city-60o-10d-s4 | spread 0.2, incidents 0.05 | insert | 60.0 | 80.0% | 307.5 min | 508.7 km |
| city-60o-10d-s4 | spread 0.2, incidents 0.05 | periodic:30m | 60.0 | 88.3% | 97.2 min | 449.8 km |
| city-60o-10d-s4 | spread 0.2, incidents 0.05 | periodic:10m | 60.0 | 88.9% | 106.7 min | 439.4 km |
| city-60o-10d-s4 | spread 0.2, incidents 0.05 | arrival | 60.0 | 80.0% | 151.3 min | 410.3 km |
| city-60o-10d-s4 | spread 0.2, incidents 0.05 | periodic:10m,arrival | 60.0 | 84.4% | 125.9 min | 393.1 km |
| city-60o-10d-s5 | none | insert | 60.0 | 100.0% | 0.0 min | 438.9 km |
| city-60o-10d-s5 | none | periodic:30m | 60.0 | 100.0% | 0.0 min | 385.3 km |
| city-60o-10d-s5 | none | periodic:10m | 60.0 | 100.0% | 0.0 min | 366.8 km |
| city-60o-10d-s5 | none | arrival | 60.0 | 100.0% | 0.0 min | 365.0 km |
| city-60o-10d-s5 | none | periodic:10m,arrival | 60.0 | 100.0% | 0.0 min | 348.1 km |
| city-60o-10d-s5 | spread 0.2, incidents 0.05 | insert | 60.0 | 83.9% | 136.5 min | 436.6 km |
| city-60o-10d-s5 | spread 0.2, incidents 0.05 | periodic:30m | 60.0 | 81.1% | 239.5 min | 387.6 km |
| city-60o-10d-s5 | spread 0.2, incidents 0.05 | periodic:10m | 60.0 | 79.4% | 179.7 min | 363.8 km |
| city-60o-10d-s5 | spread 0.2, incidents 0.05 | arrival | 60.0 | 85.6% | 171.2 min | 367.2 km |
| city-60o-10d-s5 | spread 0.2, incidents 0.05 | periodic:10m,arrival | 60.0 | 84.4% | 113.9 min | 351.5 km |
| city-60o-10d-s6 | none | insert | 60.0 | 100.0% | 0.0 min | 473.0 km |
| city-60o-10d-s6 | none | periodic:30m | 60.0 | 100.0% | 0.0 min | 366.5 km |
| city-60o-10d-s6 | none | periodic:10m | 60.0 | 100.0% | 0.0 min | 359.2 km |
| city-60o-10d-s6 | none | arrival | 60.0 | 100.0% | 0.0 min | 351.4 km |
| city-60o-10d-s6 | none | periodic:10m,arrival | 60.0 | 100.0% | 0.0 min | 350.8 km |
| city-60o-10d-s6 | spread 0.2, incidents 0.05 | insert | 60.0 | 73.9% | 422.2 min | 470.0 km |
| city-60o-10d-s6 | spread 0.2, incidents 0.05 | periodic:30m | 60.0 | 89.4% | 62.1 min | 370.0 km |
| city-60o-10d-s6 | spread 0.2, incidents 0.05 | periodic:10m | 60.0 | 82.8% | 158.6 min | 363.0 km |
| city-60o-10d-s6 | spread 0.2, incidents 0.05 | arrival | 60.0 | 87.2% | 95.7 min | 355.4 km |
| city-60o-10d-s6 | spread 0.2, incidents 0.05 | periodic:10m,arrival | 60.0 | 92.8% | 44.0 min | 349.6 km |
| city-60o-10d-s7 | none | insert | 60.0 | 100.0% | 0.0 min | 461.1 km |
| city-60o-10d-s7 | none | periodic:30m | 60.0 | 100.0% | 0.0 min | 394.2 km |
| city-60o-10d-s7 | none | periodic:10m | 60.0 | 100.0% | 0.0 min | 381.0 km |
| city-60o-10d-s7 | none | arrival | 60.0 | 100.0% | 0.0 min | 370.8 km |
| city-60o-10d-s7 | none | periodic:10m,arrival | 60.0 | 100.0% | 0.0 min | 376.0 km |
| city-60o-10d-s7 | spread 0.2, incidents 0.05 | insert | 60.0 | 86.7% | 130.1 min | 470.6 km |
| city-60o-10d-s7 | spread 0.2, incidents 0.05 | periodic:30m | 60.0 | 84.4% | 108.8 min | 382.3 km |
| city-60o-10d-s7 | spread 0.2, incidents 0.05 | periodic:10m | 60.0 | 88.9% | 122.2 min | 383.1 km |
| city-60o-10d-s7 | spread 0.2, incidents 0.05 | arrival | 60.0 | 82.8% | 140.3 min | 372.0 km |
| city-60o-10d-s7 | spread 0.2, incidents 0.05 | periodic:10m,arrival | 60.0 | 82.2% | 135.9 min | 373.5 km |
| city-60o-10d-s8 | none | insert | 60.0 | 100.0% | 0.0 min | 434.5 km |
| city-60o-10d-s8 | none | periodic:30m | 60.0 | 100.0% | 0.0 min | 388.1 km |
| city-60o-10d-s8 | none | periodic:10m | 60.0 | 100.0% | 0.0 min | 371.3 km |
| city-60o-10d-s8 | none | arrival | 60.0 | 100.0% | 0.0 min | 373.6 km |
| city-60o-10d-s8 | none | periodic:10m,arrival | 60.0 | 100.0% | 0.0 min | 367.0 km |
| city-60o-10d-s8 | spread 0.2, incidents 0.05 | insert | 60.0 | 70.0% | 513.9 min | 435.1 km |
| city-60o-10d-s8 | spread 0.2, incidents 0.05 | periodic:30m | 60.0 | 81.7% | 194.3 min | 381.6 km |
| city-60o-10d-s8 | spread 0.2, incidents 0.05 | periodic:10m | 60.0 | 88.9% | 59.7 min | 372.4 km |
| city-60o-10d-s8 | spread 0.2, incidents 0.05 | arrival | 60.0 | 83.9% | 258.6 min | 373.8 km |
| city-60o-10d-s8 | spread 0.2, incidents 0.05 | periodic:10m,arrival | 60.0 | 74.4% | 417.8 min | 366.4 km |
| city-60o-10d-s9 | none | insert | 60.0 | 100.0% | 0.0 min | 454.5 km |
| city-60o-10d-s9 | none | periodic:30m | 60.0 | 100.0% | 0.0 min | 384.0 km |
| city-60o-10d-s9 | none | periodic:10m | 59.7 | 100.0% | 0.0 min | 366.1 km |
| city-60o-10d-s9 | none | arrival | 60.0 | 100.0% | 0.0 min | 367.1 km |
| city-60o-10d-s9 | none | periodic:10m,arrival | 60.0 | 100.0% | 0.0 min | 357.3 km |
| city-60o-10d-s9 | spread 0.2, incidents 0.05 | insert | 60.0 | 74.4% | 325.1 min | 455.7 km |
| city-60o-10d-s9 | spread 0.2, incidents 0.05 | periodic:30m | 60.0 | 83.9% | 146.7 min | 377.7 km |
| city-60o-10d-s9 | spread 0.2, incidents 0.05 | periodic:10m | 59.7 | 84.9% | 160.7 min | 367.6 km |
| city-60o-10d-s9 | spread 0.2, incidents 0.05 | arrival | 60.0 | 81.7% | 257.5 min | 366.9 km |
| city-60o-10d-s9 | spread 0.2, incidents 0.05 | periodic:10m,arrival | 60.0 | 82.2% | 170.1 min | 359.3 km |
