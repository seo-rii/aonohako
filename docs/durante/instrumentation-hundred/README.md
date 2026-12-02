# Durante v13 execution cost on 100 native and managed contest inputs

This study uses the same 100 submissions and inputs as the common clock accuracy study. Each pair executes the identical artifact once through ordinary execution and once through the live Durante v13 diagnostic. The time columns describe measured execution cost on Cloud Run. The accuracy study separately compares common-clock estimates to CPU time on a pinned reference VM. [Frozen requests](../component-corpus100/request-manifest.json)

## Original 100-case worker

The original private worker recorded all 200 scheduled HTTP requests. Ordinary execution returned the correct answer on 70/100 inputs. Instrumentation completed with verified output and live counters on 55/100. Those 55 complete pairs were C++, Rust and PyPy. [Raw responses](original/trials.jsonl.gz) · [Case-level results](results.json)

| Runtime | Ordinary correct | Complete diagnostics | Process wall ratio | Observed CPU ratio | Backend execute ratio | Caller HTTPS ratio |
|---|---:|---:|---:|---:|---:|---:|
| C++ | 25/25 | 25/25 | 12.00× | 11.72× | 2.19× | 1.23× |
| Rust | 15/15 | 15/15 | 15.50× | 14.41× | 2.13× | 1.09× |
| PyPy | 15/15 | 15/15 | 10.76× | 10.04× | 10.32× | 3.64× |
| Java | 15/15 | 0/15 | — | — | — | — |
| Erlang | 0/15 | 0/15 | — | — | — | — |
| Node | 0/15 | 0/15 | — | — | — | — |
| Across complete pairs | 70/100 | 55/100 | 11.60× | 10.89× | 2.27× | 1.38× |

The frozen server rejected each Java instrumentation request with HTTP 400 because instrumented JVM startup was unqualified. These submissions all succeeded in ordinary mode. For Erlang and Node the diagnostic worker inherited a bootstrap intended for native executables. Both arms failed to resolve the requisite executable, so the original results contain thirty missing pairs. [JVM admission policy](../../../internal/durante/families.go) · [Registered request order](original/protocol.json)

## Corrective Erlang and Node worker

A fresh worker installed the exact managed runtime bundle used by the pinned reference. The installed Node executable, Erlang launcher, erlexec and BEAM engine each matched their registered digest before enrollment. All 30 ordinary requests now returned the correct output. The identical instrumented submissions produced the following results. [Runtime identities](managed/enrollment.json) · [60 raw requests and responses](managed/trials.jsonl.gz)

| Runtime | Ordinary correct | Correct instrumented stdout | Complete diagnostics | Observed failure |
|---|---:|---:|---:|---|
| Erlang | 15/15 | 0/15 | 0/15 | All 15 exceeded the 170-second raw wall limit. Backend elapsed times were 170.04–170.10 seconds. |
| Node | 15/15 | 15/15 | 0/15 | All 15 exited with code 40. Every stderr reported a failure to synchronize all threads when detaching. Backend elapsed times were 1.31–3.34 seconds. |

These two cohorts therefore contain a correct ordinary run for each of the 100 inputs and a complete v13 run on 55 distinct inputs. Java's policy rejection, Erlang's watchdog and Node's unsuccessful exit each prevent an instrumented timing comparison for those cases. The original worker's thirty missing ordinary outputs remain in its denominator.

The first attempt to provision the corrective worker failed before any target ran. A loop checking runtime file hashes accidentally replaced the bootstrap bearer variable. Discovery returned HTTP 403. The corrected bootstrap fixed the variable name and preserved every executable, input, expected output and request in the previously registered schedule. The collector independently confirmed deletion of the failed service and its revision. [Pre-enrollment receipt](pre-enrollment/exception.json) · [Corrective schedule](managed/protocol.json)

## Measurement and replay

Each enrolled service ran in Seoul with one vCPU, 2 GiB, maximum concurrency and instance count one, and startup boost disabled. Within a cohort the two modes used the same CPU-affined judge process. The mode that ran first alternated across the frozen 100-case request order. Every launch uploaded the original binaries, input and expected output. Compilation and service enrollment occurred outside the measurements. With one pair per input these observations do not estimate run-to-run stability. [Worker configuration and identity](original/enrollment.json)

The process wall field counts milliseconds. CPU comes from the Linux target wait4 accounting after subtracting the helper baseline. The backend timer measures the local HTTP execute operation on the worker. The caller timer includes the external HTTPS exchange. Reported ratios are the medians of individual instrumented/ordinary ratios over complete pairs. The instrumentation path returns a diagnostic result with completed output and counters; only the ordinary arm returns the official Accepted verdict. All 55 complete metered receipts were diagnostic-only and reported integrity_verified=false. The replay checks the immutable request and response digests, image and meter installation, expected stdout, reported execution state, final counters and equality with the live clock. [Verification code](score.py)

All three temporary services and all three revisions returned HTTP 404 after cleanup. The corrected cohort’s collector exited successfully. An external local scratch cleanup removed the path used by its first post-collection verifier. Replaying the preserved original receipts with the identical durable verifier succeeded. [Original worker deletion](original/independent-deletion.json) · [Failed enrollment deletion](pre-enrollment/independent-deletion.json) · [Corrective worker deletion](managed/independent-deletion.json)

Run from this directory with Python 3.10 or later in a full Aonohako checkout.

    python3 -B score.py | diff - results.json

For a full request-body verification, reproduce the requests using the instructions in the [100-case corpus study](../component-corpus100) and add the materialized directory to the same replay command.

    python3 -B score.py --request-data /path/to/request-data | diff - results.json
