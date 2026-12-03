# Cloud Run CPU time against a matching Intel reference

On the 100 registered inputs, the median of three ordinary Cloud Run executions was within ±30% of the matching pinned Intel CPU time on **55/100** inputs. A single multiplier calibrated on 24 independent probes improved this to **94/100**. The six misses were all from the Rust grid solver, and the worst estimate exceeded its reference by **51.96%**. The registered 100/100 acceptance gate failed. [Protocol](protocol.md) · [Per-case results](results.json)

The Cloud Run worker and the GCE reference both reported Intel Xeon Platinum 8481C. On GCE, seven ordinary executions per input used CPU 1 on a private C3 VM with SMT disabled. The registered server and executable, stdin and stdout digests matched for all 700 reference executions. The first VM attempt stopped before collecting target times because its worker rejected the mismatched calibration profile. The amended acquisition ran the probes on a separate `standard-v1` worker on the same GCE boot and stopped it before launching the ordinary target worker. [GCE measurements and receipts](evidence)

| Runtime | Cases | First Cloud attempt vs. Intel | Cloud median vs. Intel | Probe-scaled median vs. Intel | Cloud median vs. Milan |
|---|---:|---:|---:|---:|---:|
| C++ | 20 | 14 | 14 | 20 | 14 |
| Rust | 20 | 14 | 14 | 14 | 0 |
| Java | 15 | 5 | 3 | 15 | 14 |
| Erlang | 15 | 15 | 15 | 15 | 15 |
| PyPy | 15 | 3 | 1 | 15 | 15 |
| Node.js | 15 | 6 | 8 | 15 | 14 |
| **All** | **100** | **57** | **55** | **94** | **72** |

The probe multiplier was **0.812387**, based on probes collected before the GCE target runs. Median absolute error against Intel fell from **25.74%** to **12.57%** after scaling. Each of the six scaled misses remained outside the allowed band for all seven reference samples. Across the 100 inputs, the median difference between each case's fastest and slowest reference, divided by its median, was **1.67%**. The largest such difference was **9.09%**. [Reference spread](evidence/spread.json)

Even choosing the multiplier after seeing all the target values leaves a minimum worst absolute error of **35.28%**. This bound comes from the extreme raw Cloud-to-GCE time ratios on `native-paths-6` and `native-grid-2`. Its scope is one shared scalar applied to the three-attempt Cloud median on this observed pair of workers. [Exact scale and case results](results.json)

## Reproduction

From this directory, run both replays with Python assertions enabled.

```sh
python3 -B cloud.py | cmp - cloud.json
python3 -B replay.py | cmp - results.json
```

The replay rechecks the evidence hashes, every round's order, worker identities, result bytes, CPU time and the instance and boot disk deletion receipts.
