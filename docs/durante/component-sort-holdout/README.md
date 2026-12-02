# Sorting and upper-bound queries on the common Cloud Run clock

The frozen component-target-v2 clock estimated all four submissions within ±30% of ordinary CPU time on the pinned Milan VM. Median absolute error was **4.90%**. The largest error was **+8.28%** for Erlang JIT. The v1 column applies its fixed price to the same measured launches. A positive error means the Cloud estimate was longer than the ordinary CPU median. [Exact results](results.json)

| Runtime | GCE CPU median (ms) | Cloud v2 (ms) | v2 error | v1 error |
|---|---:|---:|---:|---:|
| Erlang JIT | 446.914 | 483.937 | +8.28% | +11.06% |
| Java 21 | 444.308 | 462.024 | +3.99% | +6.65% |
| PyPy | 260.317 | 275.472 | +5.82% | +8.54% |
| Node | 172.230 | 176.978 | +2.76% | +5.39% |

The four programs each returned all 300,000 expected answers. The archive records 60 Cloud executions across the first five enrolled workers and 28 ordinary GCE executions. The five temporary Cloud Run services, their five revisions, the VM and its boot disk each returned HTTP 404 during independent deletion checks. This trial covers one algorithm at one size on one fresh fleet. [Cloud receipts](evidence/cloud) · [Pinned GCE receipts](evidence/gce)

## Protocol

Each unchanged Durante submission sorts 300,000 signed integers and reports the upper-bound rank of each of 300,000 queries. The deterministic input contains 6,233,203 bytes. The complete answer contains 1,988,945 bytes and fits the existing 2 MiB capture budget. The four submissions come from Durante commit 6362c6ef6aada323044b6c6e91839e9e494ecc2f and use its original generator and oracle. [Durante corpus](https://github.com/seo-rii/durante/tree/6362c6ef6aada323044b6c6e91839e9e494ecc2f/tests/contest/sort_bs)

The registration specified compiling each source once on the first enrolled Cloud Run worker and executing each artifact three times on each of the first five workers using the existing 24 boot controls, a 6,000 ms verdict limit and a 12,000 ms watchdog. Compare the public SDK result to the median of seven ordinary executions of the identical artifact on CPU 1 of an SMT-disabled AMD Milan Compute Engine VM. Qualification requires all four results to fall within ±30%. The case order, SDK commits, common prices, inputs and expected outputs were fixed before any target worker was enrolled. [Pre-enrollment registration](https://github.com/seo-rii/aonohako/commit/b02efd3af06912099803b9ce8ae14ea4b88bd1b2)

To regenerate the sealed archive and verify the recorded results, run these commands from this directory.

    python3 prepare.py /path/to/durante targets.tar.gz
    python3 score.py | diff - results.json
