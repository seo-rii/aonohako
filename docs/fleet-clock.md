# Judge a submission on five calibrated workers

By default, Aonohako judges a submission on one ordinary worker. The five-worker SDK clocks in this guide are opt-in. The released `component-startup-v1` missed the ±30% accuracy target on 13 of 100 submissions in a mixed contest trial. Its timing verdicts remain experimental. [Mixed contest measurements](https://github.com/seo-rii/aonohako/pull/321)

The original `FleetClock` also exceeded the ±30% target against a pinned Compute Engine CPU. On eight longer managed submissions its median passed five. For Erlang subset-sum it estimated 673.337 ms against 348.799 ms (+93.04%). Using the second-smallest worker time still exceeded the reference by 88.71%. Both CPU time and verdict can differ from the reference judge. [Long-input comparisons](https://github.com/seo-rii/aonohako/pull/273)

Each worker gets one scale from 24 fixed probes and an immutable Milan reference. The client sends an ordinary compiled submission through the native execute handler with an upward-rounded CPU cutoff. It stops when the five-worker majority is determined and preserves the native stdout checker's AC or WA for a completion within the common time limit.

Supply five distinct authenticated, single-instance worker origins in enrollment order. Each must use the fixed probe provider and direct embedded helper. The probes and submissions share one pinned logical CPU. The client checks the reference receipt and binds each request to the enrolled worker process. On replacement it refreshes the affected slot, discards every vote already cast for the pending submission, and restarts. The default allows two restarts. [Worker installation](../scripts/clock-probes/README.md) · [Fixed-reference measurements](durante/cloud-run-probe-fleets/)

Create a local JSON array with five items of the following form.

```json
{
  "url": "https://worker-one.example.org",
  "bearer_env": "AONOHAKO_API_BEARER_TOKEN",
  "identity_token_env": "WORKER_ONE_ID_TOKEN"
}
```

The optional `identity_token_env` supplies the Cloud Run ingress token in `X-Serverless-Authorization`. The application bearer travels in `Authorization` and defaults to `AONOHAKO_API_BEARER_TOKEN`. A long-running caller can pass each `HTTPWorker` a callable that supplies current authentication headers.

Use an ordinary single-program stdout `POST /execute` body for each submission, with its binaries, input, expected output and limits. The client interprets `limits.time_ms` as the common CPU limit and preserves the configured wall watchdog. Inline input and expected output stay identical across launches. A binary fetched by URL requires a content digest.

```sh
PYTHONPATH=python python3 -B -m aonohako.http_fleet \
  --workers workers.json submission-one.json submission-two.json
```

The CLI prints one JSON verdict per completed request. An ineligible native result produces `Unavailable`, includes the native receipt, and exits with code 2. A truncated stream or a fleet that keeps changing cannot yield a timing verdict. Keep one `FleetClock` alive across submissions to reuse the process-bound scales.

For long runs on private Cloud Run workers using the default 60 requests per minute per authenticated principal, use `--max-execute-requests-per-minute 54` or construct each `HTTPWorker` with `max_execute_requests_per_minute=54`. Reuse the worker objects throughout the run. Each worker serializes and spaces its execute requests independently, so separate workers can run in parallel. Include compile requests and traffic from other clients using the same principal on that worker when selecting the rate.

```python
from aonohako.fleet import FleetClock
from aonohako.http_fleet import HTTPWorker, fixed_reference

workers = [HTTPWorker(origin, header_provider) for origin, header_provider in endpoints]
clock = FleetClock(fixed_reference(), workers)
verdict = clock.judge(submission, submission["limits"]["time_ms"])
```

A live worker replacement after the first vote exercised this path with four ordinary submissions. The replay includes the native outputs, stale-process rejection, calibration and end-to-end latency. [Cloud Run replacement trial](durante/cloud-run-clock-replacement/)

## Report the common CPU time

Use `--report-time` on the CLI or `clock.judge(body, limit_ms, report_time=True)` in Python when the verdict also needs a duration. It measures three times per worker and takes the third of the five scaled worker medians. An AC or WA gets `reference_cpu_ns` as an exact Python `Fraction`. The CLI encodes it as `[numerator, denominator]` in nanoseconds. A CPU TLE gets `null` because the cutoff can stop a program before completion. The default CLI returns the verdict as soon as the majority is known.

This option uses the same rounded-up native cutoffs, scale and process-bound receipts as the verdict-only path. A normal completion can lie beyond the common limit when the raw cutoff rounded upward. Each worker with two over-limit samples can skip its third run, and three such worker medians settle a TLE. A within-limit judgment uses up to 15 launches. The two archived first-five cohorts reproduce all 84 published CPU estimates from 1,260 recorded submission samples through this path. A reported time is an estimate of pinned Milan time. For the measured effect of worker substitutions see the [replacement analysis](durante/cloud-run-probe-fleets/replacement-bounds.md).

The live two-submission trial returned 97.106 ms for an AC and 115.364 ms for a WA. The WA was 42.23% slower on the common clock than on the second pinned reference boot. [Live numeric comparison](durante/cloud-run-report-time/)

## Judge on five workers with a standardized runtime

Use the experimental `--clock standard-v1` with five distinct workers started with `AONOHAKO_NATIVE_CPU_PROFILE=standard-v1` and the registered boot probes installed. The CLI defaults to `fleet`. Each standardized worker must attest the pinned reference receipt, disabled process transparent huge pages and an observed PyPy nursery of 4,194,304 bytes when it runs its calibration probes. The client rejects an incomplete or different profile before sending a submission. A worker replacement requires a new calibration against its new process identity.

```sh
PYTHONPATH=python python3 -B -m aonohako.http_fleet --clock standard-v1 --report-time \
  --workers workers.json submission.json
```

This mode uses the second-smallest of five scaled worker medians. Each scale comes from the same 24 standardized GCE controls. A passing threshold requires two workers with at least two of three runs within the limit. Four workers over the limit establish a CPU TLE. With `--report-time`, a completed verdict includes the exact second-smallest scaled median in nanoseconds.

Compile each submission once with `POST /compile`. Put the complete returned artifact list in one ordinary `POST /execute` body and pass it to the SDK. All five workers must receive the same artifacts, including bytecode.

In a live Cloud Run trial, the SDK reported PyPy subset sum 6.04% below ordinary pinned GCE CPU time and IOI Dreaming 0.54% below it. Reporting a completed time takes up to 15 launches per submission. The first accepted submission took 49 seconds including cold calibration, and the next took 8 seconds on the calibrated fleet. [Compile-once trial and native receipts](https://github.com/seo-rii/aonohako/pull/285)

In one five-worker Cloud Run cohort, 16 of 16 JVM, Erlang/OTP, PyPy and Node.js cases fell within ±30% of pinned GCE time under the identical standardized runtime. Against ordinary GCE process settings, 14 of 16 did so. The largest ordinary-reference error was +89.42% on Erlang subset sum. The experiment covers these four runtimes and this cohort. [Measurements, executable identities and per-case results](https://github.com/seo-rii/aonohako/pull/280)

## Measure completed runs with separate user and system CPU scales

The opt-in `component-v1` clock requires five `standard-v1` workers with component boot probes and raw wait4 resource reporting. Supply one generous raw CPU watchdog in milliseconds, above the submission’s common threshold and at most 600,000 ms. The execute request retains its original wall watchdog. Compile once and provide the same ordinary stdout request to every worker.

```sh
PYTHONPATH=python python3 -B -m aonohako.http_fleet --clock component-v1 \
  --raw-watchdog-ms 30000 --workers workers.json submission.json
```

Python callers can reuse `ComponentFleetClock(workers, raw_watchdog_ms=30000)` from `aonohako.component`. Construct each `HTTPWorker` with `runtime_profile="standard-v1"`. Each boot runs three repetitions of the 24 fixed controls. For user and system CPU separately, the SDK takes the median of the 24 ratios between the seven-run GCE reference median and that worker’s three-run control median. A measured zero denominator ranks above all finite ratios. Both middle ratios must be finite, which requires at least 13 finite ratios per component. All programs use those same scales. [Pinned GCE control journal](https://github.com/seo-rii/aonohako/blob/f64dbb899f90eab07fa1cd0922a95020b02d63be/docs/durante/cloud-run-standard-clock/evidence/gce/trials.jsonl.gz)

For each completed run, the estimate is scaled user CPU plus scaled system CPU with a deduction for first-touch cost. The deduction is capped at the scaled system CPU. The price is 13,852,773 / 9,344 ns per page, with page count capped at both raw minor faults and raw peak RSS in KiB divided by four. The worker’s wait4 user and system counters include helper startup. The SDK checks their sum against the helper baseline and the native target CPU receipt. The fee and control prices were measured using wait4 process-lifetime observations. The additional helper cost in real HTTP execution can affect short submissions. [Registered measurement](https://github.com/seo-rii/durante/blob/cb1d0341996cafd44bc88532eb035d5345cb9acf/experiments/native_reference_clock/component_cpu/registration.json)

A completed decision requires 15 eligible observations with matching stdout and checker verdict. The estimate is the second-smallest of the five three-run medians. The CLI emits the exact rational nanoseconds as `reference_cpu_ns` for both within-limit and over-limit completions. Equality passes. A native CPU cutoff, wall timeout, inconsistent output, missing counters or an unstable fleet produces `Unavailable`. The public pilot compared four managed runtimes against one pinned GCE reference class. Single-worker accuracy and accuracy on other inputs or CPU classes can differ.

Use `--parallel-workers` to send the five workers their measurements concurrently. Python clients can opt in with `parallel_workers=True` on `ComponentFleetClock`. Each worker runs its three repetitions in order. The coordinator joins in-flight requests before retrying after a worker replacement and uses the same agreement and timing rules for the complete attempt.

## Judge on a matched Milan worker

For an ordinary native submission, a coordinator can use the first authenticated worker in the configured list that advertises `milan-7b13-pinned-v1` on `GET /internal/worker-instance`. Workers must be launched pinned to one logical CPU and keep that affinity for their lifetime. The coordinator rechecks the worker process and profile around every execution. If either changes, it discards the interrupted decision and retries the complete submission. If no worker qualifies, the CLI writes a JSON record with the request, status `Unavailable` and reason, then exits with code 2. Python callers can catch `FleetUnavailable`.

Use a private Gen2 embedded-helper service with one vCPU, startup CPU boost off, concurrency one and one active run. The operator supplies worker URLs and authentication. The image's existing entrypoint can launch the server on the first allowed logical CPU by receiving the following command and arguments. The mask also applies to subsequently launched helper processes.

```sh
sh -ec '
  allowed=$(sed -n "s/^Cpus_allowed_list:[[:space:]]*//p" /proc/self/status)
  first=${allowed%%,*}
  first=${first%%-*}
  test -n "$first"
  exec taskset --cpu-list "$first" aonohako
'
```

On the coordinator, run the same CLI for every registered problem.

```sh
PYTHONPATH=python python3 -m aonohako.http_fleet --clock milan --report-time \
  --workers workers.json submission.json
```

Every submission gets three native executions on the same worker with the same fixed scale of 183855269/261566250. The native CPU cutoff is rounded upward. The coordinator decides the common limit from the three native CPU receipts and preserves the stdout checker's AC or WA when within the limit. A completed estimate is represented as an exact rational number of nanoseconds. Two confirmed over-limit runs yield a time-limit verdict without a completed estimate. Partial measurements, other native outcomes and inconsistent completed outputs do not produce a CPU decision.

The registered evaluation compares this clock with a pinned AMD Milan reference. CPU model availability depends on Cloud Run placement, and estimates near a cutoff can change a verdict. [Native measurement study](https://github.com/seo-rii/aonohako/pull/263)

The end-to-end SDK trial observed zero eligible placements in its first twelve enrollments. A separate enrollment supplied a matching worker. Its estimates were within ±30% on seven ordinary submissions, with two near-limit decisions on the opposite side of the pinned GCE median. The coordinator requests stdout internally to compare repeated completions, including when display logs are disabled. [SDK trial and replay](durante/milan-sdk-live/)

On the matched model, the 24 managed inputs behind the reported ±30% result had GCE medians between 24.652 and 241.707 ms. A separate trial sought a matching worker for eight longer inputs and found none among twelve placements. It produced no matched timing estimates for those inputs. An unavailable placement yields an unavailable result. [Short-input timings](https://github.com/seo-rii/aonohako/pull/266) · [Long-input admission trial](https://github.com/seo-rii/aonohako/pull/275)


### Target-only component clock

Select `--clock component-target-v1` or construct `ComponentFleetClock(workers, raw_watchdog_ms=30000, clock="component-target-v1")` to use the target-only CPU estimate. This experimental clock subtracts the measured pre-exec helper user and system times before pricing either component. It applies the same capped page credit and multiplies the final five-worker estimate by the fixed global factor 0.9545659600124567. The SDK uses the exact fraction for reporting and threshold comparisons. The explicit raw watchdog and optional parallel workers work with either component clock.

On a preregistered fresh Cloud Run fleet this clock passed 32/32 cases within ±30% of CPU-pinned GCE time, with median absolute error 5.85%. One historical JVM KMP estimate remained +30.101% high across 56 historical comparisons. Each completed decision needs 15 native launches. The test used ordinary stdout submissions on four managed runtime families. [Raw evidence and study](https://github.com/seo-rii/aonohako/pull/297)

A verified native CPU watchdog cutoff in target-only mode can establish a common time limit verdict. For a stopped run the SDK takes only the target user CPU consumed so far, multiplied by that worker’s user scale. Later user CPU can only increase, and the system charge after page credit has a lower limit of zero. Taking each worker’s median of three and then the second-smallest of five preserves those lower bounds. The SDK applies the same global multiplier. When the resulting fleet bound strictly exceeds the common limit, the verdict is `Time Limit Exceeded` with `reference_cpu_ns: null` and an exact rational `reference_cpu_lower_bound_ns`. A bound equal to or below the threshold leaves the submission `Unavailable` if any run was cut short. This rule requires ordinary confirmed native CPU cutoffs and the complete same-epoch evidence from all five workers. Wall cutoffs, missing counters and other ineligible results continue to produce `Unavailable`.

A five-worker JVM smoke test certified a 24.505 ms lower bound against a 1 ms common limit after all 15 raw executions timed out. With a 6,000 ms common limit the same submission completed correctly and the v1 estimate exceeded the ordinary Milan median by 31.126%. [Raw Cloud Run receipts and replay](durante/component-target-cutoff/)

Select `--clock component-target-v2` or pass `clock="component-target-v2"` to `ComponentFleetClock` to apply the registered global factor of 39/40 to the v1 target-only time. Every language and problem uses the same factor, including for watchdog lower bounds. An earlier panel of 102 measured cases informed the choice. On a separately registered repeat, all eight KMP and Dreaming cases fell within ±30% of the pinned Compute Engine reference. [Repeat registration and measurements](durante/component-price-repeat/README.md)

### Completed CPU clock with measured runtime startup

Select `--clock component-startup-v1` or pass `clock="component-startup-v1"` to `ComponentFleetClock` with an explicit `raw_watchdog_ms`. Each decision takes three ordinary stdout executions on each of five enrolled standard workers. The clock uses a common price for every problem. It supports C++20, Rust 2024, Java 21, Erlang, PyPy3 and JavaScript.

Worker medians independently rank target CPU, adjusted CPU and target CPU weighted by sampled anonymous memory share. A missing anonymous-memory sample contributes zero. For a managed runtime, the two short walk and rank probes in each worker’s existing calibration batch measure startup. Its contribution decreases as the submission gets longer. C++ and Rust use the common price directly. Completed AC, WA and over-limit decisions include an exact rational `reference_cpu_ns`. A raw CPU watchdog or incomplete receipt makes this clock unavailable. [Frozen formula and runtime references](https://github.com/seo-rii/aonohako/blob/62d7928c3aeff30a8baf00062472f68526f6678a/docs/durante/component-corpus100-startup/price.py)

The frozen startup price was within ±30% of the ordinary CPU-pinned Milan median on 419 earlier comparisons and all 100 inputs in a preregistered fourth cohort. The four 100-input cohorts reused 20 program binaries across six runtimes, with five different inputs per binary per cohort. The largest fourth-cohort error was +29.57%. [Fourth-cohort results](durante/component-corpus100-startup/README.md)

The released clock passed 8 of 12 longer native contest inputs. A subsequent trial used 40 longer C++ and Rust inputs and 60 managed-runtime inputs. The estimate was within ±30% on **87/100** (27/40 native, 60/60 managed). The largest error was +169.24% on a Rust grid input. A preregistered candidate that gave more weight to sustained user CPU also missed the qualification target, with **85/100** in range. All 1,500 Cloud Run executions and all 700 pinned reference executions produced the expected output. [Long native pilot](https://github.com/seo-rii/aonohako/pull/319) · [Mixed contest trial](https://github.com/seo-rii/aonohako/pull/321)

The first SDK call in the mixed trial took 84.58 seconds including worker calibration. The 99 calls that reused the profiles had a median caller time of 9.75 seconds. For each of those cases, the study divided SDK caller time by the median duration of its 15 ordinary `/execute` HTTP requests. The median ratio across cases was **7.95×**, including request transfer and repeated execution. [Caller and worker timings](https://github.com/seo-rii/aonohako/pull/321)
