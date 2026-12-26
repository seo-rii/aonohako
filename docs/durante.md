# Diagnostic software work measurement

An explicitly requested supported-language run can execute under Durante and return
`work_measurement` alongside its ordinary verdict, CPU, wall and memory values.
Interactive and communication-v1/v2 runs return separate role observations in
`work_measurements` instead.
A deployment can also collect counters by replaying eligible ordinary requests
after native grading. This path preserves the native contestant's reported
CPU time and verdict. [Automatic observations](durante-judging.md#automatic-observations-alongside-native-grading)

The opt-in, operator-gated [work-based judging](durante-judging.md) path turns a
completed C/C++-style observation into an actual AC/WA/TLE/RE verdict using
`limits.time_ms` as a virtual-millisecond limit; it is off by default.
The work metric counts application basic blocks across process images. Raw work
units remain separate from scheduled CPU time. An optional reference-time
estimate uses an explicit operator model and does not change TLE rules.
The ordinary CPU and memory values of an instrumented run include instrumentation
cost. Do not compare its verdict near a resource limit as if it were uninstrumented.

Both operator configuration and an individual request are required. Default
images and requests do not enable this path. Standalone special judges can request separate
contestant and checker clocks through peer-time version 2. Pipeline V1 and legacy
two-step requests can use the same contract with a separate budget per stage.
Entry modes keep their native time and logical tick limits. An instrumented request executes once;
short-case repeat sampling is bypassed
so one counter report does not silently stand in for several executions.

## Image and configuration

The reusable engine lives in the private `seo-rii/durante` repository. A small
source snapshot in `third_party/durante` is bound to an exact upstream commit
and file hashes by `UPSTREAM.json`; no cross-repository credential is required at
image build or runtime. The official DynamoRIO 11.3.0 SDK download is SHA-256
pinned by the vendored fetcher, and its license is retained in the runtime image.
The fetcher also builds the release/debug runtime cores from hash-pinned source
with Durante's process-lifetime, descriptor-range and code-replay fixes. The SDK
supplies the matching headers, extensions and launcher; a stock core is not the
v4 profile. The client and patched runtime share a private replay callback ABI;
update both from the pinned snapshot rather than reusing an older runtime core.

`docker/durante.Dockerfile` builds a Linux x86-64 worker on a reviewed
execution image. The default build selects v7. To build an opt-in v8 through v15r1
worker, set `RUNTIME_IMAGE` to the immutable digest reference
of your language image. This example selects v12.

```sh
DURANTE_VERSION=v12
docker build --platform linux/amd64 -f docker/durante.Dockerfile --target runtime \
  --build-arg RUNTIME_IMAGE="$RUNTIME_IMAGE" --build-arg DURANTE_VERSION="$DURANTE_VERSION" \
  -t "aonohako-durante:$DURANTE_VERSION" .
go build -tags "durante_${DURANTE_VERSION}" ./cmd/durante-reference
```

| Version | Engine profile | Durante source commit |
|---|---|---|
| v7 (default) | `dynamorio-11.3-durante-v7-vm32m` | `41743068ef9070b6e04195bf7822c5ee513660ff` |
| v8 | `dynamorio-11.3-durante-v8-vm32m` | `614761c18d4735f00e93667c74c099cfdb2800c7` |
| v9 | `dynamorio-11.3-durante-v9-vm32m` | `27954247e094e682a7cf47504ff13682f970469a` |
| v10 | `dynamorio-11.3-durante-v10-vm32m` | `191858a02666c1406b871e4974b9072b2c91bb34` |
| v11 | `dynamorio-11.3-durante-v11-vm32m` | `74d9188f9fd86c75f079277e6e5278b379a0a1d7` |
| v12 | `dynamorio-11.3-durante-v12-vm32m` | `b43685c76b94a365886031359b032899b009cd1b` |
| v13 | `dynamorio-11.3-durante-v13-vm32m` | `6b4d74f248235f8f616aa5b8e151ca0db5a029de` |
| v14 | `dynamorio-11.3-durante-v14-vm32m` | `15d41bd3aebf155174dc8a94175871ea7726f61f` |
| v14r1 | `dynamorio-11.3-durante-v14r1-vm32m` | `9cdb2c3155a4dc311f546da4d97bc26c97b726ed` |
| v15 | `dynamorio-11.3-durante-v15-vm32m` | `5d64073ea5b93b946d93f528f6c0e0e454d5f05c` |
| v15r1 | `dynamorio-11.3-durante-v15r1-vm32m` | `cd71462ab02c2a8e50475dce5c98bd3a624fe526` |

The build verifies each version's source manifest and pairs the worker with its
client under `/opt/durante`. V8 enables inline work counting in the original
code of fixed-address static x86-64 executables when the live work clock is
active and static latency accounting is off. V9 changes when a thread can
start using inline counters for newly translated blocks. After a positive
`read` or `readv` on standard input, eligible blocks can switch at 16,384
counted instructions. Other threads keep the 131,072-instruction threshold.
Both versions can inline direct self-loops immediately. This optimization
targets the cost of collecting the instruction and REP byte counters.
[Cloud Run CPP20 v8/v9 performance measurements](durante/CPP20_V9_PERFORMANCE.md).

V10 uses the same inline thresholds as v9. For eligible static executables,
generated code loads the thread's accounting pointer from a DynamoRIO raw
thread-local storage slot when charging a block or recording a write
checkpoint. If DynamoRIO cannot allocate the slot, the client uses the
existing thread-local lookup. The CPP20 worker comparison includes short input,
integer, branch and memory workloads. A separate calibration study checks how closely the v10 work
clock tracks uninstrumented CPU time across languages. [Cloud Run v9/v10 performance](durante/CPP20_V10_PERFORMANCE.md)
and [v10 native-time calibration](durante/V10_NATIVE_CALIBRATION.md).

V11 supports an optional diagnostic measurement of nominal memory operand
bytes. With both counter options enabled, an uninterrupted observation includes
`latency_bound.cycles_x16` and `memory_operand_bytes.bytes` for the same process
tree. A load counts its decoded width, and a read-modify-write operation counts
both the read and the write. A REP instruction contributes its decoded operand
widths once on block entry, including when its repeat count is zero. The
separate REP counters measure requested repeated bytes. A run interrupted by
a signal cannot supply a complete operand-byte report. The live judging clock
uses its existing instruction and REP weights. Timings for ordinary counting,
latency, operand bytes and the live clock were compared separately on one
CPU-pinned Compute Engine VM. [GCE instrumentation cost](durante/GCE_V11_OPERAND_BYTES.md) · [C++20 clock accuracy](durante/gce-v11-cpp20-accuracy/README.md) · [Upstream counter definition](https://github.com/seo-rii/durante/blob/74d9188f9fd86c75f079277e6e5278b379a0a1d7/docs/LATENCY_BOUND.md)

V12 keeps raw instruction and MOVS/STOS budgets available after a handled
signal or an unsupported REP CMPS/SCAS entry. For a model-weighted clock the
worker requests a stricter live page. Once either event is observed, the raw
resource watchdogs bound the rest of the run. The worker also verifies the
v12 runtime patch identities when it loads the client.
[Live work budgets](https://github.com/seo-rii/durante/blob/b43685c76b94a365886031359b032899b009cd1b/docs/ONLINE_WORK_BUDGET.md)

On two CPU-pinned Milan guests, a short-contest calibration brought four of
six longer C++ inputs within ±20% of native CPU time. It underestimated both
inputs for the Scrivener solution by 47–56%. The v12 study keeps these weights
diagnostic. [C++20 v12 accuracy and raw HTTP receipts](durante/gce-v12-clock-transfer/README.md)

V13 adds inline latency-bound accounting and corrects live count publication
when a multithreaded program forks. Its runtime also updates delivery of
signals whose handler frame cannot be written to the selected stack. Select
`DURANTE_VERSION=v13` to build the overlay. Each registered v12 time model
remains bound to its v12 worker. A v13 model needs a new calibration and
case qualification for the v13 installation. [Upstream changes](https://github.com/seo-rii/durante/pull/110)

V14 lowers the cost of the ordinary instruction and REP clock. Every block
entry of the plain counter, with or without the live page, reaches its
countdown through raw thread-local storage instead of a state pointer, and a
block whose arithmetic flags are dead at entry subtracts its count in place.
Latency-bound, operand-byte and protected runs keep the v13 entries. On two
CPU-pinned AMD Milan guests and 80 native C++ and Rust contest cases, the live
clock fell from 6.02× to 3.62× native CPU and measurements without a clock
from 5.69× to 3.60×. Every C++ count matched the previous client exactly.
Rust counts moved by a constant per solver, entirely while its startup parsed
`/proc/self/maps`, whose lines include the runtime's own mappings. The runtime
also carries the code-replay changes merged upstream since v13, including
page-granular flushes of a JIT's written code. Select `DURANTE_VERSION=v14` to
build the overlay. As with each earlier version, register v14 time models and
cases against the v14 installation; v13 bindings remain bound to their v13
worker. [Measurements](https://github.com/seo-rii/durante/blob/15d41bd3aebf155174dc8a94175871ea7726f61f/experiments/tls_live_entry/README.md) ·
[Upstream changes](https://github.com/seo-rii/durante/compare/6b4d74f248235f8f616aa5b8e151ca0db5a029de...15d41bd3aebf155174dc8a94175871ea7726f61f)

V14r1 keeps the v14 client and updates the Linux runtime for signal delivery,
file descriptor lifetime, sparse ELF mappings and concurrent changes to JIT
page permissions. [DynamoRIO runtime fixes](https://github.com/seo-rii/durante/compare/15d41bd3aebf155174dc8a94175871ea7726f61f...9cdb2c3155a4dc311f546da4d97bc26c97b726ed).
Select `DURANTE_VERSION=v14r1` for the overlay and `-tags durante_v14r1` for
Go builds. Qualify new time models and cases for the v14r1 installation.
Existing v14 bindings stay with the original v14 worker.

### V15 ordinary measurements

Select `DURANTE_VERSION=v15` to build the opt-in worker. It keeps the
v14 runtime patches. With raw thread-local storage, the ordinary instruction
and REP counter also samples load chains and block activity. The raw work
clock still counts instructions plus requested MOVS and STOS bytes.

Select `DURANTE_VERSION=v15r1` and `-tags durante_v15r1` for the
[revised client](../third_party/durante-v15r1/changes.patch). This
build combines the Linux replay fixes from v14r1 with the
[guarded load and control-flow sampler](https://github.com/seo-rii/durante/blob/cd71462ab02c2a8e50475dce5c98bd3a624fe526/docs/GUARDED_CHAINS.md).
It follows dependencies across short blocks and records changes in
indirect jump and call targets in the existing `load_delay_x4` term.
The build selects the sampler for all requests. Both revisions share
the ordinary report fields and a single price table. Qualify the
installation separately for each revision.

The offline model estimates **uninstrumented CPU time on GCE AMD Milan**
from a single completed report. One price table applies across problems,
input sizes, solvers and languages. The client shares the contestant's
address space, so the counters are application-mutable. **Keep native
grading authoritative.** The new fields have no weight in live progress,
time credit, confirmation or verdicts.

* `locality` version 1 reports serial and parallel pairs of samples
  and their far subsets. It follows eligible load dependencies in
  short loops across register copies and supported address calculations.
* `activity` version 2 summarizes sampled blocks, branch successor
  changes, divides, indirect reads, excess work, sampled addresses,
  region insertions and normalized pressure. It preserves raw changes
  and reports `periodic_changes` as a subset. A dense write-only page
  that leaves the table before its first sampled read contributes one
  `write_evictions` event. `load_delay_x4` records delay for dependent
  reads and store allocation in quarter-instruction units. A confirmed
  sequential store run contributes a minimum cost for newly covered
  ranges on its thread. Samples already charged for pressure or page
  activity reduce that contribution.
  The raw divide count includes `overlapped_divides`, the subset
  whose residual cost can overlap other work. `bounded_hops` counts
  distant serial hops whose recent range can be priced separately
  from the total memory footprint. This count must fit both the
  serial far count and the sampled block count. Version 2 requires
  all five additions, including zeros. Version 1 omits them.
  The sampler keeps bounded tables per thread and exports no addresses.
  The counts are software proxies for execution costs.
* `rep_locality` version 1 reports requested MOVS and STOS bytes
  associated with spans beyond 1 MiB and 16 MiB. It observes the
  register values at instruction entry without reading guest data.
  For each operation, `stream_bytes` must fit `wide_bytes`, which
  must fit that operation's requested bytes.

The collector checks versions, completeness, consistency across images,
integer bounds and overflow before returning totals. Older records remain
readable. For both pinned workers, the offline estimator requires all
three objects at the versions above. The [pinned source patch](../third_party/durante-v15/changes.patch)
includes the detailed protocol, sampling rules and limits.

`/healthz` and `/readyz` report service readiness. Verify the installed
client separately. Set the matching variable to its installation root and
run the corresponding test from this repository.

```sh
AONOHAKO_TEST_DURANTE_V15=/opt/durante-v15 \
  go test -count=1 -tags durante_v15 ./internal/durante -run '^TestPackagedLocality'
AONOHAKO_TEST_DURANTE_V15R1=/opt/durante-v15r1 \
  go test -count=1 -tags durante_v15r1 ./internal/durante -run '^TestPackagedLocality'
```

This exercises ordinary and live execution, indirect jumps, register flow, byte loads,
successor addresses, load delays, overlapping divides, bounded hops,
indexed updates, periodic branches, write evictions, REP spans and worker
serialization on fixed assembly inputs. Each version needs its own qualification.

#### Simulate a reference time offline

Use the v15 or v15r1 worker with `AONOHAKO_DURANTE_FAMILIES=cpp,native` for CPP20
and RUST2024. Keep `AONOHAKO_DURANTE_DISPATCH_PROFILE=default`, leave
`AONOHAKO_DURANTE_CPUID_PROFILE` empty for host CPUID, and leave latency
and operand-byte counters off. The estimator excludes reports with CPU
feature restrictions. No per-problem settings, online time policy or live
work clock are required.

* **Native grading with a diagnostic replay.** Enable
  [automatic observation](durante-judging.md#automatic-observations-alongside-native-grading)
  with `AONOHAKO_DURANTE_OBSERVE=on` and a separate
  `AONOHAKO_DURANTE_RESOURCE_POLICY`. Keep `AONOHAKO_DURANTE_JUDGE_MODE=off`.
  Send an ordinary batch request to `/execute` without measurement flags. Native
  grading sets the verdict and resource readings. Eligible requests run the
  contestant once more for counters, which adds to request latency.
* **A single instrumented run.** For an offline experiment, include
  `"work_measurement": true` in a batch request. Allow enough resources for
  instrumentation. Its cost counts toward the reported CPU time and limits.

For the single-run path, save the worker's `work_measurement` object
as `report.json`. The reference tool in this checkout can estimate
Milan CPU time directly from that object. It embeds a
[copy of the frozen Durante model](../internal/durante/reference/v15_model.json)
and verifies its canonical SHA-256 before use. No problem, language,
input, clock or deadline selects a price. From the Aonohako root run

```sh
go run ./cmd/durante-reference simulate -report report.json -limit-ms 1000
go run ./cmd/durante-reference simulate -jsonl -report reports.jsonl
```

The default input is stdin. A single JSON object may span lines.
With `-jsonl` supply one object per line. The command emits successful
predictions in order and stops on the first invalid record. Each object
is limited to 1 MiB. A quick check using the two included worker samples
prints Milan estimates of 4,544,680 ns and 50,158,530 ns in that order.
The corresponding `worker_projection.estimated_cpu_ns` values are
6,087,497 ns and 60,733,450 ns.

```sh
python3 -c 'import json
with open("internal/durante/testdata/device_v15.json") as f:
    samples = json.load(f)
for k in sorted(samples):
    print(json.dumps(samples[k]))' |
    go run ./cmd/durante-reference simulate -jsonl -limit-ms 32
```

Use the ordinary v15 or v15r1 wire format, including zero-valued counters,
the installation receipt and the diagnostic contract. Preserve integers
exactly when extracting an object. The Go command accepts only the
standalone `work_measurement` emitted by the default profile. Its
[installation check](../internal/durante/reference/v15.go) binds each
profile to its source, replay patch, launcher, release core and one of
two measured client builds. A host or container build with a different
digest needs separate qualification. Mixed JSONL streams are supported,
with the installation checked on every line. The command reports
`estimated_cpu_ns` and the ceiling in milliseconds. An optional positive
`-limit-ms` adds `simulated_over_limit`. Equality fits.
The nested `worker_projection` has the same time fields and its own
comparison. The development band applies only to the Milan estimate.
The worker conversion uses a fixed rate, a startup term and adjustments
for instructions, pressure and the share of sampled blocks with branch
pairs. The calibration used 55 local worker problems. No solver name,
language, deadline or measured duration selects a coefficient.
The command rejects incompatible reports and predictions whose time
or development band exceeds uint64 nanoseconds. It has no evidence of output correctness.
The result stays diagnostic and the live budget and native judge are
unchanged.

In the Durante locality worktree, `experiments/locality/PROJECTION.md`
reports 6,640 ordinary installed v15 measurements on 1,660 cases.
With whole batches held out of the worker conversion, the projected
time was within a factor of 1.30 on both CPUs for 933 cases. Among
12,894 settled decisions, the two first predictions missed 255 and
256 timeouts and each added 118 false timeouts. A byte-at-a-time
reader took 96.60 ms on one worker against a 2.41 ms prediction.
The `durante_v15` build including [#342](https://github.com/seo-rii/aonohako/pull/342)
reproduced the same failure on two additional CPUs. Use native
decisions for grading. The `v14r1` build has a separate installation
identity and cannot supply the v15 counters required here.

The [v15r1 comparison](https://github.com/seo-rii/durante/blob/ec629ab2eba91268c4a9a9fb9fa0e4b6aa33207a/experiments/locality/V15R1.md)
uses the same cases, native votes, prices and 24 held-out batches.
On both CPUs 1,077 cases were within a factor of 1.30. Each CPU
missed 86 timeouts and added 128, for 214 errors out of 12,894.
The exact set of passing builds matched in 51 of 71 split decisions,
up from 29 with v15. First native runs matched 68 and 64. The byte
reader estimate rose to 84.27 ms. A Rust trie still ran for 186.08 ms
against a 19.73 ms estimate. Two other CPUs reproduced the large
underestimate. Collecting the reports used 5.77 times the CPU of
the matching native runs on this shared host.

On three new problems, the #342 v15 server produced 288 ordinary
reports and 3,456 native decisions on the same 72 cases. The worker
projection reduced the installed estimate's deadline errors from
44 to 14 out of 561 settled decisions. It still missed ten timeouts
and predicted four extra ones. The first native runs disagreed with
the later votes five and seven times. Collecting the installed
reports used 10.06 times the CPU of the matching native executions.
See `experiments/locality/PR_RUNTIME.md` in Durante for the paired
comparison and the effect of changing which deadlines are settled.

We repeated those 72 cases on the v15r1 server with the same executable,
input and output hashes and eight fixed deadlines. Four later native
votes agreed on 562 of 576 decisions. Against those targets the first
v15r1 projection on each CPU missed eight timeouts and added four.
The first native runs disagreed four and five times. The projected
time was within a factor of 1.30 on **both** CPUs for 65 cases with
v15r1 and 61 with the archived v15 reports. Changing the native
reference matters. Against the earlier v15 votes both revisions had
14 errors on each CPU and 57 cases within that factor. For the 550
deadlines with the same settled result on both servers, both versions
matched 540 decisions per CPU. The two v15r1 metered passes used
11.62 times the CPU of the matching native runs.
Keep these shared-host results separate from production performance.

On [three further problems](https://github.com/seo-rii/durante/blob/ddee90ae1ffccb46dea1648c03dc40be323b62dd/experiments/locality/PROSPECTIVE.md),
we fixed both conversions and the requests before collecting the
v15r1 results. The public worker projection matched 549 of 558
settled decisions per CPU. It missed six timeouts and added three.
Both CPUs were within a factor of 1.30 for 58 of 72 timings. A
Rust graph traversal took over 30 ms on all four CPUs against an
estimate near 13 ms. The experimental sparse correction gave the
same nine wrong decisions. The public conversion remains unchanged.

The latest offline comparison covers 2,880 original reports, 6,928
installed v15 reports and 8,880 installed v15r1 reports. It includes
288 v15 reports from unseen inputs beyond the device replay below.
At 14 settings per report, the original Go command, both decoder
revisions and Python produced byte-identical JSONL. We checked all
261,632 combinations in each of two key orders, without a deadline,
at powers of two from 1 through 2,048 ms and at the maximum unsigned
64-bit millisecond limit. The [cross-version test](https://github.com/seo-rii/durante/blob/3f0637d2e19bd924e046ed28ff0fe7444f6a9753/experiments/locality/test_worker_clock.py)
also alternates v15 and v15r1 on every line and checks the selected
submission limits against original reports. From the Durante checkout
set `DURANTE_TEST_REFERENCE` to the absolute path of the built
`durante-reference` executable and run
`PYTHONPATH=.:tests python3 -B -m unittest experiments.locality.test_worker_clock`.

Each JSONL stream starts with a strict object decode. For subsequent
compact objects in that field order the decoder checks every separator
and decodes each complete value. A layout change goes through the
general decoder. Both paths check JSON syntax, Unicode, required fields,
counter relationships, installation compatibility and the requested
limit on every report. Unescaped strings, Booleans and ordinary
integer fields can be read directly from complete values. A compact
activity object with a complete set of unsigned v2 counters now
needs only one field pass. The
decoder checks these counters with the worker's own validation
after reading locality. Incomplete, escaped and unusual layouts
take the general path, which also determines error precedence.

The stream retains the last installation and contract, plus up to four
recent locality, REP breakdown and REP locality values apiece. Reuse
requires an exact byte match for the individual object. Numeric objects
over 1,024 bytes skip the cache. A new decoder starts empty.

We timed the original command, the [activity decoder](https://github.com/seo-rii/aonohako/commit/be189225c1c00600fc1f14d16c59f759a361373c)
and the [scalar decoder](https://github.com/seo-rii/aonohako/commit/cc96c314ca5f46079377a5a9ccb6a2c1dae94cdd)
on the same 6,928 v15r1 reports at a 32 ms limit. Each prebuilt
Go 1.26.11 command ran once per format to warm up. We then ran
all six orders twice on one logical CPU. The final command used
less CPU than the original in 12 of 12 rounds and less than the
activity decoder in 11 of 12 rounds in each format. All outputs
matched. These are median process CPU times on a shared machine.

| Key order | Original | Activity | Activity and scalars | Reduction from original |
| --- | ---: | ---: | ---: | ---: |
| Sorted archive | 0.970 s | 0.559 s | 0.467 s | 51.83% |
| Worker | 0.982 s | 0.565 s | 0.462 s | 52.95% |

The change speeds up offline conversion. The server executable
remained byte-identical. Compare commands within each trial because
host load and elapsed time vary between trials.

In a separate eight-round trial we compared the activity decoder
with its immediate predecessor on 6,928 v15r1 reports. Each prebuilt
Go 1.26.11 command ran once to warm up, then eight times on one
logical CPU. Each pair alternated which command ran first. The
limit was 32 ms. All output bytes matched. The newer command used
less CPU time in eight of eight pairs and less elapsed time in
seven of eight for each format.

| Key order | Median CPU before | Median CPU after | CPU reduction | Median elapsed before | Median elapsed after |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sorted archive | 1.095 s | 0.752 s | 31.35% | 2.829 s | 2.308 s |
| Worker | 1.004 s | 0.667 s | 33.56% | 2.141 s | 1.483 s |

The larger equivalence check included another 288 reports from
[three new problems](https://github.com/seo-rii/durante/blob/4830ffa50789d42a805f17a5cf801dbca2f2d582/experiments/locality/CHANGE_PRESSURE.md).
All 204,736 report and deadline settings agreed between the old and
new binaries and the Python implementation. The optimized command
gave the same bytes in both field orders. The server binary remained
byte-identical. The saving applies to offline conversion.

An earlier cache comparison replayed 6,928 v15r1 reports in two compact forms, first with keys
sorted by the archive writer and then re-encoded from the Go worker's
`Report` type. Each pair ran the previous single-value cache and the
four-value cache at a 32 ms limit. We used prebuilt Go 1.26.11 binaries, one
logical CPU, one warm-up per binary and eight paired runs alternating
which binary ran first. The output bytes matched. Both CPU and elapsed
time decreased in all eight pairs for each format.

| Key order | Median CPU before | Median CPU after | Median elapsed before | Median elapsed after |
| --- | ---: | ---: | ---: | ---: |
| Sorted archive | 1.326 s | 0.812 s | 1.596 s | 1.039 s |
| Worker | 1.331 s | 0.795 s | 1.595 s | 0.980 s |

This comparison covers offline stream processing on a shared host.
The server binary was byte-identical across builds. To measure the
decoder alone, run

```sh
go test -run '^$' -bench '^BenchmarkV15DecoderStream' -benchmem ./internal/durante/reference
```

An earlier comparison replayed 6,640 v15 reports at 16 ms with three prebuilt commands
on one logical CPU. After a warm-up, each of the six possible orders
ran three times. The first two commands reused only installation and
contract objects. All three preserved the original estimate fields.
Both commands with the projection emitted identical bytes.

| Offline replay | Median process CPU | Median elapsed |
| --- | ---: | ---: |
| Original estimate | 2.110 s | 7.066 s |
| With worker projection | 2.224 s | 7.931 s |
| With projection and reuse of repeated counters | 1.975 s | 7.450 s |

Comparing runs within each round, reusing counter objects cut CPU
time in 13 of 18 rounds, with a median reduction of 12.1% against
the same projection. Elapsed time improved in nine rounds on this
busy host. This measures offline report processing only. It gives
no estimate of guest instrumentation costs or single-report savings.

An earlier experiment on 2,880 reports isolated the first optimization.
Reusing only the installation and contract reduced median elapsed
time from 658 to 465 ms, winning all 18 rounds. Python took 512 ms.
One Go report took 5.24 ms including launch. The input mix and host
load differed from the 6,640-report comparison.

To check the execution evidence and simulate output verdicts too,
save the full JSON result, including `status`, `verdict_source` and either
`work_measurement_observation` or `work_measurement`. Run these commands
from the Durante study checkout. They read the saved counters without
executing the submission again.

```sh
python3 -S -B experiments/locality/default_model.py --report result.json --limit-ms 1000
python3 -S -B experiments/locality/default_model.py --report results.jsonl --jsonl
```

A version 1 batch observation must be complete. For AC or WA the native
program must exit zero and the replay must reproduce its judged output.
After a native CPU timeout, the replay must pass the expected stdout
check. A wall timeout, unavailable observation or multi-role replay cannot
supply a batch estimate. The offline reader also rejects mixed batch and
per-role CPU records. For a calibrated native timeout, the reader checks
the scale, raw and normalized CPU times and any short-case repeats.
A failed repeat must end with the same CPU stop and no selected median.
An explicit measurement uses raw counters, so any raw CPU values in
that reply must agree with its selected CPU counters.
A local regression in Durante's `experiments.locality.test_timeout_evidence`
checks 72 real calibrated worker responses. It covers a CPU timeout on
the first, second or third execution and confirms that every full
response receives the same price as its ordinary replay.

The estimator requires uninterrupted measurements
with complete MOVS/STOS accounting. It checks the Aonohako installation
receipt against registered source, patch, launcher, client and runtime
core identities. Standalone Durante summaries lack that receipt.

If available, include `lang` from the request. All explicit language labels
must agree with the worker family and each other after trimming whitespace
and uppercasing the request name. Local checks also accept
C17, FORTRAN2018 and PASCAL. A static Go program produced correct output
but failed to finish engine shutdown in all eight local helper runs.
Those runs remain ineligible.

The estimate combines a startup cost with charges for observed work.
The optional positive integer `--limit-ms` overrides a top-level
`limit_ms` on each input row. With a limit, `simulated_over_limit` compares
`estimated_cpu_ns` with the deadline in nanoseconds. Equality fits.
When the result includes a supported stdout or file comparison, the
tool can also report `simulated_verdict`. For the frozen v15 prices,
the nested `worker_projection` uses the same output evidence and
compares its own time to the limit. It also omits the verdict when
the output check or the deadline is missing. All estimates are
`diagnostic_only`.

To compare with the native CPU samples, save the full automatic observation
responses as JSONL. Copy each request's effective `limits.time_ms` into an
optional top-level `limit_ms` annotation for deadline comparisons. The
response's `time_ms` measures elapsed time. Run this in the Durante checkout.

```sh
python3 -S -B -m experiments.locality.observations observations.jsonl
```

Use single, unnormalized runs with a selected CPU accounting source.
The reader checks the worker's 1 to 600,000 ms range for actual request
limits, the optional baseline split and raw process milliseconds. The
standalone simulator accepts hypothetical deadlines beyond this range.
Completed AC and WA supply duration measurements. CPU timeouts only
contribute to timeout and deadline counts. Each response counts once.
The `distance_to_limit_pct` counts group annotated requests by the
absolute difference between prediction and limit divided by the limit.
Each bucket ends at the indicated percentage, inclusive. The final
`over_30` bucket has no upper bound.

For repeated native, metered and native measurements on the same build,
use the [reference tool](durante-reference.md) with its built-in CPP20,
RUST2024 or long Rust corpus. Use a full collection with three to nine
repetitions per case. Keep default dispatch, host CPUID and ordinary
counters. Run this command from the Durante study checkout.

```sh
python3 -S -B -m experiments.locality.triplets /path/to/dataset.json
```

The tool applies the frozen prices to every metered run. It checks each
repeat against a 20% error bound around the case's native CPU median and
reports duration, spread and both REP byte partitions separately. It
cannot issue a policy or enable judging. In the 135 archived local
triplets, every repeat met 20% on 9/15 CPP20, 0/15 short Rust and 3/15
long Rust cases.

The development error band describes historical variation. It gives no
coverage guarantee on new workloads. `outside_training_support` lists
terms above the training maxima. `priced_from_rep_prior` identifies costs
based on traffic assumptions. Frequent small REP transfers lack a separate
startup charge per entry. Judge and shadow modes require a fixed CPUID
profile and independently qualified policies.

#### Evidence and limits

Replay the measurements and real deadlines from the Durante study checkout
with Python 3.11+ and NumPy.

```sh
OPENBLAS_NUM_THREADS=1 python3 -B -m experiments.locality --brief
```

These results use Durante `5d64073ea5b9` (packaged client SHA-256 prefix
`646c37af4b04`) and model `a30d8beb9a8f`. The development study fits
prices with one problem or one collection panel held out at a time.
Several panels informed later client changes. The worker replays use
one frozen price table. The following errors use native Milan CPU medians.

| Inputs | Median absolute relative error | p95 | Within 30% |
| --- | ---: | ---: | ---: |
| Development, held out by problem | 9.93% | 26.19% | 958/984 |
| Development, held out by panel | 11.37% | 27.82% | 953/984 |
| Earlier worker | 11.75% | 29.56% | 83/87 |
| SIMD and threaded worker | 7.63% | 28.55% | 61/64 |
| Other sizes for known solvers | 5.42% | 15.26% | 51/52 |
| Mixed inputs for known solvers | 20.13% | 30.47% | 30/32 |
| Other contest inputs | 24.15% | 89.72% | 21/36 |
| Four seeds at each of five sizes for eight known solvers, HTTP | 8.29% | 15.85% | 160/160 |
| Additional Atlas pairs, HTTP | 7.00% | 23.75% | 1,115/1,144 |
| Atlas subset with medians of at least 20 ms | 22.20% | 42.45% | 60/67 |
| Additional standalone `wait4` pairs, HTTP vs first Milan boot | 7.52% | 33.26% | 175/187 |

A separate search selected the penalty again with each entire problem
held out. It put 814/984 inputs within 20% and 958/984 within 30%.
At 20%, giving each problem equal weight yielded 84.27% and giving
each language equal weight yielded 78.31%. All inputs were within 20%
on 36/74 problems. For the ten problems represented only by Rust,
85/133 inputs were within 20% and the equal-problem mean was 65.97%.
The language groups cover different problem sets.

A submission must fit the same CPU limit on all its inputs. In the
original problem folds, 56/79 executables had a maximum estimate within
20% of their largest per-input median, and 76/79 within 30%. At 100 ms,
all 75 unambiguous suite decisions agreed and four were uncertain.
Choosing a common limit after scoring exposed seven errors at 30 ms,
including four missed timeouts and three false timeouts. These are
synthetic CPU comparisons using the available inputs.

In an earlier study, 25 of 35 reserved pairs were within 30% of both
Milan boot medians at first exposure. The current client reached 33/35
on replay.

Atlas covers 52 problems with known binaries. Of 1,144 pairs, 1,046
took at most 10 ms. All 27 taking at least 100 ms came from one coin
problem. On 60 pairs every native run took at least 20 ms and the range
was at most 10% of the median. Only 24 of those estimates were within
20% of the median.

The separate `wait4` study covers **187 new executable/input pairs** from
22 known binaries and 103 distinct inputs. At first exposure, 153 estimates
were within 30% of both Milan medians. Replaying the same inputs on the
revised sampler with unchanged prices raised this to 173. All 20 gains
came from one binary. The 173 include all 41 pairs with a first-boot
median of at least 10 ms. At hypothetical whole-millisecond limits
rounded outward from 90% and 110% of each first-boot median, 173 pairs
had consistent native readings on both boots. The estimates matched both
limits on 143 pairs, missed six timeouts and predicted 24 false timeouts.
A separate stress test chose one whole-ms limit that maximized unanimous
errors on boot one, taking the smaller limit on ties. At that same 5 ms
limit on both boots, the worker missed five timeouts and predicted four
false timeouts among 176 pairs with unanimous readings.

Page settings matter even on the same host. On 105 local table
initializations, allowing or disabling transparent huge pages left
all ordinary work counts unchanged. For 40 cases, no single estimate
was within 30% of both native CPU medians. The default model targets
the registered Milan environment. These runs add no Milan decisions.

In a separate check on four familiar connectivity inputs, a different
solver (`lazy_snapshot`) ran three times on one Milan boot. The worker
ranked all six pairs correctly but met 30% on only one of the four.
At a hypothetical 64 ms limit, two simulated timeouts would have
disagreed with all three native readings. Both studies use completed
timings and contribute no votes to the actual CPU limits below.

Another 27 combinations of known programs and inputs used one estimate
per pair. The estimate was within 20% of both boot medians for 15/15
pairs with native Aonohako reference times and 20/21 with standalone
`wait4` times. Nine pairs had both references. Eight met 20% on all
four medians. On eight, every worker time exceeded every standalone
time. These studies used different Milan instances. The worker runs
helped set earlier deadlines and supply no new timeout votes.

The timing boundary and processor matter. For 21 identical executable/input
pairs measured on separate Milan VMs, the same estimates were within 30%
of 20 Aonohako worker medians and 14 standalone `wait4` medians. On seven
of 40 long inputs measured on Milan and Sapphire Rapids, no single
prediction could fall within 20% of both medians.

#### Actual CPU limits

Each of 662 historical requests had six native votes across two GCE Milan
boots. Native runs disagreed on 12 requests. Of the 650 unanimous
requests, some differ only in metadata or expected output. Counting
each executable, input and CPU limit once leaves **624 unanimous
decisions across 254 pairs**. The remaining pair had only split votes.
The full set of 255 pairs covers 77 executables and 54 distinct inputs.

The packaged HTTP worker replayed each pair three times locally with
ordinary address randomization, ample limits and no live clock. On each
pass a single completed report supplied the estimate for every historical
limit on that pair. For a predicted finish, we checked the output against
the original oracle.

| Milan reference | Executable/input pairs | Correct CPU decisions per pass | Native timeouts | Split limits excluded |
| --- | ---: | ---: | ---: | ---: |
| Earlier panels, including development | 231 | 528/528 | 199 | 12 |
| Two new edit-distance inputs, seven solvers | 14 | 56/56 | 20 | 0 |
| New combinations of known executables and inputs | 10 | 40/40 | 30 | 0 |
| Total | 255 | **624/624** | **249** | **12** |

All three passes agreed on these limits, with zero missed or false
timeouts. The first pass also matched all 650 unanimous request outcomes
(340 AC, 61 WA and 249 TLE). Including split votes, it matched 3,932 of
3,972 individual replies. This replay includes development cases.
It cannot establish the error rate on unseen problems or qualify the
estimator for grading.

In 13 requests the judge used a different answer on the same eight
executable and input pairs. `experiments.locality.oracle_replay` ran
these alternate answers through the ordinary worker. On each of three
passes all 13 decisions were WA, matching all 78 native votes. These
are repeated checks of the same requests and add no new votes.

The separate `experiments.locality.nonzero_replay` check covers six
C++ runs that printed the correct answer and exited with code 1.
Under a 20 s allowance the default worker returned six runtime errors
with complete counters. The predictor rejected every full response.
At the original 96 ms limit the two Milan boots recorded 25 runtime
errors and 11 timeouts, including one pair with both outcomes.
These controls are excluded from the 624 decisions.

Retraining the same formula with the updated counters improved the
20% count from 814 to 868 out of 984 in fully nested problem folds.
When holding out each collection, the 30% count declined from 953 to
929. The refit missed two timeouts and predicted three false timeouts
on each worker pass. The estimator keeps the original prices. Run
`python3 -B -m experiments.locality.refit_check --nested-problems`
from the Durante study checkout to reproduce the comparison.

Across the three original passes the closest unanimous timeout was
117,589 ns over a 36 ms limit. The closest finish was 396,588 ns
below a 26 ms limit. A tie finishes. If
each estimate could vary by up to 1% of its value, one timeout could
be missed. At 5%, five finishes and four timeouts could change on at
least one pass. These are hypothetical changes to the recorded estimates.

A separate replay selected the 13 inputs where a change of at most
1 ms or 5% could flip a decision on any original pass. Each input ran
26 times with explicit measurement and 26 with automatic observation.
Both matched all 338 decisions per path when the Milan limits were
applied offline. The closest timeout was 114,241 ns over its limit
and the closest finish was 160,703 ns below. These repetitions check
stability on the same eight finishes and five timeouts.

Only 112 pairs had unanimous limits on both sides of completion.
Another 142 had a unanimous result on just one side and one pair
had only split votes. Separate ample native timings on both boots
were available for 165 pairs. Of their 392 unanimous limits, 25 were
within 10% of both native medians relative to the limit, and 11 more
nearby limits had split votes. The first estimate was within 20% of
both native medians on 159/165 pairs. Matching every unanimous
decision by itself forces that level of timing accuracy on just
6/165 pairs.

The estimator also reports where its development error band falls
relative to the deadline. The band was entirely on one side for
301/624 unanimous Milan decisions. On the separate local CPU study
below, 104/349 decisions met that condition. The model missed all
three native timeouts among those 104. A deadline outside this band
is insufficient to grant time credit.

#### Local CPU time and overhead

On a local EPYC 7B12, the same Milan prices put 40 of the 187 additional
pairs within 30% of fresh native worker medians. Local runs split on
25 limits. The model matched 215/349 unanimous decisions, missed 134
timeouts and predicted no false timeouts. Both Milan medians missed
131 of those same timeouts. Even the best single multiplier chosen
afterward leaves 43 errors. In a separate comparison matching
launch boundaries, the median ratio of local to first-boot Milan CPU time
was 1.35×.

A fresh local study ran C++ and Rust implementations of six problems at
four sizes, with a different seed at each size. For each of the 48 pairs
per schedule, the first ordinary report supplied the estimate. Six native
runs set the median. Three new native runs voted at each of two integer
limits bracketing that median.

| Schedule | Within 30% of local median | Correct unanimous limits | Missed timeouts | False timeouts | Split limits excluded |
| --- | ---: | ---: | ---: | ---: | ---: |
| CPU 1, first | 9/48 | 49/85 | 36 | 0 | 11 |
| CPU 3 | 16/48 | 49/85 | 36 | 0 | 11 |
| CPU 1, repeat | 13/48 | 49/87 | 38 | 0 | 9 |

Pooling native readings across schedules left 21 of 24 C++/Rust
comparisons with disjoint ranges. The estimates ranked all 21 correctly.
Only 10 of 24 time ratios were within a factor of 1.3 on every schedule.
Both implementation and language varied. For the longest increasing
subsequence input with 80,000 elements, the pooled ranges overlapped.
The model predicted C++ would finish first. Rust had the lower
native median on two of the three schedules.

A second study crossed both algorithms with both toolchains on 24
different inputs. Each problem used the same new seed at all four
sizes. On CPUs 1 and 3, the model was within 30% for 25/96 and 28/96
measurements. It matched 98/168 and 104/170 unanimous local decisions.
The six estimates per pair agreed on all these decisions.

| Relative speed comparison across both CPUs | Correct order on disjoint native ranges | Predicted ratio within a factor of 1.3 |
| --- | ---: | ---: |
| Different algorithms in one language | 41/42 | 18/48 |
| Same algorithm in C++ and Rust | 19/21 | 36/48 |
| Adjacent sizes of one implementation | 66/66 | 48/72 |

Code generation, library choices and startup still differ across
toolchains. These results describe the local CPU. They cannot be
combined with the historical Milan votes.

Another local comparison ran the archived C++ and Rust submissions
on all 78 inputs from the four development problems with both languages.
Each CPU ran four native and two explicit measurements per executable
and input. All 1,872 outputs matched exactly. The first estimate on each
CPU correctly ordered all 65 comparisons with disjoint pooled native
ranges. Only 53/78 time ratios were within a factor of 1.3 on both CPUs,
including 1/23 on coins. Implementations differ across languages.
The original pairs had 76/78 within 30% of Milan on each pass. The new
combinations have only local references and had 32/78 and 27/78
within 30% on CPUs 1 and 3. These runs add no Milan decisions.

#### Do relative costs behave like a CPU?

A separate local study used the ordinary v15 worker and the same
Milan prices on 16 problems. Each solver reads the same bytes
as its counterpart. CPU 1 and CPU 3 used opposite schedules and
six generous native trials each. Use the first ordinary measurement
in each direction. A stable result requires disjoint native ranges
in the same order on both CPUs. A correct result requires both
predictions to agree with that order.

| Same input, two solutions | Stable order correct | Correct with ≥25% native gap | Speed ratio within a factor of 1.3 on both CPUs |
| --- | ---: | ---: | ---: |
| Eight new C++ and Rust tasks | 77/80 | 71/73 | 85/128 |
| Four longer C++ tasks, GCC | 28/30 | 28/28 | 19/32 |
| The same four tasks, Clang | 31/31 | 31/31 | 10/32 |
| Follow-up on sliding medians | 9/12 | 8/10 | 9/16 |
| Four memory-sensitive Rust tasks | 24/24 | 24/24 | 5/32 |

The original eight tasks also had 145/145 correct stable comparisons
of adjacent input sizes and 42/48 for changes of input distribution.
At deadlines around 90% and 110% of each native median, the estimates
matched only 332/452 and 335/428 unanimous decisions. In the follow-up,
sorting the same numbers made a multiset implementation faster for
all eight pairs of inputs on both cores. Both estimates predicted
the opposite every time. A shared table of nonnegative prices for
the current 22 terms cannot reproduce all the independently repeated
native orders. See `experiments/locality/DEVICE.md` and the offline
comparison viewer in the matching Durante checkout. Keep verdicts
native. The virtual clock is diagnostic.

On all five groups together, the first predictions in both schedules
agreed with 169/177 stable orders. For direct launches with the same
executables and stdin, compare each first reading to the later 15 CPU
measurements on that core. Of 65 twofold slowdowns on both cores,
a single CPU run on each found 64 and Durante found 61. At a fourfold
slowdown the counts were 23 and 10 out of 24. During instrumentation
the guest used 5.98–6.17 times the native CPU time on the original
eight tasks, 2.56–2.72 times on longer C++ tasks and 3.44–3.61 times
on the memory-sensitive Rust tasks.

At eight fixed limits from 2 to 256 ms, take three actual votes on
each of two CPUs. Set aside the first vote per CPU. Among the 3,676
limits where the remaining four votes agreed, the two first votes
matched 3,659 and 3,652, and Durante matched 3,551 in each schedule.
At the 151 limits separating two solutions the respective counts
for both decisions correct were 141, 137 and 98. Even choosing a
single clock multiplier with all answers in hindsight reaches only
102. Changing the measurement can change that bound.

#### Check a proposed meter on the same programs

The separate [counter replay test](../internal/durante/reference/v15_counters_test.go)
accepts records from the Durante experiments without constructing a worker
report. It uses the embedded prices, checks the estimate in nanoseconds
and the limits immediately around it, and requires the installation
match flag to remain false. Supply an absolute path for `DURANTE_ROOT`
pointing to the corresponding Durante experiments checkout. Run from
the Aonohako root.

```sh
(
  set -eu
  counters=$(mktemp)
  trap 'rm -f "$counters"' EXIT
  (cd "$DURANTE_ROOT" && python3 -B -m experiments.locality.trial_counters writeback) > "$counters"
  AONOHAKO_TEST_DURANTE_COUNTERS="$counters" go test -count=1 -v -tags durante_v15 \
    ./internal/durante/reference -run '^TestV15Counter'
)
```

The Writeback replay verified 32,664 estimates from 86 earlier studies,
two new problems, the long cross-CPU inputs and the two historical
sets in both default and `durante_v15` builds. Native timing rows
never enter the counter stream.
See `experiments/locality/WRITEBACK.md` in the Durante checkout.

For the [copied row experiment](https://github.com/seo-rii/durante/blob/8ed5ad39d6ae9ebae43704a1802d464731b574cf/experiments/locality/ROWS.md),
replace `writeback` in the command above with `rows` and select
`-tags durante_v15r1`. The export includes 15,136 reports from 61
problems and 48 from six assembly controls. Both `rows/` and
`dispatch/` records must carry the expected worker projection as
well as the original estimate. The test verifies both in nanoseconds
and checks the simulated decisions at the neighboring millisecond
limits. Neither direct client has a worker installation receipt.

Following a row number through a register copy raised the estimate
for the Rust trie on 262,144 wide keys from about 21 ms to 31 ms.
Both direct clients still missed the 64 ms timeout. The packaged
v15r1 client stays at the revision listed above. Keep native verdicts
for grading.

For the [block entry comparison](https://github.com/seo-rii/durante/blob/06ffd07a6725f35da57297ff67927b251b53f72b/experiments/locality/ENTRY.md),
use `entry` in the export command. Each `entry/` vector also requires
both estimates. The Go test verified all 15,712 reports under the
default, v15 and v15r1 build settings. Both clients agreed on the
first simulated decision for each of 14,014 settled deadlines per CPU.
They still missed 93 timeouts and predicted 127 extra timeouts. The
shorter entry sequence did not improve total CPU cost.

#### Compare table and tree traversals

The [row period experiment](https://github.com/seo-rii/durante/blob/4366017868d852f3e840f9bf42113a30a109cb43/experiments/locality/CADENCE.md)
recovered the 64 ms timeout for the GCC trie and the 32 ms timeout
for the Rust trie on 262,144 wide keys. These inputs helped develop
the change. The 64 ms Rust timeout remained undetected.

The [matched replay](https://github.com/seo-rii/durante/blob/e5c5afc1387cda5b82f8ec0c673ccd88c6650757/experiments/locality/ROW_DEPENDENCIES.md)
compares three clients with the same native votes on 61 problems.
The installed v15r1 client agreed on 13,792 and 13,793 of 14,014
settled input limits on its two CPUs. The original direct client
agreed on 13,794 per CPU and the final signed loop client on
13,796. Both corrections were on wide tries. The final client
used 1.07% more CPU time than the original over the full paired
schedule.

For whole submissions, both the installed and original clients
agreed with 1,829 of 1,886 settled limits on each CPU. The final
client agreed with 1,831. It missed 46 timeouts and predicted nine
extra ones in all four runs. These errors affected 33 problems.
The installed worker used 5.95 times the native CPU time for the
1,804 matched combinations. Its measurements came from separate
worker runs.

We also tried [deadlines between the original limits](https://github.com/seo-rii/durante/blob/fedd7e2bb9dfc97838607a94f00a183b41abeac5/experiments/locality/WINDOWS.md).
Of 110 possible errors selected in advance, 69 were confirmed on
38 problems across two native runs. The installed estimate missed
63 timeouts and added six. Fourteen predictions held up and 27
remained mixed. This selection targets suspected errors and cannot
estimate their frequency across all submissions. The offline viewer
in that study shows the votes for each input and both runs.

On [three further problems](https://github.com/seo-rii/durante/blob/4830ffa50789d42a805f17a5cf801dbca2f2d582/experiments/locality/CHANGE_PRESSURE.md)
the public clock missed seven timeouts among 93 settled submission
limits. A branch adjustment corrected one. The [key layout test](https://github.com/seo-rii/durante/blob/f1c0cb531dd0cd949fc32d955c7c71e5ff927394/experiments/locality/KEYSLOTS.md)
isolated another source of error. Two inputs produced identical
complete worker measurements in all eight runs. Both inputs had a
5.995 ms estimate. At 16 ms, the dense input passed every native
vote and the spread input timed out every time.

A [second recording](https://github.com/seo-rii/durante/blob/ee8a39ec4167ede09b6d6e36e9c1bfb3c296c974/experiments/locality/REPORT_LIMITS.md#which-disagreements-repeated)
repeated all 1,056 native launches for the 88 inputs in the two
affected problems. Of seven sets of identical reports with conflicting
native decisions in the original comparison, only the key layout
pair still disagreed across eight held-out votes per input. A
deterministic function of the report and limit must misjudge at
least one of those inputs. Another input can still decide the
submission.

The [extended comparison](https://github.com/seo-rii/durante/blob/3f0637d2e19bd924e046ed28ff0fe7444f6a9753/experiments/locality/JUDGE_GRID.md#all-75-problems)
uses the same v15r1 clock for every problem. It compares 8,880
installed reports with 106,560 native launches. Of 2,400 submission
limits, 88 had mixed votes. Both first estimates missed 96 timeouts
and added ten on the remaining 2,312. The first native runs made
18 and 24 errors. The 20 problems added after calibration accounted
for 61 of the 106 worker errors. Metering the 2,220 inputs cost
6.15 times the native CPU time for the same number of completed
runs. Keep native judging enabled.

The [original comparison](https://github.com/seo-rii/durante/blob/827d13d90eb9722772bf1c3ad83e2b0f3aadd8a2/experiments/locality/JUDGE_GRID.md)
uses the same public worker clock on 8,368 reports and the original
100,416 native launches. It missed 85 timeouts and added nine across
2,186 settled submission limits on 71 problems. Another 86 had mixed
votes. On the 16 problems added after fitting the clock the error
count was 49 of 488. Across all 2,092 inputs with a build the installed
measurements consumed 6.04 times the native CPU time for the same
number of completed runs.

Even doubling all four estimates left eleven predicted passes that
timed out. We repeated the original native deadlines on all four
builds of those six problems. Nine errors recurred on the same
input across all eight held-out votes. Two became mixed. The
2,592 additional launches included 24 maximum-limit submission
controls, all of which passed.

The [motion experiment](https://github.com/seo-rii/durante/blob/827d13d90eb9722772bf1c3ad83e2b0f3aadd8a2/experiments/locality/PAIRED_UPDATES.md)
recovered all seven missed submission timeouts on the key layout
problem. The [integer operand experiment](https://github.com/seo-rii/durante/blob/827d13d90eb9722772bf1c3ad83e2b0f3aadd8a2/experiments/locality/INTEGER_OPERANDS.md)
then fixed six of nine errors on rainfall and credits but added five
false timeouts on individual inputs. On two new problems both
experimental clients and the installed worker missed the same
eight timeouts among 59 settled submission limits. Keep native
worker verdicts authoritative.

The [compute comparison](https://github.com/seo-rii/durante/blob/9f237266d6557fd81000ceae21279ee54341af7f/experiments/locality/COMPUTE_PAIRS.md#results)
kept the shift cost while recovering a read count from the same
word. That reduced the experimental submission error count from
76 to 72 on the earlier 71 problems. It also introduced three
false timeouts on individual inputs. The two new problems added
256 installed reports and 3,072 native worker launches. A second
3,072 launches repeated every native limit. All three clocks missed
the same six timeouts on ballots among 59 settled submission limits
across both problems. Five decisions remained split.

The [saved register comparison](https://github.com/seo-rii/durante/blob/1cc88717977be533eebdf4bae4dcf8d282a6af4a/experiments/locality/SAVED_UPDATES.md#results)
kept the same worker clock and prices. The two experimental
clients each made 72 submission errors on the earlier 71
problems. Counting all 73 development problems, saving a register
and recognizing reversed fields reduced errors from 79 to 74.
All five corrections were on ballots. There was one new false
timeout on a single ballot input at 8 ms.

On two new problems, both clients and the installed worker
missed the same five return interval timeouts out of 64
submission limits. All five recurred in a second native recording.
Across all 75 problems, the saved register client missed 69
timeouts and predicted ten extra ones among 2,312 settled limits.
In the paired runs, metered CPU time fell by 0.24%. The central
95% of changes after resampling whole problems ranged from 0.82%
lower to 0.33% higher. Keep native judging enabled.

The [offline viewer](https://github.com/seo-rii/durante/blob/1cc88717977be533eebdf4bae4dcf8d282a6af4a/experiments/locality/SAVED_UPDATES.md#replay)
shows whether an input that triggered a simulated timeout also
timed out unanimously in the worker. Select **전체 75개** for
the original comparison. The two smaller groups also show a
second native recording and the votes pooled by input.

A [diagnostic on return intervals and subset sums](https://github.com/seo-rii/durante/blob/8e559c9b210503e6a3c73ea9bb74abe557c13117/experiments/locality/TESTED_READS.md#results)
illustrates why an accurate submission verdict can be misleading.
Tracking paired reads before a zero test recovered two missed
submission timeouts. On one of those submissions, the client
predicted 11.51 ms for an input that timed out at 16 ms in all
eight native votes. It predicted 16.11 ms on a different input
whose votes were mixed. Only the other correction matched a
confirmed late input.

The [nearest XOR experiment](https://github.com/seo-rii/durante/blob/4f403cb267c325cc7a10d5ff1b1df7e7d1bb9926/experiments/locality/XORNEAREST.md)
tested new executables and inputs after the signed tree client was
fixed. The installed v15r1 clock agreed with 180 of 184 settled
deadlines per CPU. Both direct clients agreed with 179. The three
clocks each agreed on 29 of 30 settled submission limits. With a
single query the Rust trie still cost over twice its estimate.
That follow-up includes dictionary construction and has its own
counter stream.

For a cross-language check, run from the Aonohako root with
`DURANTE_ROOT` set as above. Use the [study checkout](https://github.com/seo-rii/durante/tree/210b5f3c2fe1ef433d5ccbf19475290981ad09a1/experiments/locality)
that includes all fifteen schedules for the common client comparison.
Every experimental row capture carries both the original
estimate and the worker projection. The older
arithmetic `feedback` capture carries just the original estimate.

```sh
(
  set -eu
  counters=$(mktemp)
  trap 'rm -f "$counters"' EXIT
  (
    cd "$DURANTE_ROOT"
    export PYTHONPATH="$PWD:$PWD/tests"
    for study in entry origins cadence feedback index-walk record-walk table-loop \
      warm-rows row-total tree-rows loop-rows final-rows row-holdout row-xor-count \
      row-changes row-keyslots row-updates row-operands row-compute row-saved row-tested \
      row-tested-pairs row-gather row-indexed row-indexed-baseline row-checked \
      row-reload row-ready-clients row-terminal row-uniform
    do
      python3 -B -m experiments.locality.trial_counters "$study"
    done
  ) > "$counters"
  test "$(wc -l < "$counters")" -eq 372200
  test "$(grep -c '"expected_worker_ns"' "$counters")" -eq 348336
  export AONOHAKO_TEST_DURANTE_COUNTERS="$counters"
  for tags in '' durante_v14r1 durante_v15 durante_v15r1
  do
    go test -count=1 -v -tags "$tags" ./internal/durante/reference -run '^TestV15Counter'
  done
)
```

Each build setting checks pricing and strict deadline comparisons
on the same 372,200 rows. Of these, 348,336 check both estimates
and 23,864 check the original estimate alone. The saved register
comparison contributes 19,040 rows. The separate experiment on
reads before a zero test contributes another 512. The full paired
read comparison adds 19,552, the indirect lookup comparison
adds 20,064 and the scaled index comparison adds 1,536.
The historical comparison with the installed library adds 19,040.
The bounds-check and stack-reload comparisons add 1,024 each.
Testing the same two libraries across ten recent problems adds
2,560. The final read and counter update comparison on those
problems and two independent ones adds 3,072. Comparing the installed
library and one fixed experimental client on both sets of worker
inputs adds 22,112.
Each comparison includes eight metered runs per case, four
per client, including inputs without matching worker votes.
The experimental clients have no installation receipt. Keep native
judging enabled.

#### Worker identity and CPU accounting

The [target-ready CPU baseline](https://github.com/seo-rii/aonohako/pull/346)
charges the increase in cgroup CPU time since the helper was
ready. Equal counters mean zero elapsed CPU time. A missing or
decreasing counter cannot establish a successful run. Independent
memory, wall and Durante work-clock failures keep their verdicts.

The archived v15r1 comparison ran the embedded development helper
without a separate cgroup per execution. It used the larger of the
process-clock peak and the final wait time after their respective
baselines. These measurements cannot establish accuracy for the
self-hosted cgroup path.

To reproduce the v15r1 captures, use the [recorded server source](https://github.com/seo-rii/aonohako/tree/588393980f84a4fed7bb8b47919de13c00056395).
Build `./cmd/server` with Go 1.26.11 on Linux amd64, `CGO_ENABLED=0`,
`-trimpath -buildvcs=false -tags durante_v15r1`. The capture script
checks the first digest for `--v15r1-` actions. The separate
[`--ready-` schedules](https://github.com/seo-rii/durante/blob/86a278be90c5456c708cf091b75330bcfbcc1e6e/experiments/locality/TARGET_READY.md)
use the [target-ready source](https://github.com/seo-rii/aonohako/tree/b46cbb6ae711dbce015926399936633d43637830)
and require the second digest.

| Server build | SHA-256 |
| --- | --- |
| Registered v15r1 | `e93b228c2c2bbec42c89474f95bb3cb0d4ad080cea0c10dc6c255322a86c529f` |
| With the target-ready cgroup baseline | `3ac86fcc2f56422f81d31e40d4ac45f9e287da22a39df605d0fd3755329953f5` |

The change also alters the `durante-reference` binary. Both builds
of `simulate -jsonl` reproduced the same output bytes on all 18,688
reports at the 14 settings above in both key orders. This checks
offline replay only. It does not measure the new server's CPU usage.

We separately ran the new server on the 64 registered return
interval and subset sum inputs. Both CPUs used the same embedded
helper setup and request hashes as the original recording. The
3,072 native launches and 256 ordinary v15r1 measurements all
reported `wait_rusage`. Both versions of the Go command and the
Python model agreed on all 3,584 combinations of new reports and
deadline settings.

All four passes kept the same submission predictions at all 64
limits. The 60 native verdicts settled in both recordings also
agreed. The new recording had four mixed verdicts, including
Rust records at 16 ms on return intervals. That accounts for the
change from five misses out of 64 to four out of 60. The other
four misses still had a confirmed timeout on the same input.
Of 512 input limits, 480 settled in both recordings and agreed.
Sixteen were mixed on the first build and 30 on the second, with
14 mixed on both. These checks remain separate from the 75-problem
totals.

The same target-ready build ran six more groups of 64 cases.
Each supplied 256 ordinary reports and 6,144 native runs in two
recordings at the original eight deadlines. All used `wait_rusage`.
On neighbor deletion and square counting, the installed estimate
missed four of 61 settled submission limits. Sampling the indexed
load that feeds a store recovered two, both on confirmed late
inputs. This group informed that rule.

On the independent permutation placement and maximum sum group,
the installed estimate missed one of 60 settled limits. The two
experimental clients both got all 60 right. Each missed one timeout
per recording at 32 ms. Those two submissions were among four with
mixed votes when both recordings were pooled. Keep the two groups
and the two server builds separate.

At [12, 20, 24 and 28 ms](https://github.com/seo-rii/durante/blob/41e31ac8191819f9fbe00cce6a4e405466c6941b/experiments/locality/READY_WINDOWS.md)
the same lookup estimates missed 11 of
30 settled submission limits in the first group and seven of 29
in the second. Only one submission limit across both groups was a
settled pass. We chose these intermediate limits after reviewing the
original results. The 7,680 additional native executions include
1,536 timing controls at 256 ms, excluded from the new verdict totals.
These follow-up measurements expose errors between powers of two.
They do not establish a general error rate.

One direct client with the changes through reloading array bases
missed 70 of 447 settled submission limits across the first ten
problems. The worker and the identical library launched directly
each missed 102. A further change recognizes a table lookup that
feeds a final read or an unlocked counter update. It fixed eight
of the 70 and another four on the two new problems, retail prices
and parcel balances. All four new corrections were on one GCC
price lookup at different limits. The eight misses on parcel
balances remained. The incremental comparison used 1.24% more
direct CPU time. The 61,440 worker responses for those twelve
problems include 4,608 controls at 256 ms on the intermediate grid.
The controls contribute to timing checks only.

The [same installed and experimental libraries](https://github.com/seo-rii/durante/blob/210b5f3c2fe1ef433d5ccbf19475290981ad09a1/experiments/locality/ONE_CLIENT.md#results)
then ran directly on all fifteen schedules without per-problem
tuning. The installed worker and the installed library launched
directly each made 106 submission errors on 2,312 settled limits
on the original 75 problems. Both made 123 on 535 settled limits
on the twelve newer problems. The experimental client made 74
and 79 respectively. The latter were all missed timeouts. The
44 corrections on those twelve problems each identified a
confirmed late input. The two new problems use the same worker
responses as the incremental comparison.

The [shared conversion check](https://github.com/seo-rii/durante/blob/210b5f3c2fe1ef433d5ccbf19475290981ad09a1/experiments/locality/ONE_CLIENT.md#one-order-preserving-conversion)
shows why rescaling alone cannot make the experimental clock
reliable. For any one nondecreasing conversion that accepts every
settled pass on all four runs, at least 106 and 54 settled timeouts
must be missed on one or more runs. The matched direct comparisons
used 7.31× and 7.87× native CPU time, excluding worker overhead.
Keep native judging enabled.

#### Other workload comparisons

A [fixed graph control](https://github.com/seo-rii/durante/blob/1d6b4c11dd748f8bf91daef4770c91e725527f0b/experiments/locality/SCC_LAYOUT.md)
shows how similar instruction counts can hide different memory costs.
Renumbering 65,536 vertices preserved the order of both searches in
Rust. On the local graph, the measured instruction count changed by
less than 0.02% while native CPU time rose by 30% to 43% across two
storage formats and two cores. The worker estimate rose by at most 3%.

On the 480 executable and input combinations above, the Address experiment
picked the faster method on both cores in 221/234 agreed comparisons.
It detected all 65 twofold slowdowns and 17/24 fourfold slowdowns.
It reproduced the sole winner in 125/151 limit comparisons on each
pass. These measurements used a development build outside the worker.
Its paired control was rebuilt without the worker source note. The
client changes raised total instrumentation CPU by 7.04% in that test.
See `experiments/locality/ADDRESS.md` for the independent timing and
worker experiments on new problems and `experiments/locality/CANDIDATES.md`
for the historical checks. Diagnostic builds have no accepted v15
worker identity. Only complete, eligible installed reports can enter
the `simulate` command above.

The default Go tests include two original worker reports. With the
Durante study checkout available, replay 2,880 original observations,
6,640 installed v15 receipts and 8,880 installed v15r1 receipts.
`TestDeviceTargetReady` reuses 256 of the original v15r1 receipts
and checks 1,792 additional ones from the second server. It pins the
archive and server digests of both builds, rejects reused response
hashes and checks opposite method orders on the two CPUs. It also
checks identical request order across builds for the shared group.
Each installed case runs twice on each of two cores, reversing method
order on the second pass. Both installations cover the same 1,660
original cases. The v15r1 set also covers 560 further cases across
the unseen, prospective, branch, nearest XOR, branch correction,
key layout, paired update, integer operand, compute and saved
register studies. The last four include rainfall, credits, drift,
coverage, ballots, rectangle sums, return intervals and subset
sums. The grids, challenges
and arrangements archives cover 48, 96 and 48 cases respectively,
including 24 each for brackets and lanes.
The tests run the reports through the production decoder, check the
installation and counter contracts, then verify that every field
survives re-encoding. The live raw budget stays in units of instructions
plus MOVS and STOS bytes.

```sh
for tags in '' durante_v14r1 durante_v15 durante_v15r1
do
  AONOHAKO_TEST_DURANTE_DEVICE_DIR="$DURANTE_ROOT/experiments/locality" \
    go test -count=1 -tags "$tags" ./internal/durante -run '^TestDevice'
done
```

In an earlier offline comparison, the Go and Python estimators produced
byte-identical JSONL for 9,520 v15 reports under 13 settings per report
(no limit, powers of two from 2 through 2,048 ms and the maximum uint64
limit). These 123,760 comparisons check agreement between implementations.
Native deadline accuracy is measured separately.

#### Instrumentation and transport costs

In a separate 80-input local comparison, sums of per-input median CPU
times put ordinary v15 at 3.22× native and 1.04× v14. With a live clock
the ratios were 3.66× native and 1.10× v14. A separate interleaved
comparison on the same inputs measured 1.052× CPU with the v15 clock
relative to v15 without it. These measure instrumentation cost.
Automatic observation also runs the native submission.

The [v15 protocol](../third_party/durante-v15/changes.patch) preserves
individual readouts across process and image changes. A forwarding proxy
and controller agreed on all 128 work objects and 64 execution receipts.
In each of two local automatic observation runs, all 136 replays completed.
Four native primaries timed out, leaving 132 duration comparisons per run.
Only 24 and 49 estimates respectively were within 30% of local CPU time.
The median absolute change between runs was 10.13% in local CPU time and
0.15% in the estimate.

#### Verify the collectors

To check raw-event compatibility, run the Durante differential test with a
built release CLI and a new absolute output path. This preserves malformed
bytes as well as successful aggregates for the Go collector.

```sh
python3 -B tests/differential_collect.py --collector-bin target/release/durante \
    --seed 20261111 --cases 10000 --timeout-seconds 3600 \
    --process-timeout-seconds 25 --export-passed "$CASES"
```

After a successful export, run the following in the Aonohako checkout with
the same `CASES` path. The test checks the pinned vector digest and case
sequence, rejects incomplete files, and compares the shared fields with
full unsigned integer precision.

```sh
AONOHAKO_TEST_DURANTE_CASES="$CASES" go test -count=1 -tags durante_v15 \
    ./internal/durante -run '^TestCollectorDifferentialReplay$' -v
```

The final campaign agreed across Rust, Python and Go on 1,300 accepted
and 8,700 rejected directories. The Linux microbenchmarks below isolate
event decoding, reading a two-process report and rejecting an oversized
event count. They exclude instrumentation and judge execution.

```sh
GOMAXPROCS=1 go test -tags durante_v15 ./internal/durante -run '^$' \
    -bench '^Benchmark(CollectDirectory|DecodeActivityEvent|DecodeV15Event|ReadOversizedEventCount)$' -benchmem
```

Across 16 paired local v15 checks, median decoding time per JSON event
fell from 20.876 µs to 15.955 µs and allocations from 36 to 13.
Median `CollectDirectory` time for two processes fell from 104.15 µs to
99.24 µs, with 13 of 16 pairs faster. These figures cover the collector
alone.

### Installation and qualification

Qualify time models against the final immutable worker image, engine profile,
and runtime options, including the selected CPUID profile. Build the reference
tool, worker and any control plane that forwards work measurements,
optional observations or model-bound requests with the same version tag.
Forwarded reports must match the engine profile and source commit of
the receiving build. Each qualification belongs to its recorded image
and profile. The offline `simulate` command can verify either measured
v15 revision without starting a worker.

All builds fix `-disable_traces -vm_size 32M -vmheap_size 32M`. Before
launch, the worker checks the runtime manifest's source, process-lifetime
patch, code-replay patch and actual release-core digest. Clients from v8 through
v15r1 also carry their source commit in the ELF file. A matching
worker requires that marker on the selected client, including when the operator
overrides its path. Missing or mismatched provenance refuses measurement.
Reports record the source commit, pinned runtime source/patch identities and the
actual SHA-256 digests of the launcher, client and release core in `installation`.
The runner checks the installation again after the execution tree stops.
`unchanged_before_after: true` means these observations matched; a changed or
unavailable installation discards all totals. This does not prove that an
administrator did not temporarily replace a file between the checks. Keep the
installation immutable and operator-owned for the lifetime of the service.
On Linux the worker reuses the last verified digests while the device, inode,
size, mode, owner, modification and change times of the manifest, release
core, launcher, client and runtime directories all stay the same, and only when
each of those paths last changed more than one second before that verification
began. Any write, permission change or replacement after that changes the
change time, so the next check reads and hashes the files again. This saves
reading and hashing about 3 MiB twice per measured execution.
The installation identity includes `runtime_code_replay_patch_sha256` in
addition to `runtime_patch_sha256`. Old seven-field identities remain readable
and retain their original values, but do not satisfy current installation
validation. Historical v6 reports bind to Durante `238193f` and can contain
the optional version 1 static block latency counter.
Upstream's large default virtual reservations can fail
before main under the ordinary C/C++ address-space bound. These options reduce
the engine's reservation budgets; no student CPU, RSS or address-space limit is
increased. Long-running code-cache and large-runtime behavior still need separate
qualification, and request bodies cannot override these engine options.

| Environment variable | Meaning |
|---|---|
| `AONOHAKO_DURANTE_FAMILIES` | Comma-separated enabled family IDs; empty disables measurement. Registered IDs: `cpp`, `cpython`, `pypy`, `native`, `jvm`, `dotnet`, `javascript-wasm`, `beam`, `scripting`, `scientific-functional`, `specialized`. JVM execution is rejected pending qualification in aonohako's sandbox. |
| `AONOHAKO_DURANTE_DRRUN` | Absolute trusted launcher path; default `/opt/durante/dynamorio/bin64/drrun`. |
| `AONOHAKO_DURANTE_CLIENT` | Absolute trusted client path; default `/opt/durante/lib/libdurante.so`. |
| `AONOHAKO_DURANTE_DISPATCH_PROFILE` | `default`, or the C/C++ diagnostic profile `glibc-2.41-sse2-v1`. |
| `AONOHAKO_DURANTE_RESOURCE_POLICY` | Optional strict JSON operator policy for separate raw CPU/wall/RSS diagnostic limits; disabled when absent. |
| `AONOHAKO_DURANTE_TIME_POLICY` | Optional strict `TimePolicy` JSON with every model field and positive integer coefficient explicitly supplied. Enables requested C/C++ reference-time estimates with a resource policy. |
| `AONOHAKO_DURANTE_TIME_MODELS` | Optional strict schema-1 (legacy) or schema-2 (effective runtime options) registry of shared coefficient models and explicit execution profiles. Mutually exclusive with `AONOHAKO_DURANTE_TIME_POLICY`; family registration alone enables no profile. |
| `AONOHAKO_DURANTE_RUNTIME_IMAGE` | Actual immutable Durante overlay image identity, in `sha256:<64 lowercase hex digits>` form, supplied by the operator from deployment metadata. Required with either time setting, independently of the model's profile bindings. |
| `AONOHAKO_DURANTE_CPUID_PROFILE` | Empty (default) exposes host CPUID. `x86-64-v1` or `x86-64-v2` makes the client report one fixed virtual processor to every application CPUID/XGETBV, so library and runtime dispatch, and therefore counts, do not follow the Cloud Run instance's processor. Complete reports carry the client's `cpuid_profile` receipt; a missing or different receipt makes the observation unavailable. Requires an enabled family. See [CPUID profiles](https://github.com/seo-rii/durante/blob/main/docs/CPUID_PROFILE.md). |
| `AONOHAKO_DURANTE_LATENCY_BOUND` | `v1` enables the static block latency counter for measured executions. Empty or `off` disables it. A complete report from an enabled run carries `latency_bound: {"version":1,"cycles_x16":...}` for the process tree. The unit is one sixteenth of a modeled cycle. |
| `AONOHAKO_DURANTE_MEMORY_OPERAND_BYTES` | Set to `v1` on v11 through v15r1 with an enabled measurement family and `AONOHAKO_DURANTE_LATENCY_BOUND=v1`. Empty or `off` omits the counter. A complete enabled report includes `memory_operand_bytes` with version 1 and the exact nominal byte total, including an observed zero. |
| `AONOHAKO_DURANTE_RUNTIME_DETERMINISM` | Empty or `off` (default) runs every launcher unchanged. `v1` pins runtime-internal nondeterminism of measured executions only: Node (`JAVASCRIPT`, and sources that run as JavaScript) gets `--predictable`, and CPython gets hash seed 0 (`-I` is replaced by `-s -P` and every `PYTHON*` variable except `PYTHONHASHSEED=0` is removed, because isolated mode ignores `PYTHONHASHSEED`); PyPy gets `PYTHONHASHSEED=0`, which it reads even under `-I`. Native targets and other launchers are unchanged. The options are part of the effective runtime-options descriptor, complete reports for a pinned launcher carry `runtime_determinism`, and an estimate requires the report to match the configuration. Schema 1 time models cannot bind a pinned launcher; use schema 2. Required by judge mode for `cpython`, `pypy` and `javascript-wasm`. Requires an enabled family. See [Runtime determinism](durante-runtime-options.md#runtime-determinism). |
| `AONOHAKO_DURANTE_JUDGE_MODE` | `on` enables work-based judging (virtual-millisecond verdicts) and shadow comparisons; `shadow` enables only non-deciding `work_measurement_shadow` comparisons; empty or `off` disables both. See [work-based judging](durante-judging.md). |
| `AONOHAKO_DURANTE_JUDGE_FAMILIES` | Comma-separated families a judge-mode request may ask to judge. Each must be an enabled, qualified measurement family. |
| `AONOHAKO_DURANTE_JUDGE_INTEGRITY` | `off` (default) trusts the counts; `plausibility` additionally requires the instrumented run's raw CPU time to be consistent with the converted work. |
| `AONOHAKO_DURANTE_JUDGE_INTEGRITY_RATIO` | With `plausibility`, the maximum believable ratio of instrumented raw CPU nanoseconds to converted virtual nanoseconds; a higher observed ratio withholds the verdict. |

For example, configure `AONOHAKO_DURANTE_FAMILIES=cpp` and add
`"work_measurement": true` to a normal run request with `"lang": "CPP20"`.
Canonical C and C++ profiles are selected by their source compilation kind.
**Bare `binary` is ambiguous and is rejected**, so enabling C/C++ cannot silently
turn on measurement for every other compiled language. Existing clients that
send only `binary` must supply the actual source-language profile for this mode.
New language families are independently registered by sibling files in
`internal/durante`, each with explicit source profiles/runtime aliases.

## Library dispatch control

Raw instruction counts depend on which library implementation runs. In the
completed Cloud Run experiment, identical public memcpy workloads differed by
roughly 9,205 times under default runtime selection. A controlled glibc profile
reduced that spread to about 1.00000133 times in four new Intel instances. These
were work-count results, not reductions by that factor in CPU time; other CPU
families and libraries still require qualification.

`glibc-2.41-sse2-v1` carries the exact reviewed CPU-feature masks and copy thresholds
from that experiment. It requires host glibc 2.41, checked using the fixed trusted
`/usr/bin/getconf` executable, and is rejected for non-C/C++ families. The response
records the profile and host version. This host check does **not** attest the
embedded libc or actual selected functions of a statically linked submission;
`target_libc_attested` therefore remains false. The profile is an explicit
controlled-environment diagnostic, not a universal instruction-cost model.

## Result contract

Selected fields of a successful lifecycle aggregate resemble:

```json
{
  "schema": 1,
  "client_version": 1,
  "metric": "bb_entry_app_instructions",
  "scope": "process_tree_user_code",
  "rep_bytes_enabled": true,
  "engine_profile": "dynamorio-11.3-durante-v7-vm32m",
  "authority": "diagnostic_only",
  "integrity_verified": false,
  "measurement_contract": {
    "version": 1,
    "backend": "dynamorio",
    "counter_integrity": "application_mutable",
    "trusted_verdict_eligible": false,
    "instruction_semantics": "basic_block_entry",
    "simd_weighting": "one_per_instruction",
    "cpu_time_conversion": null
  },
  "rep_telemetry_status": "movs_stos_only",
  "complete": true,
  "quality": "uninterrupted",
  "instructions": 123456,
  "rep_bytes": 8192,
  "rep_entries": 1,
  "rep_breakdown": {
    "version": 1,
    "movs_bytes": 8192,
    "stos_bytes": 0,
    "movs_entries": 1,
    "stos_entries": 0
  },
  "unsupported_rep_entries": 0,
  "processes": 1,
  "images": 1,
  "signals_observed": 0,
  "family": "cpp",
  "dispatch_profile": "default",
  "target_libc_attested": false
}
```

The full session report also includes the required `installation` identities.
The Go collector constructs `measurement_contract` itself after reading raw
Durante lifecycle events. It does not copy trust claims from the target. The
contract is also present on unavailable results. Remote observations with missing,
unknown, duplicate or promoted contracts are rejected; an absent false boolean
is not an explicit false claim. Matching a contract establishes compatibility,
not security or eligibility for a student verdict.

`rep_telemetry_status` is independent of instruction completeness: `disabled`
means REP counting was off; `movs_stos_only` covers the requested MOVS/STOS byte
extension; `partial` retains positive `unsupported_rep_entries`; `unavailable`
exposes no totals. A complete observation may contain partial byte telemetry or
explicit `signals_observed` quality. It remains diagnostic and cannot be used as
a trusted time result. The reference-time estimator rejects
partial REP coverage and interrupted observations.

`rep_breakdown` is optional version-1 detail of the existing totals, with
`movs_bytes`, `stos_bytes`, `movs_entries` and `stos_entries` as unsigned 64-bit
integers. The two byte counts sum exactly to `rep_bytes`; the two entry counts
sum exactly to `rep_entries`. Bytes are the selected repeat count (RCX or ECX)
times the element width at REP entry, not necessarily completed memory traffic.
Zero-count entries still add
one entry of their kind. A positive kind's byte count needs a positive entry
count. Unsupported REP instructions remain in `unsupported_rep_entries` and
are not attributed to either kind.

The current client advertises `rep_breakdown_version: 1` in each raw image start
and supplies all four flat `rep_movs_*`/`rep_stos_*` terminal counters. The Go
collector validates each selected end or successful exec checkpoint, then sums
the image/process tree. Failed-exec checkpoints are provisional and discarded.
Missing/mixed capabilities, incomplete selected counters, inconsistent sums or
overflow make the observation unavailable. Legacy raw streams with no capability
remain readable, with `rep_breakdown` absent rather than invented zero values.
When detail is present, every field is required; unknown versions, nulls and
noncanonical nested keys are rejected. REP-disabled observations have explicit
zero detail if the client advertises the capability. Incomplete, cancelled or
resource-stopped results omit the detail along with all other totals.

Ordinary, interactor and communication-role reports use this same optional
object. Forwarding and reference datasets preserve it without combining peers.
The existing reference-time formula still uses aggregate `rep_bytes`; adding
MOVS/STOS observations does not introduce new coefficients or qualify a model.

`instructions` is basic-block-entry application work, including loaded libraries
and generated code. Engine/client instructions and kernel work are outside that
count. REP MOVS/STOS requested bytes are a separate dimension; SIMD and ordinary
memory operations have different costs. The execution API does not convert these
counts into credited milliseconds. An explicit reference policy can produce a
separate diagnostic time estimate, described below; it is not a judgement policy.

`quality: signals_observed` records interrupted execution. Charging a whole block
at its entry can include an unexecuted tail when a signal arrives. Lifecycle
completeness therefore never means exact hardware-retired instructions. A normal
nonzero application exit may have a complete count; its existing runtime-error
verdict still applies.

A missing, killed, truncated, unsupported or inconsistent process image produces
`complete: false` with a bounded structural reason and **no aggregate instruction
or REP total**. It never becomes a valid zero. Original execution status is
preserved independently; a missing diagnostic report does not turn TLE into AC.
Trusted resource stops, cancellation and incomplete execution override a
target-written complete stream: all instruction and REP totals become unavailable.
Report files remain in the private per-run workspace and are removed with it.

## Interactive and communication observations

Ordinary communication v1/v2 responses include `communication_cpu_by_role`
after the worker runs the match processes. Seats appear in participant-index
order, followed by the manager. Each row carries the program ID, native CPU
limit in milliseconds, sandbox execution status, start and interruption flags,
and CPU usage. Two seats running the same program have different indices.
Preflight failures can return before role accounting exists.

Use `cpu_time_ns` for a role's precise reading when present. With CPU
normalization enabled, `raw_cpu_time_ns` records CPU time before calibration.
The legacy top-level `cpu_time_ms` sums the roles' individually rounded
milliseconds. A precise total requires a sample from every started role.
Interrupted roles can have measured CPU time even if they produced no complete
Durante report. The coordinator still determines the score, forfeit or judge
error. On a forwarded match an older worker can return millisecond totals
alone. A controller that cannot verify the additional role counters retains
the original outcome and omits the new timing details.

When a request also asks for Durante, join `work_measurements` to these
rows by role, program ID and participant index. In that mode the CPU
readings include instrumentation overhead. Ordinary matches record their
own CPU usage in a single execution of each role.

Set the top-level `work_measurement` flag to `true` to instrument both the
contestant and interactor, or every communication participant and the manager.
Each role uses its own Durante session and report directory. Interactive runs
require enabled, compatible source-language profiles in both `lang` and
`interactor.lang`. Communication retains its native-only execution contract and
requires a source-language profile such as `CPP20` in every referenced
`programs[].lang`; its top-level `lang` stays empty. Bare `binary` is rejected for
any measured role. Each family must be enabled, and the existing JVM qualification
gate and dispatch-profile restrictions still apply.

The response's ordered `work_measurements` array uses these identities:

| Mode | Role order | `program_id` | `participant_index` |
|---|---|---|---|
| Interactive | `contestant`, `interactor` | Same as the role | Absent |
| Communication v1 | All `participant` entries, then `manager` | Requested participant/manager program ID | Zero-based participant index; absent for manager |
| Communication v2 | Two `participant` entries, then `manager` | IDs in `participant_program_ids` order, then manager ID | Seat 0 or 1; absent for manager |

For example, one communication role has this shape; `report` contains the full
report contract described above:

```jsonc
{
  "role": "participant",
  "program_id": "solver",
  "participant_index": 0,
  "execution_status": "OK",
  "exit_code": 0,
  "report": { /* complete Durante report, including diagnostic contract */ }
}
```

`execution_status` records the sandbox's actual `OK`, resource failure, runtime
failure, or initialization failure before coordinator verdict attribution.
`termination_source` is present when a resource check or interruption supplies
one. A normal nonzero target exit can retain a complete diagnostic count; a
resource stop, cancellation, signal, or incomplete stream cannot. A completed
peer's report remains available when another peer fails. With observation alone
or a version 1 peer time budget, an accepted interactive
or match result can contain an unavailable participant report when the
interactor or manager finished first and the coordinator stopped that participant.
Version 2 interactive acceptance requires both roles to complete within budget.

These reports are separate observations, with no cross-role total. The singular
`work_measurement` field is absent for these modes. Remote forwarding checks the
role identities, source-language families, raw execution outcomes, and each
diagnostic contract. A pre-execution initialization failure may omit the array;
an executed composite request returns every role, including unavailable reports.
An early communication rejection that retains its existing runtime-error verdict
returns ordered unstarted roles with `execution_status: "Container Initialization Failed"`,
no exit code, and no report. This preserves the original admission or setup reason
without claiming that those programs ran.
The counts remain `diagnostic_only` with `integrity_verified: false` and
`trusted_verdict_eligible: false`.

The bool option uses the existing per-role CPU, wall, and memory limits;
instrumentation overhead is included. The separate `work_measurement_limits`
raw envelope remains restricted to ordinary single-program requests and is
rejected with interactive or communication requests. It does not silently expand
every peer's resource allowance.

### Per-role diagnostic time budgets

Peer time version 2 also supports online enforcement of operator-bound role
budgets. [Live role clocks](durante-judging.md#live-clocks-for-interactive-and-communication-roles)

Interactive and communication v1/v2 requests can additionally set
`work_measurement_peer_time`. It requires `work_measurement: true` and a version-1
budget for **every actual role**, identified by `role`, `program_id`, and the
participant's zero-based `participant_index`. Budget order is irrelevant;
communication-v1 seats running the same program still need separate budgets.
Each `time_ms` is an integer from 1 through 600000. Duplicated, missing, or extra
role identities are rejected. For an interactive request, add:

```json
{
  "work_measurement": true,
  "work_measurement_peer_time": {
    "version": 1,
    "budgets": [
      {"role": "contestant", "program_id": "contestant", "time_ms": 1000},
      {"role": "interactor", "program_id": "interactor", "time_ms": 2000}
    ]
  }
}
```

For communication, use `role: "participant"` with the requested program ID and
seat index for each participant, followed by a `role: "manager"` budget with its
program ID and no index. For example, two v1 entries may both have
`program_id: "solver"`, distinguished by indices 0 and 1. Non-participant roles
must omit `participant_index`.

Every role must have a selectable operator time policy for its declared source
profile, deployment image, and dispatch before execution or remote upload starts.
The [shared-model registry](#shared-models-and-approved-execution-profiles) lets
different approved source profiles select one model without duplicating weights.
Supported formulas use instructions with aggregate REP, instructions with separate MOVS/STOS costs, or the v1 latency counter with aggregate REP. A legacy single
policy is sufficient when every role uses its one approved source profile.
Requests supply budgets only; they cannot supply or override model coefficients.

After execution, each `work_measurements[]` entry gains a `time_budget` object:

```jsonc
{
  "version": 1,
  "authority": "diagnostic_only",
  "budget_ms": 1000,
  "estimate": { /* complete TimeEstimate, including model, coefficients and ns/ms */ },
  "exceeded": false
}
```

The comparison is strictly `estimate.nanoseconds > budget_ms * 1000000`;
equality does not exceed the budget. Only complete, normally exited,
uninterrupted observations with current installation/profile identity and
observed REP detail are convertible. A normal nonzero exit may retain an
estimate while its original verdict remains a failure. Coordinator stops,
cancellation and unstarted roles instead have `unavailable:
"execution_not_complete"`; absent or incompatible reports have
`observation_unavailable` or `incompatible_observation`. Signals, partial REP,
legacy missing REP detail, and arithmetic overflow yield
`observation_not_convertible`. Unavailable results omit both `estimate` and
`exceeded`. Other completed roles retain their own estimates when one role fails.
A pre-execution initialization failure may still omit the entire role array.

Version 1 compares the estimate after exit and leaves the native verdict,
score and match outcome in place. Version 2 can enforce each role's virtual
budget during execution. Both versions use the interactive or communication
request's per-role CPU, wall and memory safety limits, which include
instrumentation overhead. Standalone SPJs can use version 2 with roles
`contestant` and `checker` and two sequential raw limits.
[SPJ grading and clock receipts](durante-judging.md#standalone-special-judges)

The remote control plane independently selects each role's model and recomputes
the full result. It rejects different budgets, coefficients, estimates, reasons,
unsolicited results, and a downstream runner that ignores the requested option.
Configure the actual downstream execution image on both sides. Without this
option, `time_budget` is absent and the existing peer behavior is unchanged.
The integration fixtures use synthetic arithmetic weights only; they do not
supply calibrated production coefficients.

## Process trees and sandbox boundaries

The engine follows supported children and exec images. Parent and child counters
start independently, so the child's inherited pre-fork totals are not charged
again. Successful exec checkpoints terminate the old image; a failed exec uses
only the eventual cumulative end record. The Go collector verifies sequence,
lineage, process/image closure and uint64 overflow before summing.

The caller must finish/terminate the existing sandbox tree before collection.
The bounded collector admits at most 256 process files, 1 MiB per file, 16 MiB in
total, 4,096 events per process and 3,071 bytes per event. Directory-relative
no-follow opens reject symlinks, nonregular files and hardlinks; malformed or
changing reports fail closed. Record contents and counters are still target
controlled and **are not a tamper-resistant enforcement boundary**.

The sandbox chooses permissions and resource limits from the original runtime,
then adds the instrumentation wrapper. C/C++ still cannot create child processes;
network and privileged operations stay denied. Process aggregation is available
for runtimes whose existing sandbox policy permits children. Unsupported process
creation forms remain incomplete rather than silently dropping a child. Enabling
instrumentation does not grant fork, exec-related exceptions or additional memory.

## Validation

Focused tests cover configuration gates, exact parent/child and exec aggregation,
failed-exec deduplication, signal quality, missing children, missing thread ends,
overflow, malformed JSON and unsafe report files. Root integration tests use
precompiled C fixtures through the real sandbox. They check ordinary accounting,
interactive AC/WA and final-reply EOF, communication streams larger than pipe
capacity, participant forfeits, manager failure, resource stops, cancellation,
and per-role report retention. Unmetered behavior and remote verdict/accounting
forwarding have separate regression coverage.

Build the overlay target `durante-validation` from the same source as `runtime`,
then run it as root with networking disabled. Its default entrypoint executes:

```text
durante-execute.test -test.v -test.run ^TestDurante(Sandbox|ResourceEnvelope|TimeEstimate|Judge|Interactive|Communication)Integration$ -test.timeout 240s
```

After tagging that build `aonohako-durante-validation:local`, pass its actual image
ID to the competitive fixture. Use the validation image's ID, not its base
`RUNTIME_IMAGE` digest:

```bash
validation_image_id=$(docker image inspect --format '{{.Id}}' aonohako-durante-validation:local)
docker run --rm --user 0 --network none --read-only --memory 2g --pids-limit 256 \
  --tmpfs /tmp:rw,exec,mode=1777,size=268435456 \
  --tmpfs /work:rw,exec,mode=0755,size=268435456 \
  -e AONOHAKO_WORK_ROOT=/work \
  -e AONOHAKO_COMPETITIVE_RUNTIME_FINGERPRINT="$validation_image_id" \
  -e AONOHAKO_DURANTE_RUNTIME_IMAGE="$validation_image_id" \
  "$validation_image_id"
```

`AONOHAKO_TEST_DURANTE=1` makes missing root or missing installed artifacts a
failure. The communication fixture also requires the image fingerprint. Ordinary
local unit runs explicitly skip these image-dependent tests.
The integration image includes its compiler-produced fixtures; runtime images do
not need a compiler or Python just to run the meter or collector.

## Separate actual resource envelope

The legacy request above retains its existing resource/verdict behavior. To
experiment beyond nominal limits without treating instrumentation cost as student
TLE/MLE, a dedicated diagnostic runner can additionally configure:

```json
{"max_limits":{"cpu_time_ms":5000,"wall_time_ms":20000,"memory_mb":512},"memory_budget_mb":4096,"reserved_memory_mb":512}
```

Set this JSON as `AONOHAKO_DURANTE_RESOURCE_POLICY`. Values are illustrative,
not inferred overhead multipliers. `memory_budget_mb` must match the container's
actual allocation. Startup rejects a policy unless the maximum active run count
multiplied by its maximum RSS, plus the rounded-up work-root size and explicit
server reserve, fits that budget. This check covers envelope requests; use a
dedicated diagnostic runner rather than sharing it with unrelated workloads or
ordinary requests with larger allocations. RSS sampling can overshoot between
polls; the reserve is headroom, not a guarantee against container OOM.

The following envelope applies to ordinary supported-language requests.
Interactive and communication requests use their own per-role safety limits
for observation and for live clocks.

```json
{
  "work_measurement": true,
  "limits": {"time_ms": 1000, "wall_time_ms": 2000, "memory_mb": 128},
  "work_measurement_limits": {"cpu_time_ms": 4000, "wall_time_ms": 8000, "memory_mb": 512}
}
```

An explicit envelope includes all three actual limits. The
[deciding online judge clock](durante-judging.md#online-durante-clock) also accepts
the operator maximum as its default envelope. Actual limits must cover the
nominal limits and fit operator caps. CPU/wall are bounded to 600,000 ms and RSS to 4,096 MiB. Actual wall
must be at least actual CPU. The envelope accepts registered compatible families,
including stock CPython and PyPy; JVM execution remains rejected pending
qualification in aonohako's sandbox. Family registration alone is not runtime qualification.
The original request's nominal limits remain immutable. A private execution copy
supplies actual limits to the CPU watchdog, wall timer, RSS checks, final resource
checks, runtime memory settings and derived address-space limit. Startup CPU
normalization and short-run sampling are bypassed. Remote timeouts reserve the
actual wall allowance. `ignore_tle` cannot enable partial scoring after an actual
resource abort.

An unsuccessful envelope execution also clears work totals while retaining
installation/profile metadata. Its response remains `INIT_FAIL` with diagnostic
execution state; even a completed observation does not return student AC/TLE or
normalized CPU time. Ordinary requests with no measurement option retain their
existing execution and verdict path.

CPU and wall ceilings include instrumentation. RLIMIT_CPU remains the existing
coarse last-resort kernel guard; RSS is monitored rather than enforced atomically
by a per-run kernel cap on Cloud Run. The existing derived RLIMIT_AS is an address
space guard, not a physical-memory measurement. The container memory limit remains
the final shared OOM boundary. No CPU or memory overhead is subtracted.

Every envelope response has status `Container Initialization Failed`
(the existing `RunStatusInitFail` constant) to prevent legacy consumers from
mistaking diagnostic completion for an authorized student verdict. Its
`work_measurement_execution` records `authority: diagnostic_only`, the nominal
and actual limits, and one of `complete`, `incomplete`, `resource_exhausted`,
`cancelled`, or `failed`. A complete, normally exited run has
`output_matches`; failed or killed runs do not. `termination_source` preserves
which underlying resource check stopped execution. Raw CPU/RSS remain in the
ordinary measurement fields, with no normalization metadata or score. This is an
experimental wire contract, not a replacement production judge.

A complete counter report is not sufficient to override a forced termination.
The remote control plane rejects ordinary verdicts from an older downstream
runner that ignores the envelope, as well as mismatched envelope metadata. No
trusted credited-time or credited-memory policy is enabled by this change.

## Explicit reference-time calculator

`work_measurement_time: true` asks the execution API to apply the operator's
`internal/durante.TimePolicy` to a completed diagnostic observation. This option
requires `work_measurement: true` and an effective raw envelope. Diagnostic
requests supply `work_measurement_limits` explicitly. Time conversion accepts
ordinary registered source profiles explicitly covered by the operator's time
configuration. The legacy single policy retains its C/C++ scope. The shared-model
registry below can approve compatible families such as CPython and PyPy. JVM
execution remains unavailable pending sandbox qualification. Ambiguous `binary`,
SPJs, pipelines, entry modes, and steps do not support time conversion.
Interactive, communication, SPJ and multi-step runs use the separate
[`work_measurement_peer_time` option](#per-role-diagnostic-time-budgets) rather
than this ordinary envelope flag. Without this flag, the existing measurement admission
rules remain unchanged.

For the existing single-policy format, the operator must enable `cpp`, configure
a valid resource policy, and supply both `AONOHAKO_DURANTE_TIME_POLICY` and
`AONOHAKO_DURANTE_RUNTIME_IMAGE`. The time
policy's engine and dispatch profiles must match the measurement configuration.
Its `runtime_id` must exactly equal `<canonical source-language ID>@<image digest>`;
for example, `CPP20@sha256:<64 lowercase hex digits>`. A model for `CPP20` does
not also admit `C11` or `CPP17`. Source aliases resolve to their canonical profile
before this comparison. Existing single-policy configuration and response JSON
remain compatible.

### Shared models and approved execution profiles

Alternatively, set `AONOHAKO_DURANTE_TIME_MODELS` and leave
`AONOHAKO_DURANTE_TIME_POLICY` empty. A model stores one set of exact coefficients;
each profile selects a model ID/version and separately names its canonical source,
family, image, engine and dispatch. Several source languages can use the same model
without copying or fitting a separate set of coefficients for each language.

The following registry illustrates the shape only. **Its coefficients and
qualification IDs are synthetic, not a calibrated cross-language model.** Replace
the image placeholders with immutable image digests and qualification IDs with
records supporting each intended execution profile before configuring estimates.

```json
{
  "schema": 1,
  "models": [{
    "model_id": "shared-arithmetic-example",
    "model_version": 1,
    "reference_id": "arithmetic-fixture-only",
    "method": "weighted-work-nanoseconds-v1",
    "coefficients": {
      "instruction_ns_numerator": 1,
      "rep_byte_ns_numerator": 1,
      "ns_denominator": 1
    }
  }],
  "profiles": [{
    "source_language": "CPP20",
    "family": "cpp",
    "runtime_image": "<actual-overlay-image-digest>",
    "engine_profile": "dynamorio-11.3-durante-v7-vm32m",
    "dispatch_profile": "default",
    "model_id": "shared-arithmetic-example",
    "model_version": 1,
    "qualification_id": "synthetic-cpp20-example"
  }, {
    "source_language": "PYTHON3",
    "family": "cpython",
    "runtime_image": "<actual-overlay-image-digest>",
    "engine_profile": "dynamorio-11.3-durante-v7-vm32m",
    "dispatch_profile": "default",
    "model_id": "shared-arithmetic-example",
    "model_version": 1,
    "qualification_id": "synthetic-python3-example"
  }]
}
```

All fields are required except model `method`, whose absence means
`weighted-work-nanoseconds-v1`, and binding `cpuid_profile`. An explicitly empty
method is rejected. `cpuid_profile` names the virtual processor the binding's
qualification evidence used; a binding without it applies only while host
CPUID is visible, and a binding with it applies only when
`AONOHAKO_DURANTE_CPUID_PROFILE` is the same profile. The legacy single
`AONOHAKO_DURANTE_TIME_POLICY` accepts the same optional field with the same
rule. Estimates record the profile, and a report whose receipt differs is not
converted (`runtime_profile_mismatch`). The
registry accepts at most 32 models, 128 profiles
and 64 KiB of JSON. Unknown fields, duplicates, nulls, noncanonical source IDs,
unknown model versions and ambiguous profile bindings are rejected. Each model
ID/version is unique; each source/image/engine/dispatch/CPUID-profile combination
has one binding in schema 1. Schema 2 also includes the effective runtime-options ID in this key.
The optional `glibc-2.41-sse2-v1` dispatch profile retains its C/C++ restriction.

The source family must also be enabled in `AONOHAKO_DURANTE_FAMILIES`, and an
independent `AONOHAKO_DURANTE_RUNTIME_IMAGE` plus a valid resource policy are still
required. A registry may list other images or dispatch profiles, but only a binding
matching this execution image and configured dispatch is selectable. `profiles: []`
registers models without approving any execution. Adding a family or a model never
creates missing bindings. A `qualification_id` records an operator's approval; the
service does not verify that external record or infer CPU-time accuracy from it.
Adding a JVM binding cannot bypass its existing execution gate.

Schema 1 bindings match source, image, engine and dispatch only. They remain
unbound with respect to effective runtime options and must not be read as
qualification of every configuration within one image. Keep their runtime
profile, operator tuning, Python library mode and memory-derived heap settings
fixed to their evidence. Schema 2 additionally requires an exact generated
runtime-options descriptor for its explicitly supported launchers; mismatches
are rejected before local execution or remote upload, without fallback. See
[effective runtime options](durante-runtime-options.md) for migration, supported
launchers, operator inspection and the boundary of this configuration identity.
Neither format supplies qualification evidence or an enforceable live budget.

On one pinned CPU, changing the PyPy nursery from 4 to 256 MiB increased the same subset-sum submission’s peak RSS by 10.28× and minor faults by 15.98×. [Local PyPy nursery study](durante/local-pypy-nursery/)

Selection resolves to the existing `TimePolicy` and `time_estimate` response shape,
including the selected canonical `SOURCE@image` runtime ID. The runner and remote
control plane each hold independent immutable configuration snapshots. Neither
request payloads nor returned estimates choose the model or its coefficients.

These shared coefficients express a common mapping from observed machine work.
They do not require two implementations of the same algorithm to have identical
counts: interpreter, runtime, library and generated-code work is included. A shared
work-score definition is distinct from predicting actual CPU nanoseconds; CPU-time
accuracy requires representative held-out validation. The existing CPP20 corpus
does not qualify other language profiles, and this registry adds no production
weights or credited-time verdict policy.

### Single-policy example and result semantics

Use the actual final Durante overlay image identity from deployment metadata.
This value is an operator assertion; the service does not discover or attest its
own container image. A remote control plane must configure the same downstream
runner image and model. Its own frontend image is not the execution runtime.
The control plane recomputes the estimate from the returned raw observation and
its own configured policy and rejects mismatched model, coefficients, values,
availability, or nominal-limit comparison.

The following policy template illustrates the required fields. Replace the
image placeholder with the same digest supplied in
`AONOHAKO_DURANTE_RUNTIME_IMAGE`. **These coefficients are for arithmetic examples
only; production coefficients have not been selected or calibrated.**

```json
{
  "model_id": "arithmetic-example",
  "model_version": 1,
  "reference_id": "arithmetic-fixture-only",
  "runtime_id": "CPP20@<actual-overlay-image-digest>",
  "family": "cpp",
  "engine_profile": "dynamorio-11.3-durante-v7-vm32m",
  "dispatch_profile": "default",
  "instruction_ns_numerator": 1,
  "rep_byte_ns_numerator": 1,
  "ns_denominator": 1
}
```

All fields are explicit, and the integer weights and denominator must be
positive. A request supplies the opt-in flag and execution limits, never model
coefficients. For example, add these fields to a normal `CPP20` request:

```json
{
  "lang": "CPP20",
  "work_measurement": true,
  "work_measurement_time": true,
  "limits": {"time_ms": 1000, "wall_time_ms": 2000, "memory_mb": 128},
  "work_measurement_limits": {"cpu_time_ms": 4000, "wall_time_ms": 8000, "memory_mb": 512}
}
```

The policy computes:

```
estimated_ns = ceil((instructions * instruction_ns_numerator
                   + rep_bytes * rep_byte_ns_numerator) / ns_denominator)
```

The combined numerator uses exact wide arithmetic before rounding. Results that
exceed signed 64-bit nanoseconds are rejected; milliseconds round upward.
An explicit `method: weighted-rep-operations-nanoseconds-v2` instead uses
separate positive MOVS and STOS byte weights and requires observed REP detail;
see [separate MOVS and STOS costs](durante-rep-model.md) for configuration and
compatibility. Omitting `method` preserves the formula above.
Incompatible runtime/profile, incomplete counts, signals, unsupported REP, or
missing counters yield an error and no estimate. Successful results still have
`authority: diagnostic_only`. Model/reference identities and weights are retained
with the estimate. For a report containing 123,456 instructions and 8,192 REP
bytes, the example coefficients produce 131,648 ns and 1 rounded-up ms. Selected
response fields would be:

```json
{
  "status": "Container Initialization Failed",
  "work_measurement_execution": {
    "authority": "diagnostic_only",
    "state": "complete",
    "time_estimate": {
      "instruction_ns_numerator": 1,
      "rep_byte_ns_numerator": 1,
      "ns_denominator": 1,
      "method": "weighted-work-nanoseconds-v1",
      "authority": "diagnostic_only",
      "model_id": "arithmetic-example",
      "model_version": 1,
      "reference_id": "arithmetic-fixture-only",
      "runtime_id": "CPP20@<actual-overlay-image-digest>",
      "family": "cpp",
      "engine_profile": "dynamorio-11.3-durante-v7-vm32m",
      "dispatch_profile": "default",
      "nanoseconds": 131648,
      "milliseconds": 1
    },
    "nominal_time_exceeded": false,
    "time_estimate_eligibility": {"version": 1, "eligible": true, "reason_codes": []}
  }
}
```

`nominal_time_exceeded` compares estimated nanoseconds directly with
`limits.time_ms * 1,000,000`, using strict `>`; equality is not an exceedance.
It does not use the rounded `milliseconds` field and does not select AC/TLE.
The response retains raw CPU/RSS, `diagnostic_only`, initialization-failure
status, and no score or CPU normalization.

When conversion is unavailable, `time_estimate` and `nominal_time_exceeded` are
absent and `time_estimate_unavailable` explains why:

| Value | Meaning |
|---|---|
| `execution_<state>` | The diagnostic execution did not complete; suffixes include `resource_exhausted`, `cancelled`, `failed`, and `incomplete`. |
| `observation_not_convertible` | The raw observation completed but the estimator rejected it, for example because of signals, partial REP coverage, or numeric overflow. |
| `incompatible_observation` | A complete execution lacks a compatible diagnostic report. |
| `incompatible_time_configuration` | The configured model or runtime identity cannot apply to this observation. |

A complete raw observation can therefore retain its counts and `output_matches`
while its time estimate is unavailable. Admission or initialization failure
before an envelope execution can omit `work_measurement_execution` entirely.
Requesting a time estimate without an applicable operator policy is rejected
before target execution. Omitting the flag preserves the previous response and
does not automatically apply a configured model.

### Structured conversion eligibility

When `work_measurement_time` is requested and an execution envelope exists,
`time_estimate_eligibility` provides an additional versioned explanation. The
existing `time_estimate_unavailable` values above remain unchanged. For example,
a complete report with signals and unsupported REP work, evaluated with a v2
model but lacking operation detail, keeps its raw counts and reports:

```json
{
  "time_estimate_unavailable": "observation_not_convertible",
  "time_estimate_eligibility": {
    "version": 1,
    "eligible": false,
    "reason_codes": ["signals_observed", "unsupported_rep_entries", "rep_breakdown_missing"]
  }
}
```

Successful conversion has `eligible: true` and an explicit empty reason array.
Ineligible conversion has `eligible: false` and at least one code; it never
returns an estimate or nominal-limit comparison. This explains eligibility for
the selected diagnostic model, not measurement trust or a student verdict.
Signal/partial-REP exclusions remain strict. A missing legacy REP breakdown
blocks v2 even when combined bytes are zero; an explicitly observed, consistent
zero breakdown passes that requirement. V1 retains its legacy-detail behavior.

Version 1 evaluates stages in this order:

1. Execution completion. A stopped execution returns its execution code alone;
   discarded or nonexistent counters are not analyzed as if still observed.
2. The execution API's ordinary diagnostic-report validation, then model
   selection. Failure returns `incompatible_observation` or
   `incompatible_time_configuration` alone.
3. The estimator's policy validity, runtime/family/engine/dispatch binding, then
   controlled-dispatch host libc. Each failed stage stops before later checks.
4. Raw report eligibility. All applicable report codes are emitted, once each,
   in the table order below. Missing fields are not guessed as zero.
5. Exact arithmetic. Only otherwise eligible observations reach calculation;
   final int64 overflow returns `numeric_overflow` alone.

| Code, in canonical order | Meaning |
|---|---|
| `execution_cancelled` | The execution context was cancelled. |
| `latency_bound_missing` | The selected timing method requires the version 1 latency counter. |
| `latency_bound_invalid` | The observed bound is incompatible with the instruction total or counter version. |
| `execution_resource_exhausted` | A raw resource limit stopped execution. |
| `execution_failed` | Execution failed before a convertible completed result. |
| `execution_incomplete` | Execution did not provide a completed diagnostic observation. |
| `execution_not_complete` | Defensive fallback for another noncomplete internal state; remote envelope validation still rejects unknown states. |
| `incompatible_observation` | The API's complete-report contract is not satisfied. |
| `incompatible_time_configuration` | No valid selected policy applies. |
| `runtime_profile_mismatch` | Runtime ID, family, engine or dispatch differs from the selected policy. |
| `host_libc_mismatch` | The controlled dispatch does not report the required host libc. |
| `report_contract_mismatch` | Schema, metric, scope, authority or diagnostic contract is incompatible. |
| `incomplete_accounting` | The report is incomplete or carries an incompleteness reason. |
| `signals_observed` | At least one signal was observed; handler work is not silently treated as uninterrupted work. |
| `invalid_accounting_quality` | The quality label contradicts the signal count. |
| `incomplete_process_tree` | Process/image counts do not describe a complete tree. |
| `rep_disabled` | REP collection was disabled. |
| `counters_missing` | At least one required instruction/REP counter is absent. |
| `invalid_counters` | Instructions are zero or positive REP bytes have no REP entry. |
| `unsupported_rep_entries` | Unsupported REP work is present, so full REP coverage is unavailable. |
| `rep_telemetry_mismatch` | REP status, enabled mode or optional breakdown contradicts its totals. |
| `rep_breakdown_missing` | V2 lacks an observed operation breakdown. |
| `numeric_overflow` | The final rounded time cannot fit int64 nanoseconds. |

The object has exactly `version`, `eligible` and `reason_codes`; all three are
required when present. Nulls, unknown codes, duplicates, reordered codes,
contradictory eligible/reason states and noncanonical field spellings are rejected.
Older remote runners may omit the whole object. Absence stays absent and means
the explanation was not supplied; it is not successful qualification. The remote
control plane still recomputes the estimate and legacy unavailable string with
its own model. If eligibility is present, its complete ordered contents must also
match recomputation. Removing it cannot bypass the previous validation.

No eligibility is emitted without the explicit time request, and raw corpus
collection/fitting rejects unsolicited conversion metadata. `TimePolicy.Estimate`
and `EstimateWithEligibility` share one gate and exact-arithmetic implementation;
reference collection reuses the raw `Report.TimeConversionEligibility` checks.

For actual API corpus collection, exact train-only fitting and held-out error
gates, see [runtime reference-time qualification](durante-reference.md). The tool
exports a candidate policy only after the entire full corpus passes; its CI
smoke collection does not qualify production coefficients. CPP20 remains the
default corpus; CPython, PyPy and Rust require an explicit language selection and
produce separate runtime datasets. Passing one dataset does not qualify a common
model across those runtimes.

There is deliberately no default coefficient based on the observed 3.1× CPU
cost or the two-submission experiment. A representative reference workload set
and held-out validation are needed before choosing production coefficients, and
the application-writable counter's trust boundary must be resolved before using
it to authorize AC/TLE. The fixed host glibc check does not attest target libc.

For the memory experiments and the demonstrated limitation of native replay,
see [Memory policy evidence](durante-memory-policy.md).

## Consolidated runtime integration

The common integration now contains the runtime registrations, fixtures and
historical evidence from the former family PRs #86–#95. Every family uses the
same Durante native client and bounded collector. Configuration remains opt-in;
no family is enabled automatically. See the family documents in
[`durante/`](durante/) for recorded compatibility and coverage gaps.

Python uses the installed stock CPython/PyPy executable, including its executed
native extensions and shared libraries. The earlier PR #84 rebuilt CPython with
LLVM-IR instrumentation and used separate PyPy JIT hooks; those partial counters
are superseded by Durante for this integration. Historical results are not
reinterpreted as Durante measurements. The reusable hashlib/zlib scaling corpus
and fresh verification procedure are described in
[Python qualification](durante/python-qualification.md).

Resource envelopes use the same raw CPU/wall/RSS protection for all admitted
families and bind complete reports to the request's exact runtime family. The
C/C++ glibc dispatch profile remains C/C++ only. The pinned client preserves full
application state across counting calls, including the state needed by JVM fault
handlers. Upstream JVM startup and runtime checks do not qualify aonohako's
runtime image, fixed reservation budgets or sandbox: JVM metadata stays
registered, but measurement remains refused until those checks pass here.
Invalid, killed or incomplete accounting never yields a usable total.
Other unqualified runtime paths remain documented and require their actual
image/sandbox tests before operator enablement. Consolidation does not grant
additional child-process or network permissions.

All envelope responses retain diagnostic-only authority and never grant student
AC/TLE or credited memory. Stable instruction counts cannot establish adversarial
counter integrity, calibrated milliseconds, or an instrumentation-free RSS peak.

The managed-runtime algorithm panel adds ordinary JVM, Erlang/OTP, PyPy and Node.js submissions for subset-sum bitsets and Euler trails, each at three sizes with independently generated answers. [Run or export the 24-target panel](durante/managed-algorithms/)
