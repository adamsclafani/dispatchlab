# Simulation: city-60-dynamic-policies

Policies: insert, periodic:30m, periodic:10m, arrival, periodic:10m,arrival, with 300 ALNS iterations per run. Delays: none; spread 0.2, incidents 0.05. Seeds 0 to 2. Parallel runs: 6. dispatchlab 0.1.0.

Every policy plans the orders known at the start of the day with ALNS, inserts new orders by cheapest insertion and rejects those that do not fit; they differ in when ALNS re-plans. A seed sets the delays and the solver, so policies on the same scenario and seed meet the same delays on the same legs.

## Summary

Means per simulated day. On time is the share of delivered orders whose pickup and delivery both started inside their windows. Lateness adds up, over all stops, how long after its window closed service started; worst is the largest single delay over all days. Distance vs insert is the mean change against insert on the same scenario, delays and seed. Decision time is wall-clock time spent deciding, per day; slowest is the longest single decision.

### Delays: none

| Policy | Days | Delivered | Rejected | On time | Lateness | Worst | Late breaks | Distance | vs insert | ALNS runs | Decision time | Slowest |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| insert | 30 | 60.0 | 0.0 | 100.0% | 0.0 min | 0.0 min | 0.0 | 456.2 km | 0.0% | 1.0 | 2.0 s | 2.52 s |
| periodic:30m | 30 | 60.0 | 0.0 | 100.0% | 0.0 min | 0.0 min | 0.0 | 387.9 km | -14.9% | 16.1 | 18.8 s | 4.03 s |
| periodic:10m | 30 | 60.0 | 0.0 | 100.0% | 0.0 min | 0.0 min | 0.0 | 375.6 km | -17.5% | 47.7 | 55.5 s | 3.77 s |
| arrival | 30 | 60.0 | 0.0 | 100.0% | 0.0 min | 0.0 min | 0.0 | 365.6 km | -19.7% | 30.5 | 51.3 s | 3.79 s |
| periodic:10m,arrival | 30 | 60.0 | 0.0 | 100.0% | 0.0 min | 0.0 min | 0.0 | 363.3 km | -20.2% | 77.5 | 106.5 s | 3.63 s |

### Delays: spread 0.2, incidents 0.05

| Policy | Days | Delivered | Rejected | On time | Lateness | Worst | Late breaks | Distance | vs insert | ALNS runs | Decision time | Slowest |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| insert | 30 | 60.0 | 0.0 | 79.3% | 252.0 min | 89.1 min | 0.2 | 459.9 km | 0.0% | 1.0 | 2.0 s | 2.45 s |
| periodic:30m | 30 | 60.0 | 0.0 | 84.8% | 129.1 min | 57.7 min | 0.1 | 386.5 km | -15.8% | 16.7 | 19.8 s | 3.88 s |
| periodic:10m | 30 | 60.0 | 0.0 | 82.3% | 164.6 min | 86.6 min | 0.2 | 373.0 km | -18.7% | 48.4 | 58.2 s | 4.30 s |
| arrival | 30 | 60.0 | 0.0 | 83.8% | 147.0 min | 73.1 min | 0.1 | 367.0 km | -20.0% | 30.5 | 52.2 s | 3.72 s |
| periodic:10m,arrival | 30 | 60.0 | 0.0 | 81.8% | 157.7 min | 62.2 min | 0.1 | 364.9 km | -20.4% | 78.4 | 107.5 s | 4.17 s |

## Per scenario

Means over seeds.

