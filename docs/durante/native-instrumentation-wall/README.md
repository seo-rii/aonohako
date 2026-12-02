# Ordinary and instrumented native execution on Cloud Run

Running the same C++ and Rust executables under the Aonohako Durante v13 diagnostic path increased median process wall time from **4.0–7.5 ms** to **40.5–66.5 ms** on these four short contest submissions. The HTTPS caller saw a smaller ratio because each request included uploading the executable and input and receiving the result. [48 timed runs](named/trials.jsonl.gz) · [Exact medians](results.json)

| Submission | Process wall, ordinary → v13 (ms) | Wall ratio | Backend execute, ordinary → v13 (ms) | HTTPS, ordinary → v13 (ms) |
|---|---:|---:|---:|---:|
| IOI Rice Hub, C++ | 5 → 58 | 11.60× | 72.0 → 142.0 | 197.2 → 285.9 |
| IOI Rice Hub, Rust | 4 → 40.5 | 10.13× | 57.2 → 109.8 | 176.0 → 226.2 |
| ICPC World Finals Money for Nothing, C++ | 7.5 → 66.5 | 8.87× | 70.9 → 146.4 | 196.1 → 290.1 |
| ICPC World Finals Money for Nothing, Rust | 5 → 45 | 9.00× | 57.0 → 109.1 | 199.7 → 255.8 |

Across the four inputs, the median of their ratios was 9.56× for process wall time, 9.20× for observed target CPU, 1.94× for backend execute time and 1.37× for the caller. All 48 timed runs and eight excluded warm-ups returned the expected stdout. Each cell is the median of six runs for that case and mode. The worker reports process wall time in whole milliseconds, so medians of an even number of runs can end in 0.5 ms. [Frozen schedule and settings](named/protocol.json) · [Warm-up receipts](named/warmups.jsonl.gz)

## Longer inputs

An earlier private Cloud Run worker ran the same engine on six inputs with three interleaved runs per mode. C++ and Rust Dijkstra and LCS took 68–312 ms when run natively. Their instrumented wall-time ratios ranged from **2.42× to 3.71×**. That cohort also included C++ Rice Hub (4 → 49 ms) and C++ Money for Nothing (7 → 62 ms). The two cohorts repeat the identical C++ executables and inputs for those cases. [Earlier protocol](algorithms/protocol.json) · [36 timed runs](algorithms/trials.jsonl.gz)

| Submission | Ordinary process wall (ms) | Durante v13 (ms) | Wall ratio |
|---|---:|---:|---:|
| Dijkstra, C++ | 68 | 182 | 2.68× |
| Dijkstra, Rust | 71 | 172 | 2.42× |
| LCS, C++ | 195 | 499 | 2.56× |
| LCS, Rust | 312 | 1,156 | 3.71× |

## Scope and replay

Each cohort used its own private Gen2 Cloud Run service in Seoul, one vCPU, 2 GiB, concurrency one, at most one instance and startup boost disabled. Within each cohort the same warm, CPU-affined judge process handled both modes. Each request launched a fresh target process. The named cohort used the identical compiled ELF and input bytes as the GCE clock-accuracy study. Its six pairs per case alternated which mode ran first and rotated the case order. Compilation, worker provisioning and the eight explicitly recorded warm-ups were excluded from its timings. [Named executable archive and accuracy trial](../component-named-native/) · [Worker identity](named/enrollment.json)

The instrumented mode uses Durante v13 with DynamoRIO 11.3, the x86-64-v2 profile, its ordinary instruction and REP clock and a generous budget. Each measurement was uninterrupted and completed with matching stdout. This Aonohako route returns an outer diagnostic status of `Container Initialization Failed` with verdict source `durante_complete`, alongside the completed inner execution record. Only the ordinary arm returned the judging verdict `Accepted`. Every metered receipt reports `integrity_verified=false` and marks its authority as diagnostic. The common native CPU clock and the optional latency-bound and memory-operand counters have separate execution paths. [Meter and installation receipts](named/trials.jsonl.gz)

Process wall covers the target invocation. The backend timer measures the local HTTP call to the judge's execute endpoint. The caller measures the entire external HTTPS operation. One warm worker per cohort limits conclusions about other Cloud Run placements, hardware, managed runtimes and cold starts. The original named replay failed when it tried to construct a two-argument Fraction from even-sample medians. Both independent offline replays reproduced the results from the original receipts after collection. Both services and their revisions returned 404 after cleanup. [Earlier deletion](algorithms/independent-deletion.json) · [Named deletion](named/independent-deletion.json)

Run from this directory with Python 3.10 or newer in a full Aonohako checkout.

    python3 -B score.py | diff - results.json
