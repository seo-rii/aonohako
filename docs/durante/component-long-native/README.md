# Longer native submissions on the shared Cloud Run clock

The released `component-startup-v1` passed **8 of 12** inputs against ordinary pinned Milan CPU time. The four misses were in two algorithms and went in opposite directions. Eight GCE medians reached 500 ms. Six of those eight passed. All 180 Cloud executions and 84 reference executions produced the registered output.

| Case | GCE CPU median (ms) | SDK estimate (ms) | SDK error | Raw worker error |
|---|---:|---:|---:|---:|
| coins-1 | 1097.85 | 675.45 | -38.48% | -21.50% |
| coins-2 | 2486.34 | 1513.51 | -39.13% | -22.88% |
| convolution-1 | 609.98 | 510.33 | -16.34% | +20.63% |
| convolution-2 | 1273.48 | 1140.19 | -10.47% | +19.36% |
| grid-1 | 230.66 | 316.10 | +37.05% | +86.91% |
| grid-2 | 274.32 | 421.21 | +53.55% | +113.00% |
| lcs-1 | 703.68 | 667.23 | -5.18% | +50.63% |
| lcs-2 | 1347.12 | 1292.83 | -4.03% | +48.76% |
| paths-1 | 576.11 | 437.08 | -24.13% | +16.59% |
| paths-2 | 1067.23 | 829.58 | -22.27% | +20.67% |
| wall-1 | 297.43 | 294.95 | -0.83% | +30.92% |
| wall-2 | 401.81 | 365.94 | -8.93% | +30.01% |

The median absolute SDK error was 19.30%, the nearest-rank p95 was 53.55%, and the maximum was 53.55%. The raw comparator passed 6/12. The median seven-trial GCE range divided by the corresponding case median was 1.36% and the maximum was 12.97%. The reference, SDK estimate and raw comparison for every case can be rebuilt from the stored receipts. [Results and all reference samples](results.json) · [Protocol](protocol.md)

## Time spent judging

The first five-worker SDK call took 92.42 s including boot calibration. The next eleven took 15.72–58.17 s. A cached call took a median of 8.64× the median duration of one ordinary target HTTP exchange for the same input (range 6.09–9.41×). Both measures include transport. The SDK launches each target three times on each of five workers. These ratios describe the multiworker ordinary-execution SDK. Direct Durante instrumentation has a different execution path.

## Reproduction

The public preregistration fixed all 12 requests, SDK sources, prices, seven-repeat CPU reference and every-case gate before either fleet started. The five Cloud services and revisions, GCE VM and boot disk have independent deletion receipts. To recompute the exact fractional estimates and verify the cleanup and output receipts, run the following command in this directory. [Registration](registration.json) · [Evidence hashes](evidence/sha256.json)

    python3 -B replay.py | cmp - results.json

The per-case ordinary exchange times and SDK caller times can also be replayed. [Latency results](latency.json)

    python3 -B latency.py | cmp - latency.json
