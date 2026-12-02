# Long managed-runtime algorithm inputs

**All 24 local executions produced the registered stdout.** The eight three-run median CPU times range from 429.650 ms to 2,790.559 ms on one AMD EPYC 7B12 logical CPU. The earlier 24-target panel's pinned GCE medians ranged from 24.652 to 241.707 ms. The two measurements used different hosts and inputs. [Three native samples per case](local.json) · [Earlier pinned GCE panel](../new-algorithm-milan/)

| Runtime | Wide subset sum, median CPU | Euler trails, median CPU | Peak process RSS across both inputs |
| --- | ---: | ---: | ---: |
| OpenJDK 17.0.21.1 | 895.695 ms | 575.330 ms | 174.8 MiB |
| Erlang/OTP 25, ERTS 13.1.5 | 927.323 ms | 2,790.559 ms | 944.6 MiB |
| PyPy 7.3.11 | 429.650 ms | 885.518 ms | 308.1 MiB |
| Node.js 24.22.1 | 714.735 ms | 1,058.112 ms | 318.8 MiB |

Linux pinned each measured process to logical CPU 1. The results include runtime startup and record user and system CPU separately. There are no Cloud Run or GCE observations for this extension in these files.


Eight native targets run the four existing JVM, Erlang/OTP, PyPy and Node.js programs on two longer inputs. Each target starts a fresh language VM, consumes one stdin and produces one verified answer. Both inputs and sizes are identical across runtimes. The program files come directly from the existing sealed archive. These fixtures extend local execution-time coverage for a later common-clock comparison. [Registration and hashes](registration.json) · [Original submissions and independent oracles](../managed-algorithms/)

The subset-sum input has a capacity of 2,074,624 and 2,050 items. The 2,048 positive, admissible weights share a divisor of 128. Each makes a previously unreachable maximum reachable. The other items are zero and above capacity. The 1,024 queries include attainable and unattainable multiples, points between multiples, the capacity boundary and an out-of-range value. The independent descending scalar DP solves the exactly equivalent instance after division. Off-lattice queries produce zero. The wider original instance still requires the submitted Java, Erlang, PyPy and JavaScript bitsets to shift and merge real reachable states.

The Euler-trail input contains 924 graphs from 132 independently generated batches. The registered graphs contain 1,273,382 edges in total and use 771 to 1,152 vertices per graph. Each original generator call creates new shuffled edges for connected cycles, open trails, disconnected components, loops, and multi-edges. The panel also shuffles the order of those graphs within each batch. The existing independent oracle constructs a trail and checks its traversed edge multiset. The combined output contains 528 yes and 396 no answers. [Deterministic generator](long_cases.py)

The first sizing run used the same weights before normalization and a stride of 1,024. OTP reached 7,117 MiB RSS on that wider bitset, above the earlier worker’s 2 GiB memory allocation. All four runtimes therefore use the reduced stride of 128 in this registration. Euler inputs retained their original hashes. The three CPU samples were collected afresh for all eight final targets. [Sizing observations](sizing-pilot.json) · [Pilot generator](https://github.com/seo-rii/aonohako/commit/569725bbc45f8005d1f1c5a8adcc6e46f5271e02)

## Reproduce

From this directory, run the following commands on Linux. The native measurement takes the child user plus system CPU time from `wait4`; compile time and oracle generation are outside the measurement. Each VM starts three times in a deterministic interleaved schedule, each time in a single process invocation for the entire problem. The CPU affinity is inherited by its threads and any runtime helpers. By default the driver selects the lowest available logical CPU. Select another available CPU with `--cpu`. Supply native launchers with `--java`, `--erl`, `--pypy`, or `--node`.

```sh
python3 -B long_cases.py --export /tmp/long-managed-panel
python3 -B measure.py --out /tmp/new-long-managed.json
python3 -B measure.py --replay /tmp/new-long-managed.json
python3 -B measure.py
python3 -B -m unittest test_long_cases
```

The export and measurement output must use new paths. The plain `measure.py` invocation replays the committed measurements against the registration. The export independently regenerates both inputs, both expected outputs, and verifies the original program archive before writing.
