# Native contest submissions on the common Cloud Run clock

The frozen component-target-v2 clock passed **2 of 4** registered comparisons against ordinary GCE CPU time. Both Rice Hub estimates were short by more than 30%. All 60 Cloud Run executions and all 28 GCE executions returned the expected answer. These are original C++ and Rust solutions to the IOI 2011 Rice Hub and ICPC World Finals 2017 Money for Nothing problems, run on generated contest-format inputs. [Frozen protocol and artifact hashes](registration.json) · [Exact results](results.json)

| Submission | Pinned GCE CPU median (ms) | Cloud v2 (ms) | v2 error | Raw Cloud CPU (ms) | Raw error |
|---|---:|---:|---:|---:|---:|
| C++ Rice Hub | 5.241 | 3.410 | −34.93% | 5.921 | +12.97% |
| Rust Rice Hub | 3.264 | 2.209 | −32.33% | 3.765 | +15.35% |
| C++ Money for Nothing | 6.982 | 6.403 | −8.29% | 9.148 | +31.02% |
| Rust Money for Nothing | 4.709 | 3.536 | −24.91% | 5.383 | +14.31% |

C++ Rice Hub missed even against the fastest of seven ordinary runs (5.015 ms). Rust Rice Hub missed against six of seven. The two Money for Nothing estimates each passed against all seven. All four GCE medians are below 7 ms. This trial covers two problems, one input per problem, one Cloud fleet and one GCE boot. [Ordinary receipts](evidence/gce) · [Cloud Run receipts](evidence/cloud)

Across the previous 115 comparisons and these four, v2 passes **117/119**. Multiplying every estimate by a single new factor cannot make all 119 pass. C++ Rice Hub needs a multiplier of at least 1.07573, while a prior JVM KMP completion permits at most 1.01684. The smallest achievable worst absolute error under this adjustment is 32.54%. The prior comparisons include cases used to select the price. [Sensitivity calculation](score.py) · [Earlier KMP completion](../component-target-cutoff)

## Measurement and replay

For each case the same frozen executable and input ran three times on each of the first five Cloud Run workers and seven times on CPU 1 of an SMT-disabled AMD Milan VM. Each Cloud worker used the same 24 control programs and the SDK used the second smallest worker median. The raw column applies the same order statistic to unadjusted target-only CPU. The clock and raw comparator both execute the submitted ELF natively. The v2 column reports estimated CPU time for one execution. The SDK took 2.78–3.38 seconds of elapsed time per full 15-execution decision, including its requests. [Pre-enrollment public commit](https://github.com/seo-rii/aonohako/commit/56305c3bd58cba9c64f94b843c76f01304cacd35) · [Decision receipts](evidence/cloud/block-decisions.json)

Run from this directory with Python 3.10 or later in a full Aonohako checkout. To reproduce the executables, install the exact compilers from the registration and use a Durante checkout containing the registered commit.

    python3 -B score.py | diff - results.json
    python3 -B prepare.py /path/to/durante f37bba9c890f881f3dd3fd46617f15bed4c6a694 /tmp/named-targets.tar.gz
    cmp /tmp/named-targets.tar.gz targets.tar.gz

Independent API reads returned HTTP 404 for all five temporary Cloud Run services, all five revisions, the GCE VM and its boot disk after collection. [Cloud deletion receipts](evidence/cloud/independent-deletion.json) · [GCE deletion receipts](evidence/gce/independent-deletion.json)
