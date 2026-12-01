# New managed algorithms on a pinned Milan CPU

**All 24 previously unseen managed-runtime cases were within ±30% of the pinned GCE median** on the selected Cloud Run worker. The signed range was −27.84% to +0.90%. Median absolute error was 13.64%. All 240 process launches exited successfully and produced the registered stdout. [Per-case CPU times and errors](results.json) · [Original measurements, outputs and deletion receipts](evidence/)

| Runtime | Cases within ±30% | Lowest error | Highest error |
| --- | ---: | ---: | ---: |
| JVM | 6/6 | −15.41% | −4.07% |
| Erlang/OTP | 6/6 | −27.84% | −13.60% |
| PyPy | 6/6 | −12.44% | +0.90% |
| Node.js | 6/6 | −24.25% | −10.69% |

The first three services reported Intel Xeon, AMD EPYC 7B13 and AMD EPYC 7B13, in that order. Slot 1 supplied all 72 Cloud Run observations. The independent reference VM supplied 168 observations. The shortest and longest reference medians were 24.652 ms and 241.707 ms. The largest miss was OTP's medium Euler input, estimated at 134.756 ms against 186.748 ms on GCE. Twenty-three of the 24 estimates were below their reference medians. The result qualifies this panel on one newly admitted worker. It leaves repeated placements and workloads outside the panel open.

From this directory, run `python3 -B score.py` to verify the program bytes, stdout, execution order, CPU receipts, and cleanup before reproducing the results. Three private Cloud Run services and three revisions were deleted, along with the single GCE VM and its boot disk. [Freeze commit](https://github.com/seo-rii/aonohako/commit/395e86478589192632716761632d51fadb9c82d8)

## Protocol frozen before collection

Evaluate a single common clock on the 24 previously registered JVM, Erlang/OTP, PyPy and Node.js submissions for subset sum and undirected Euler trails, three sizes each. Both algorithms are new to this clock evaluation. The independent scalar DP and Euler-trail construction supply exact expected stdout for every run. [Source panel](../managed-algorithms/) · [Exact input, executable, runtime and reference digests](registration.json)

Enroll private one-vCPU Gen2 Cloud Run services in Seoul in batches of three, up to twelve. Choose the first service in registration order whose CPU reports exactly `AMD EPYC 7B13` and pin all guest and child processes to its lowest available logical CPU. Stop enrollment after the first batch with a match. If the cap is exhausted, report no available worker and retain all placement records. A failed run or hash mismatch does not authorize replacing a selected worker with a faster one.

Run every target three times on this one worker using the registered schedule. On a freshly booted n2d-standard-4 GCE reference with AMD Milan and SMT disabled, pin to logical CPU 1 and take seven native samples per target. Both use the identical payload archive, OCI image, runtime bundle, JVM and OTP flags, and fresh child processes. Each execution preserves the actual stdout, exit status, executable hash and exact wait4 child CPU accounting. Remove all temporary Cloud Run services, revisions, GCE instance and boot disk, and independently confirm deletion.

For each case multiply the Cloud Run median child CPU time by **183855269 / 261566250** and compare with the unscaled GCE median. Use exact rational comparisons for the inclusive ±30% bound. The panel qualifies only when all 24 estimates meet the bound and all registered native outputs match. Report per-runtime coverage, raw medians, signed error and both extremes. The factor, model gate, workloads and enrollment policy are fixed before seeing these measurements. [Original model-gated study](https://github.com/seo-rii/aonohako/pull/263)

The published archive is the input for both environments. With OpenJDK 17 and OTP 25 available, rebuild it from this directory with `python3 -B prepare.py --archive panel.tar.gz --registration registration.json`.
