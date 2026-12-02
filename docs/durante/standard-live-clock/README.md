# Standardized clock on the real compile and execute endpoints

The [preceding trial](https://github.com/seo-rii/aonohako/pull/280) used a measurement guest to launch programs directly. This trial submits the same PyPy subset-sum and IOI Dreaming long-path sources to the product compiler and sandboxed judge. The registered server contains both the trusted standard-v1 execution policy and its calibrated probe endpoint. The SDK uses a common scale per worker and the second-smallest of five worker medians. [Frozen software, input and runtime digests](registration.json)

## Observed product timings

Both accepted submissions met the inclusive ±30% target against ordinary CPU time on the pinned Milan reference when every worker used the same compiled artifact. Each worker used one calibration for both problems. The deployed workers used THP disabled and a 4 MiB PyPy nursery. The comparison used five new arbitrary placements, three observations per Cloud worker and seven observations per reference configuration. [Exact scores and per-worker samples](results.json)

| PyPy submission | Cloud measurement | Cloud estimate | Ordinary GCE | Error | Standard-v1 GCE | Error |
|---|---|---:|---:|---:|---:|---:|
| Subset sum | Fixed native CPU limit | 270.028 ms | 289.669 ms | −6.78% | 290.313 ms | −6.99% |
| Subset sum | SDK exact AC time | 272.176 ms | 289.669 ms | −6.04% | 290.313 ms | −6.25% |
| IOI Dreaming | Fixed native CPU limit | 267.241 ms | 229.522 ms | +16.43% | 234.374 ms | +14.02% |
| IOI Dreaming | SDK exact AC time | 228.274 ms | 229.522 ms | −0.54% | 234.374 ms | −2.60% |

All 30 fixed-limit launches returned the expected stdout and native CPU receipts. Both SDK acceptances took 15 launches. The deliberate wrong answer took 15 launches and returned WA. The 1 ms CPU cutoff took eight launches and returned CPU TLE with no completed-time estimate. End-to-end SDK calls took 48.96 seconds for the first AC including calibration, 8.14 seconds for the warm AC, 7.75 seconds for WA and 1.62 seconds for CPU TLE. Individual fixed-limit HTTP requests had per-worker median wall times of 374–496 ms for subset sum and 325–634 ms for Dreaming. The timing evidence covers these two PyPy programs on these fleets. [Compile-once HTTP, enrollment and deletion receipts](evidence/cloud-shared/)

In the first cohort, independent compiles produced three distinct subset-sum bytecode blobs from identical source. Each had the same 16-byte checked-source header. The 15 subset-sum fixed-limit launches all returned AC, but the affected request bodies failed the study’s matching rule. The original collector returned unavailable for the three subset-sum SDK scenarios before launching them. Dreaming used identical artifacts across workers. Its fixed-limit estimate was 243.608 ms (+2.79% ordinary, +7.95% standardized) and its SDK AC was 265.286 ms (+11.94%, +17.56%). [Original HTTP, unavailable outcomes and recovered diagnostic stderr](evidence/cloud-original/)

The original trial was registered publicly before measurement. The compile-once follow-up was registered publicly before creating its five Cloud Run services. On the same GCE VM, the slot-0 bytes and append-only procedure were fixed locally at 07:32:44 KST on December 2. That measurement started before the separate public registration at 07:33:10, and its raw output arrived at 07:33:11. Every independently compiled GCE artifact also matched slot 0 byte for byte. Both GCE series contain 28 substantive executions and four start/end diagnostics. Independent deletion requests returned HTTP 404 for all ten private services, ten revisions, the VM and its boot disk. [Original GCE audit](evidence/gce/audit.json) · [Append-only GCE audit](evidence/gce/fixed/audit.json)

Run the following from this directory with Python 3.11 or newer to verify the scores offline. The verifier reconstructs requests, child outputs, runtime identities, the five probe scales, both fixed-limit and SDK estimates, CPU timeouts, and cleanup from the archived receipts.

```sh
python3 -B replay.py
python3 -B -m unittest test_replay
```

## Registered experiment

* Enroll the first five fresh private one-vCPU Seoul Cloud Run Gen2 placements without model selection. Use a 2 GiB limit, concurrency one, max instances one, boost off and the first allowed CPU. The existing bootstrap's allowlist forwards the operator's `AONOHAKO_NATIVE_CPU_PROFILE=standard-v1` setting to the worker process. All existing authentication, work-root and helper isolation settings stay in force.
* On an independent n2d-standard-4 Milan EPYC 7B13 GCE machine, pin to CPU 1 and disable SMT. Verify the boot, CPU sibling list, source image manifest and judge executable. Compare ordinary and standard-v1 server processes on the same CPU. Compile both submissions and the diagnostic under each profile. Alternate profile order and target order over seven rounds, taking seven exact completed native runs per target and profile, 28 scored GCE runs total. Check both workers at the start and end using the interpreter diagnostic and exercise the wrong-identity precondition.
* On every Cloud worker, call the real `/compile` for both submissions and the diagnostic. Check the source artifact, retain the bytecode digest and require equality across deployments for a matched comparison. Check the runtime digest, version, effective isolated/no-site flags, PyPy nursery and child THP. On the standard profile require THP disabled and the 4 MiB nursery. Verify each observation's worker instance binding, expected output and exact wait-rusage CPU.
* For the fixed-body comparison, use an ordinary `/execute` with 5,000 ms native CPU, 30,000 ms wall and 1,536 MiB memory. Take three launches per case per Cloud worker and seven on GCE. Use the SDK's standardized 24-probe scale per worker for both cases. Compare the second-smallest scaled worker median against the independently measured standard and ordinary GCE medians.
* Separately invoke the standardized SDK judge in exact-time mode with a 5,000 ms common limit on each case, then run one deliberate wrong-answer check at the same limit and one 1 ms common CPU-limit check. The SDK rounds the raw CPU guard independently for each worker from its scale. Compare these two measured accepted times against each GCE profile. Preserve wall elapsed time, raw cutoffs, exact rational estimates, WA and CPU TLE status, and all unavailable or incomplete attempts.
* Compare each estimate with the new native product references using the inclusive ±30% threshold. Publish all cases and both references, including any miss. The performance panel contains two PyPy submissions. Earlier guest runs used a different launcher and accounting boundary. The protocol permits no additional Cloud placements and requires independent deletion checks for all temporary services, revisions, VM and boot disk.

The target archive contains the exact source, stdin and answer bytes. `packet.read_packet()` verifies those bytes and provides the same request builders to both collectors. The compile dispatcher retains the original source and checked-hash bytecode. A digest mismatch, missing receipt, ambiguous status or unsupported configuration leaves the affected comparison unavailable.

## Registered compile-once follow-up

The original cohort completed all 30 fixed-limit native executions and one SDK Dreaming AC. Its five independent compiles returned identical source for subset sum but three distinct checked-hash bytecode files, so the collector excluded that target before calling the SDK for AC, WA or CPU TLE. This is a property of the collector's cross-compile equality check. The five diagnostics produced the registered native result. Their stderr was delivered as ordinary SSE log events. The original per-request journal and separately reconstructed child identities are retained. [Original Cloud Run receipts](evidence/cloud-original/)

For a separate bounded cohort, use the exact artifacts already returned by `/compile` on slot 0 of the original enrollment. Select this slot by enrollment order for both programs and the diagnostic. Submit those identical returned artifacts to all five new workers and the original GCE reference. Reuse a GCE receipt only when the entire canonical request matches. Do not create another GCE instance. The follow-up enrolls the first five arbitrary Seoul placements and permits no replacements.

All other software, settings, input and expected output, probe prices, two native fixed-limit comparisons and four SDK outcomes follow the first registration. Use three raw 5,000 ms CPU launches of each problem per Cloud worker, 30 in total. Run the actual standard-v1 SDK for two AC submissions, a deliberate subset-sum WA and a 1 ms subset-sum CPU-limit crossing. Record the SDK's own rounded raw cutoffs and verify each native receipt. Check the saved compile artifacts against the original slot's HTTP response. Separately confirm all five services and revisions are deleted. [Frozen return bundle and originating worker](compile-once.json)