| Scenario | Delays | Policy | Delivered | On time | Lateness | Distance |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| city-60o-10d-s1 | none | insert | 60.0 | 100.0% | 0.0 min | 506.9 km |
| city-60o-10d-s1 | none | periodic:30m | 60.0 | 100.0% | 0.0 min | 430.8 km |
| city-60o-10d-s1 | none | periodic:10m | 60.0 | 100.0% | 0.0 min | 400.7 km |
| city-60o-10d-s1 | none | arrival | 60.0 | 100.0% | 0.0 min | 395.5 km |
| city-60o-10d-s1 | none | periodic:10m,arrival | 60.0 | 100.0% | 0.0 min | 392.9 km |
| city-60o-10d-s1 | spread 0.2, incidents 0.05 | insert | 60.0 | 88.9% | 109.0 min | 517.4 km |
| city-60o-10d-s1 | spread 0.2, incidents 0.05 | periodic:30m | 60.0 | 87.2% | 122.2 min | 427.2 km |
| city-60o-10d-s1 | spread 0.2, incidents 0.05 | periodic:10m | 60.0 | 82.8% | 240.4 min | 405.4 km |
| city-60o-10d-s1 | spread 0.2, incidents 0.05 | arrival | 60.0 | 80.6% | 256.8 min | 400.2 km |
| city-60o-10d-s1 | spread 0.2, incidents 0.05 | periodic:10m,arrival | 60.0 | 82.2% | 97.5 min | 389.8 km |
| city-60o-10d-s10 | none | insert | 60.0 | 100.0% | 0.0 min | 437.9 km |
| city-60o-10d-s10 | none | periodic:30m | 60.0 | 100.0% | 0.0 min | 362.5 km |
| city-60o-10d-s10 | none | periodic:10m | 60.0 | 100.0% | 0.0 min | 356.4 km |
| city-60o-10d-s10 | none | arrival | 60.0 | 100.0% | 0.0 min | 357.7 km |
| city-60o-10d-s10 | none | periodic:10m,arrival | 60.0 | 100.0% | 0.0 min | 340.5 km |
| city-60o-10d-s10 | spread 0.2, incidents 0.05 | insert | 60.0 | 68.9% | 450.0 min | 456.4 km |
| city-60o-10d-s10 | spread 0.2, incidents 0.05 | periodic:30m | 60.0 | 80.6% | 145.2 min | 369.6 km |
| city-60o-10d-s10 | spread 0.2, incidents 0.05 | periodic:10m | 60.0 | 85.0% | 150.7 min | 360.2 km |
| city-60o-10d-s10 | spread 0.2, incidents 0.05 | arrival | 60.0 | 88.3% | 77.8 min | 360.1 km |
| city-60o-10d-s10 | spread 0.2, incidents 0.05 | periodic:10m,arrival | 60.0 | 78.9% | 190.8 min | 346.4 km |
| city-60o-10d-s2 | none | insert | 60.0 | 100.0% | 0.0 min | 433.8 km |
| city-60o-10d-s2 | none | periodic:30m | 60.0 | 100.0% | 0.0 min | 367.8 km |
| city-60o-10d-s2 | none | periodic:10m | 60.0 | 100.0% | 0.0 min | 367.4 km |
| city-60o-10d-s2 | none | arrival | 60.0 | 100.0% | 0.0 min | 364.4 km |
| city-60o-10d-s2 | none | periodic:10m,arrival | 60.0 | 100.0% | 0.0 min | 366.0 km |
| city-60o-10d-s2 | spread 0.2, incidents 0.05 | insert | 60.0 | 79.4% | 155.0 min | 428.7 km |
| city-60o-10d-s2 | spread 0.2, incidents 0.05 | periodic:30m | 60.0 | 87.2% | 126.7 min | 385.6 km |
| city-60o-10d-s2 | spread 0.2, incidents 0.05 | periodic:10m | 60.0 | 81.7% | 176.4 min | 377.8 km |
| city-60o-10d-s2 | spread 0.2, incidents 0.05 | arrival | 60.0 | 77.2% | 182.9 min | 366.9 km |
| city-60o-10d-s2 | spread 0.2, incidents 0.05 | periodic:10m,arrival | 60.0 | 83.9% | 116.5 min | 365.7 km |
| city-60o-10d-s3 | none | insert | 60.0 | 100.0% | 0.0 min | 429.9 km |
| city-60o-10d-s3 | none | periodic:30m | 60.0 | 100.0% | 0.0 min | 371.5 km |
| city-60o-10d-s3 | none | periodic:10m | 60.0 | 100.0% | 0.0 min | 362.9 km |
| city-60o-10d-s3 | none | arrival | 60.0 | 100.0% | 0.0 min | 348.7 km |
| city-60o-10d-s3 | none | periodic:10m,arrival | 60.0 | 100.0% | 0.0 min | 345.6 km |
| city-60o-10d-s3 | spread 0.2, incidents 0.05 | insert | 60.0 | 76.7% | 288.5 min | 441.6 km |
| city-60o-10d-s3 | spread 0.2, incidents 0.05 | periodic:30m | 60.0 | 85.6% | 82.1 min | 364.7 km |
| city-60o-10d-s3 | spread 0.2, incidents 0.05 | periodic:10m | 60.0 | 78.3% | 221.4 min | 352.8 km |
| city-60o-10d-s3 | spread 0.2, incidents 0.05 | arrival | 60.0 | 77.8% | 180.9 min | 353.4 km |
| city-60o-10d-s3 | spread 0.2, incidents 0.05 | periodic:10m,arrival | 60.0 | 72.8% | 286.5 min | 365.3 km |
| city-60o-10d-s4 | none | insert | 60.0 | 100.0% | 0.0 min | 493.8 km |
| city-60o-10d-s4 | none | periodic:30m | 60.0 | 100.0% | 0.0 min | 432.2 km |
| city-60o-10d-s4 | none | periodic:10m | 60.0 | 100.0% | 0.0 min | 431.1 km |
| city-60o-10d-s4 | none | arrival | 60.0 | 100.0% | 0.0 min | 404.0 km |
| city-60o-10d-s4 | none | periodic:10m,arrival | 60.0 | 100.0% | 0.0 min | 406.0 km |
| city-60o-10d-s4 | spread 0.2, incidents 0.05 | insert | 60.0 | 85.0% | 194.3 min | 510.6 km |
| city-60o-10d-s4 | spread 0.2, incidents 0.05 | periodic:30m | 60.0 | 87.2% | 92.7 min | 443.5 km |
| city-60o-10d-s4 | spread 0.2, incidents 0.05 | periodic:10m | 60.0 | 82.8% | 119.0 min | 421.0 km |
| city-60o-10d-s4 | spread 0.2, incidents 0.05 | arrival | 60.0 | 92.8% | 31.0 min | 412.0 km |
| city-60o-10d-s4 | spread 0.2, incidents 0.05 | periodic:10m,arrival | 60.0 | 89.4% | 57.1 min | 401.5 km |
| city-60o-10d-s5 | none | insert | 60.0 | 100.0% | 0.0 min | 441.2 km |
| city-60o-10d-s5 | none | periodic:30m | 60.0 | 100.0% | 0.0 min | 388.2 km |
| city-60o-10d-s5 | none | periodic:10m | 60.0 | 100.0% | 0.0 min | 358.1 km |
| city-60o-10d-s5 | none | arrival | 60.0 | 100.0% | 0.0 min | 359.7 km |
| city-60o-10d-s5 | none | periodic:10m,arrival | 60.0 | 100.0% | 0.0 min | 354.8 km |
| city-60o-10d-s5 | spread 0.2, incidents 0.05 | insert | 60.0 | 84.4% | 132.8 min | 438.1 km |
| city-60o-10d-s5 | spread 0.2, incidents 0.05 | periodic:30m | 60.0 | 81.7% | 171.8 min | 375.1 km |
| city-60o-10d-s5 | spread 0.2, incidents 0.05 | periodic:10m | 60.0 | 75.6% | 229.3 min | 356.9 km |
| city-60o-10d-s5 | spread 0.2, incidents 0.05 | arrival | 60.0 | 83.3% | 215.1 min | 350.0 km |
| city-60o-10d-s5 | spread 0.2, incidents 0.05 | periodic:10m,arrival | 60.0 | 81.1% | 103.3 min | 352.6 km |
| city-60o-10d-s6 | none | insert | 60.0 | 100.0% | 0.0 min | 458.5 km |
| city-60o-10d-s6 | none | periodic:30m | 60.0 | 100.0% | 0.0 min | 374.2 km |
| city-60o-10d-s6 | none | periodic:10m | 60.0 | 100.0% | 0.0 min | 365.0 km |
| city-60o-10d-s6 | none | arrival | 60.0 | 100.0% | 0.0 min | 350.3 km |
| city-60o-10d-s6 | none | periodic:10m,arrival | 60.0 | 100.0% | 0.0 min | 347.3 km |
| city-60o-10d-s6 | spread 0.2, incidents 0.05 | insert | 60.0 | 75.0% | 488.7 min | 465.0 km |
| city-60o-10d-s6 | spread 0.2, incidents 0.05 | periodic:30m | 60.0 | 86.7% | 125.8 min | 359.1 km |
| city-60o-10d-s6 | spread 0.2, incidents 0.05 | periodic:10m | 60.0 | 86.7% | 135.9 min | 360.0 km |
| city-60o-10d-s6 | spread 0.2, incidents 0.05 | arrival | 60.0 | 86.1% | 107.4 min | 346.3 km |
| city-60o-10d-s6 | spread 0.2, incidents 0.05 | periodic:10m,arrival | 60.0 | 84.4% | 188.9 min | 352.1 km |
| city-60o-10d-s7 | none | insert | 60.0 | 100.0% | 0.0 min | 489.8 km |
| city-60o-10d-s7 | none | periodic:30m | 60.0 | 100.0% | 0.0 min | 394.3 km |
| city-60o-10d-s7 | none | periodic:10m | 60.0 | 100.0% | 0.0 min | 375.8 km |
| city-60o-10d-s7 | none | arrival | 60.0 | 100.0% | 0.0 min | 365.2 km |
| city-60o-10d-s7 | none | periodic:10m,arrival | 60.0 | 100.0% | 0.0 min | 361.6 km |
| city-60o-10d-s7 | spread 0.2, incidents 0.05 | insert | 60.0 | 90.0% | 91.0 min | 480.0 km |
| city-60o-10d-s7 | spread 0.2, incidents 0.05 | periodic:30m | 60.0 | 87.8% | 87.3 min | 385.0 km |
| city-60o-10d-s7 | spread 0.2, incidents 0.05 | periodic:10m | 60.0 | 81.7% | 168.8 min | 376.9 km |
| city-60o-10d-s7 | spread 0.2, incidents 0.05 | arrival | 60.0 | 88.9% | 94.7 min | 369.5 km |
| city-60o-10d-s7 | spread 0.2, incidents 0.05 | periodic:10m,arrival | 60.0 | 88.9% | 84.1 min | 367.1 km |
| city-60o-10d-s8 | none | insert | 60.0 | 100.0% | 0.0 min | 447.7 km |
| city-60o-10d-s8 | none | periodic:30m | 60.0 | 100.0% | 0.0 min | 387.0 km |
| city-60o-10d-s8 | none | periodic:10m | 60.0 | 100.0% | 0.0 min | 372.4 km |
| city-60o-10d-s8 | none | arrival | 60.0 | 100.0% | 0.0 min | 356.7 km |
| city-60o-10d-s8 | none | periodic:10m,arrival | 60.0 | 100.0% | 0.0 min | 363.6 km |
| city-60o-10d-s8 | spread 0.2, incidents 0.05 | insert | 60.0 | 64.4% | 435.6 min | 440.0 km |
| city-60o-10d-s8 | spread 0.2, incidents 0.05 | periodic:30m | 60.0 | 89.4% | 76.4 min | 383.7 km |
| city-60o-10d-s8 | spread 0.2, incidents 0.05 | periodic:10m | 60.0 | 84.4% | 109.1 min | 365.5 km |
| city-60o-10d-s8 | spread 0.2, incidents 0.05 | arrival | 60.0 | 83.9% | 164.4 min | 356.2 km |
| city-60o-10d-s8 | spread 0.2, incidents 0.05 | periodic:10m,arrival | 60.0 | 84.4% | 132.8 min | 357.0 km |
| city-60o-10d-s9 | none | insert | 59.7 | 100.0% | 0.0 min | 421.9 km |
| city-60o-10d-s9 | none | periodic:30m | 59.7 | 100.0% | 0.0 min | 370.6 km |
| city-60o-10d-s9 | none | periodic:10m | 60.0 | 100.0% | 0.0 min | 365.8 km |
| city-60o-10d-s9 | none | arrival | 60.0 | 100.0% | 0.0 min | 353.3 km |
| city-60o-10d-s9 | none | periodic:10m,arrival | 60.0 | 100.0% | 0.0 min | 354.9 km |
| city-60o-10d-s9 | spread 0.2, incidents 0.05 | insert | 59.7 | 79.9% | 174.9 min | 421.1 km |
| city-60o-10d-s9 | spread 0.2, incidents 0.05 | periodic:30m | 59.7 | 74.3% | 261.3 min | 371.5 km |
| city-60o-10d-s9 | spread 0.2, incidents 0.05 | periodic:10m | 60.0 | 83.9% | 95.0 min | 353.3 km |
| city-60o-10d-s9 | spread 0.2, incidents 0.05 | arrival | 60.0 | 79.4% | 158.6 min | 355.9 km |
| city-60o-10d-s9 | spread 0.2, incidents 0.05 | periodic:10m,arrival | 60.0 | 72.2% | 319.7 min | 351.4 km |
