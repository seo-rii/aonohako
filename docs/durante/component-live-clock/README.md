# Component CPU time through the Aonohako sandbox

The actual Aonohako SDK clock estimated **32 of 32** submissions within ±30% of the ordinary pinned GCE CPU medians. The median absolute error was **13.49%**. The largest error was **+29.10%** on the JVM IOI Dreaming forest, 214.617 ms estimated against 166.246 ms native. All four languages use the same price and aggregation. [Exact comparisons](results.json) · [Prospective retry registration](https://github.com/seo-rii/aonohako/commit/ddfe0a0112c3ed358111bb194ab2f21e1a6ba656)

| Runtime | Within ±30% | Signed error range |
| --- | ---: | ---: |
| JVM | 8/8 | +7.45% to +29.10% |
| Erlang/OTP | 8/8 | −13.37% to +17.92% |
| PyPy | 8/8 | −1.39% to +24.38% |
| Node.js | 8/8 | −12.44% to +19.05% |

The five-worker SDK returned a median end-to-end time of 10.771 s after calibration, including all 15 executions per submission and transport. The first case, including calibration, took 76.245 s. It returned a timed Wrong Answer, a timed TLE after all executions completed over the registered threshold, and Unavailable with no estimate when the independent 5 ms watchdog stopped a sample. The final capture contained 480 primary and 31 diagnostic executions, and the pinned reference contained 224 accepted native executions.

Three earlier cloud enrollments stopped before collecting target results. The first used an insufficient execution output limit, the second could not find Node in the compile sandbox, and the third hit a measured zero kernel CPU median after compiling all 32 artifacts. The final test retains the third group's exact artifacts. Independent resource checks returned HTTP 404 for all 20 private services and all 20 individual revisions, the Compute Engine instance and its boot disk. [Latest Cloud Run cleanup](evidence/cloud/independent-deletion.json) · [GCE cleanup](evidence/gce/independent-deletion.json)

## Protocol


Measure one common native CPU clock through the actual Aonohako HTTP interfaces. The benchmark reuses the 32 managed workloads in the Durante experiment, including grid BFS, Fenwick updates, KMP, LCS and two IOI Dreaming inputs. The real sandbox selects its own JVM, Erlang, PyPy and Node execution options. Each reference test also uses the sandbox, the same compiler outputs, the same memory limit and the same runtime image. [Durante experiment](https://github.com/seo-rii/durante/pull/184)

The initial enrolled cloud compiler compiled each submission once before any target timing. This retry reuses those exact artifacts on five new private Seoul Cloud Run services and on the original pinned reference. Bind the returned files to the source request and reuse them both on Cloud Run and on the GCE reference for every repetition. Verify the exact output independently. Each service measures three executions per target with the standardized worker policy and the experimental SDK. The client derives one user-CPU and one system-CPU scale per worker from the same 24 predetermined boot probes. The clock and fixed page price are shared across all targets. A measured zero CPU median contributes an unbounded ratio for that component. The median is defined when both central positions are finite. The earlier compiler cohort reached calibration but produced zero target measurements after a valid zero system CPU median stopped its SDK.

The Compute Engine reference starts the identical server binary under CPU 1 on a private AMD Milan VM with SMT disabled and ordinary worker settings. Take the median of seven sandbox-reported CPU observations (wait_target_ns) for each target. Record raw CPU, helper baseline and actual capture so the effect of the helper can be studied separately. The Cloud SDK uses its registered raw wait4 prices and returns the second-smallest of the five worker medians. Qualification requires all 32 estimates within ±30% of the ordinary GCE medians. It also requires the three recorded diagnostic decisions, complete server identity and output binding throughout the trial.

A 12-second independent native CPU watchdog and a 30-second wall watchdog protect each primary invocation. The 6-second threshold applies to the component estimate after the measured runs return. The extra scenarios check wrong output, complete measurements over a 1 ms threshold and a censored run under a 5 ms guard. After collection verify deletion of all five temporary private services, their revisions, the VM and its boot disk.

The packet archives identical inputs once per digest. Reconstruct the locally required archive from the Durante workload archive at commit 09beb6b65c744ef1e5734510bddb41c550b090cb by running prepare.py with --targets-only targets.tar.gz, --panel pointing to that archive and --aonohako pointing to a repository with the reference source commit. The registration binds the archive and every input, answer, and source file.

## Replay

After deriving targets.tar.gz from the registered parent, run python3 replay.py in this directory. The replay independently checks the compiled artifact provenance, the Cloud and GCE identities and deletions, every case's status and output hash, the probe order statistics, the exact common-clock estimates and the ordinary CPU medians. The output reproduces results.json. Run python3 -m unittest discover to check packet and comparison edge cases.
