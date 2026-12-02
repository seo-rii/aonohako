# aonohako SSE Protocol

The canonical numeric request and capture limits are generated from code in
[Public request limits](limits.md).

Both `/compile` and `/execute` open SSE streams and terminate with exactly
one `result` event.

`GET /capabilities` is a non-SSE discovery endpoint. It advertises protocol
features independently from platform isolation capabilities. An embedded
Pipeline V1 runner returns `pipeline-v1` plus its versions, deployment
`max_steps`, executors, artifact sources and limits, and final judges. Remote
control planes fail closed because the current remote protocol does not
negotiate downstream capabilities. See
[Pipeline V1](pipeline-v1.md) for the request contract and security invariants.

When `aonohako` is configured with remote execution transport, the local server keeps the same SSE contract for `/compile` and `/execute`. `/execute` forwards `log`, `image`, `error`, and `result` from the remote runner for legacy modes, except that request-level `emit_logs=false` suppresses contestant stdout/stderr `log` events. Pipeline V1 requires an authenticated worker capability check and confirmation on the execution response. Pipeline streams expose the native outcome and verified per-step observations while keeping artifacts and checker output private. `/compile` returns the remote compile result with the same buffered `log` and `result` shape, also honoring `emit_logs=false`.

## Bind execution to a calibrated worker

An authenticated direct embedded helper exposes a bodyless `GET /internal/worker-instance`. It returns HTTP 204, `Cache-Control: no-store` and an opaque `X-Aonohako-Worker-Instance` response header containing 32 lowercase hexadecimal characters. The value lasts for one server lifetime. Discovery uses the same authenticated worker eligibility as the Pipeline V1 worker capability (bearer credentials or a signed or source-verified platform principal).

On a configured Cloud Run Linux amd64 service with service, configuration and revision markers, one active execution slot and raw CPU accounting (the default, with CPU normalization disabled), discovery additionally returns `X-Aonohako-Worker-Clock-Profile: milan-7b13-pinned-v1` when every visible CPU reports the AMD EPYC 7B13 model and all server threads have the same single logical CPU in their actual affinity masks. The server checks the current placement on each discovery. Unknown models, mixed CPUs, unreadable metadata, differing masks and changes in thread membership during discovery leave the header absent. The instance ID and HTTP 204 remain available. A client requiring this placement must require the exact profile value. The operator must maintain the enrolled one-vCPU Gen2 settings, request concurrency one, startup CPU boost disabled and fixed affinity for the worker's lifetime. Clock error for that placement requires separate measurement against a reference CPU.

Send that exact instance header on each `POST /execute` that needs the calibrated worker. Check the echoed header before using its CPU measurement. HTTP 412 with `worker_instance_changed` means a different worker received the request. It returns its own ID and stops before execution. Invalidate the old calibration, enroll the new worker and retry. A service URL can route consecutive requests to different processes. The header supplies a precondition for each request. Requests without the header use the ordinary execution path.

The Python fleet client uses these endpoints to refresh a replaced worker and restart a pending judgment from its first vote. [Submit to five calibrated workers](fleet-clock.md)

## Event Types

| Event | Emitted by | Description |
|---|---|---|
| `progress` | both | Acceptance, queue position, and start notifications |
| `image` | `/execute` | Real-time image frames from sidecar output |
| `log` | both | buffered stdout / stderr payloads emitted before `result`; omitted when `emit_logs=false` |
| `result` | both | **Final** response (exactly once per request) |
| `error` | both | Terminal error (emitted **before** `result` on failure) |
| `heartbeat` | both | Periodic keep-alive |

---

## `/compile` Event Flow

```
Client                        aonohako
  |--- POST /compile --------->|
  |                            |  (if shared queue is full → 429)
  |<-- progress (accepted) ----|
  |<-- log (buffered stderr) --|  (omitted when emit_logs=false)
  |<-- result (CompileResp) ---|
```

### `progress`

```json
{"stage": "accepted", "request_id": "compile-1", "queue_pending": 0}
```

### `result` (CompileResponse)

```jsonc
{
  "status": "OK",                        // "OK" | "Compile Error" | "Timeout" | "Invalid Request" | "Internal Error"
  "artifacts": [
    {
      "name": "Main",                    // artifact filename
      "data_b64": "<base64>",            // base64-encoded binary/bytecode
      "mode": "exec"                     // "exec" for executables, "" for data
    }
  ],
  "stdout": "",                          // compiler stdout, capped at 1 MiB
  "stderr": "",                          // compiler stderr, capped at 1 MiB
  "stdout_truncated": false,             // true when stdout exceeded the compile capture cap
  "stderr_truncated": false,             // true when stderr exceeded the compile capture cap
  "reason": "",                          // human-readable failure reason, capped at 1 MiB
  "reason_truncated": false,             // true when reason exceeded the compile diagnostic cap
  "reason_code": ""                      // optional machine-readable reason, e.g. "memory_limit_exceeded"
}
```

`/compile` emits compiler output as `log` events by default. With
`emit_logs=false`, those events are omitted while the final result retains its
captured compiler diagnostics. Failed compilation still emits a structural
`error` event without copying stdout/stderr into that event.

Compile artifacts are limited to 512 files, 16 MiB decoded per file and 48 MiB
decoded in total, with at most 4096 bytes per artifact name. Their Base64
padding, names and JSON-escaped diagnostics fit the compile-specific 96 MiB
SSE event budget; a `data:` line allows that payload plus its seven framing
bytes. The complete stream is limited to 128 MiB, including duplicated logs,
errors, progress and heartbeats. The producer reserves a full result frame
before emitting auxiliary events and never truncates artifact data to fit.
The final combined artifact list is checked again at the API boundary, including
its encoded wire size. An invalid or over-budget list produces an `Internal Error`
result with no artifacts and bounded diagnostics.
Execute streams retain their separate 64 MiB line/event and 128 MiB stream
limits. Update remote control planes before runners: older compile readers
still reject results larger than their 64 MiB limit.

---

## `/execute` Event Flow

```
Client                        aonohako
  |--- POST /execute --------->|
  |                            |  (if shared queue is full → 429)
  |<-- progress (accepted) ----|
  |        ...waiting...       |  (queued until slot available)
  |<-- progress (start) -------|
  |<-- image ------------------|  (if sidecar image output)
  |<-- log (buffered stdout/stderr) --|  (omitted when emit_logs=false)
  |<-- result (RunResponse) ---|
```

### `progress`

```json
{"stage": "accepted", "request_id": "execute-1", "queue_position": 0, "active_runs": 1, "queue_pending": 0, "ts": 1700000000000}
{"stage": "start", "request_id": "execute-1", "ts": 1700000000100}
```

### `image`

```json
{"mime": "image/png", "b64": "<base64>", "ts": 1700000000500}
```

### `log`

```json
{"stream": "stdout", "chunk": "hello world\n"}
{"stream": "stderr", "chunk": "warning: ..."}
```

Both endpoints emit output events by default for compatibility. The request
may set `emit_logs=false` to omit them. Output capture, judging, truncation
metadata, and the final `result` event are unchanged. When logs are disabled,
a terminal `error` event uses only the structural reason or fallback and does
not duplicate stdout/stderr before `result`.

### `result` (RunResponse)

```jsonc
{
  "status": "Accepted",                 // see Status Codes below
  "time_ms": 42,                        // compatibility alias for wall_time_ms
  "wall_time_ms": 42,                   // wall-clock execution time (ms)
  "cpu_time_ms": 30,                    // authoritative target CPU time; normalized only when explicitly enabled (ms)
  "raw_cpu_time_ms": 49,                // scheduled host CPU time before Cloud Run normalization (ms)
  "process_cpu_time_ms": 55,            // diagnostic raw helper + target process CPU time (ms)
  "cpu_time_normalization": {           // present when this runner normalized CPU time
    "method": "go-fixed-int-v1",
    "scale_ppm": 600000,
    "reference_time_ns": 60000000,
    "observed_time_ns": 100000000
  },
  "memory_kb": 8192,                    // best observed target peak memory (RSS/cgroup, KB)
  "exit_code": 0,                       // nullable; process exit code
  "stdout": "",                         // response-clipped stdout (default max `64 KiB`; explicit max `8 MiB`)
  "stderr": "",                         // response-clipped stderr (same caps; returned on non-zero exit)
  "stdout_truncated": false,            // true when stdout exceeded the capture cap
  "stderr_truncated": false,            // true when stderr exceeded the capture cap
  "reason": "",                         // failure reason
  "reason_truncated": false,           // true when the wire budget clipped this diagnostic
  "verdict_source": "stdout",           // diagnostic source that selected the final verdict, when known
  "score": null,                        // nullable float; SPJ, interactive, or communication score (0.0–1.0)
  "started_participants": 64,           // communication-v1 only; participant targets whose exec was confirmed
  "steps": [                            // present for two-step or interactive `/execute` requests
    {
      "id": "encode",
      "program_id": "encoder",
      "status": "Accepted",
      "wall_time_ms": 12,
      "cpu_time_ms": 8,
      "raw_cpu_time_ms": 13,
      "memory_kb": 4096,
      "handoff_bytes": 128
    },
    {
      "id": "decode",
      "program_id": "decoder",
      "status": "Accepted",
      "wall_time_ms": 30,
      "cpu_time_ms": 22,
      "raw_cpu_time_ms": 36,
      "memory_kb": 8192
    }
  ],
  "sidecar_outputs": [                  // captured sidecar files
    {"path": "result.txt", "data_b64": "<base64>"}
  ],
  "sidecar_errors": [                   // optional rejected sidecar diagnostics
    {"path": "debug.txt", "reason": "file too large"}
  ]
}
```

When `work_measurement: true` is requested from a Durante-enabled runner,
ordinary runs add a singular `work_measurement` report. Interactive and
communication-v1/v2 runs instead add `work_measurements`: an ordered array of
`role`, `program_id`, optional `participant_index`, `execution_status`, optional
`exit_code` and `termination_source`, and `report`. Interactive order is
contestant then interactor; communication order is participants by zero-based
index followed by manager. The execution status is the raw sandbox status,
before a manager/interactor verdict reinterprets coordinator shutdown. Each
report retains its `diagnostic_only` contract; instruction counts never replace
CPU or memory fields or determine a verdict. A failed role exposes unavailable
totals while already completed peers can retain theirs. A pre-execution
initialization failure may omit the array. Forwarding rejects missing, repeated,
misidentified, or incompatible role reports after execution.
An early communication runtime-error response supplies unstarted role entries
with initialization-failure execution status and no exit code or report, retaining
the existing outer failure reason.
See [Durante diagnostics](durante.md#interactive-and-communication-observations).
The `work_measurement_limits` envelope remains ordinary-only and is rejected for
interactive and communication requests.

A complete report can include `rep_breakdown` with `version: 1`, `movs_bytes`,
`stos_bytes`, `movs_entries` and `stos_entries`. It partitions the existing
`rep_bytes`/`rep_entries` totals using unsigned 64-bit counters and survives
SSE forwarding for each role. An absent object means legacy unspecified detail;
explicit zeros remain zeros. Malformed detail is rejected, and unavailable
reports omit it. This extension keeps report schema 1 and the existing time
formula. See [the result contract](durante.md#result-contract) for byte semantics
and current installation/profile compatibility.

With explicit `work_measurement_peer_time` budgets, interactive and communication
v1/v2 results additionally attach `time_budget` to each role. It contains
`version: 1`, `authority: "diagnostic_only"`, the matched `budget_ms`, and either
`estimate` (the full time-estimate model and coefficients) plus `exceeded`, or an
`unavailable` reason with both estimate/comparison fields absent. The comparison
is strictly `estimate.nanoseconds > budget_ms * 1000000`, including false at
equality. Results stay in canonical role order even when request budgets are
reordered; seats using the same program remain separate.

Only normally exited complete convertible roles receive estimates. Coordinator
stops and unstarted roles return `execution_not_complete`; missing/incompatible
observations or signals/partial REP/missing detail/overflow remain unavailable.
One role's failure does not discard another completed role's estimate. Status,
score, match outcome, raw counters, CPU, and RSS remain unchanged. These are
post-execution diagnostics, not online stopping or expanded raw-resource limits.
The option cannot use the ordinary time flag or resource envelope. Without the
option, `time_budget` is absent. Remote forwarding requires every requested role's
budget result and recomputes it from the independently configured operator model;
unsolicited `time_budget` results, mismatches, and old runners ignoring the option are rejected.
See [per-role budget configuration](durante.md#per-role-diagnostic-time-budgets).

An ordinary envelope request with an explicitly approved source/runtime profile can opt into
`work_measurement_time: true`. With a compatible operator model, the final
`work_measurement_execution` includes `time_estimate` containing the model ID and
version, reference/runtime identities, family, engine/dispatch profiles, exact
integer coefficients, method, `diagnostic_only` authority, and estimated
`nanoseconds`/rounded-up `milliseconds`. `nominal_time_exceeded` is present with
the estimate and equals `nanoseconds > nominal_limits.time_ms * 1,000,000`;
equality is false. This field does not change the verdict.

If estimation is unavailable, both fields are absent and
`time_estimate_unavailable` contains a reason such as `execution_cancelled`,
`execution_resource_exhausted`, or `observation_not_convertible`. A complete raw
observation with signals, partial REP coverage, or overflowing estimated time
can remain complete while conversion is unavailable. An execution rejected before
initialization may omit the diagnostic execution object. Without the explicit
flag, no estimate, nominal comparison, conversion-unavailable or eligibility field
is emitted. With the flag and an execution envelope, the optional additive
`time_estimate_eligibility` object has `version: 1`, `eligible`, and an ordered
`reason_codes` array. Success uses an explicit empty array; exclusions such as
`signals_observed`, `unsupported_rep_entries`, and `rep_breakdown_missing` remain
ineligible and retain the existing unavailable string. See the
[eligibility stages and codes](durante.md#structured-conversion-eligibility).

Local execution and remote forwarding require their own matching operator
policy (legacy or shared-model registry) and downstream execution-image identity. Remote forwarding recomputes and
verifies the estimate rather than adopting returned coefficients. Present
eligibility must exactly match its recomputed reasons. Legacy omission is allowed
without weakening estimate or unavailable-string validation; explicit null and
ambiguous/malformed objects are rejected. Raw CPU/RSS
and the envelope's initialization-failure status remain unchanged, with no score
or CPU normalization. Production coefficients are not supplied by this API.
See [reference-time configuration and examples](durante.md#explicit-reference-time-calculator).

For helper-backed runs, target CPU time is finalized from process wait usage
after subtracting the CPU baseline captured before target release. This retains
fast target CPU consumed after the last watchdog sample. By default,
`cpu_time_ms` reports scheduled host CPU time without performance normalization.
The example above illustrates experimental normalization explicitly enabled
with `AONOHAKO_CPU_NORMALIZATION=true` on a Cloud Run embedded helper. In that
mode, the helper translates scheduled host time through a startup fixed-work
calibration. `cpu_time_ms` is then the normalized, verdict-authoritative value;
`raw_cpu_time_ms` preserves the scheduled host value. The same calibration is
inverted before process/cgroup watchdog and `RLIMIT_CPU` enforcement, so the
reported value and the CPU TLE boundary use the same unit.

`cpu_time_normalization` identifies the calibration method and immutable
per-instance scale. `scale_ppm` is normalized time per raw host time in parts
per million. A remote control plane passes these fields through and does not
calibrate them again. `process_cpu_time_ms` remains raw helper-plus-target
diagnostic usage and must not be used for contestant timing or verdicts.

An embedded Linux worker can set `AONOHAKO_NATIVE_CPU_PROFILE=standard-v1` to run
every submission with the same memory policy. At startup the worker disables
transparent huge pages for its process and verifies the kernel setting before
serving requests. Fork and exec propagate it to the target. The target environment
supplies `PYPY_GC_NURSERY=4M`, including when the worker's parent exports a
different value. This option applies across problem and language tuning profiles.
Leaving it unset preserves the existing environment and inherited kernel policy.
[Linux process THP controls](https://docs.kernel.org/admin-guide/mm/transhuge.html#process-thp-controls)

The worker continues to serve authenticated boot-instance discovery. On this
profile it omits the legacy Milan clock-profile header. An authenticated POST to
`/internal/clock-probes` must name `runtime_profile: "standard-v1"` to receive
the standardized pinned reference and the observed process settings. A different
profile returns HTTP 409 before using any cached calibrations. Durante time estimates require schema
2 bindings that match the standardized environment. This profile controls the
execution environment. Its accuracy against a particular physical CPU requires
a separate measurement.

On a `standard-v1` worker, a helper-backed result can include these optional
diagnostics under `cpu_accounting`:

- `sampled_anon_rss_peak_kb` is the largest observed anonymous resident set
  in KiB for the executed PID, including its threads. The existing 1 ms watchdog
  samples Linux `/proc/<pid>/statm` after exec and subtracts shared pages
  (file and shared memory) from resident pages. Accounting is approximate.
  Peaks between samples, mappings already released, and other processes can
  be missed. A run that exits before any valid sample omits the field.
- `minor_faults_baseline` adds `minflt` and `cminflt` from the helper's
  `/proc/<pid>/stat` at the pre-exec release barrier. It includes any
  descendants whose usage has already been collected by waiting.
  `wait_minor_faults` is the raw kernel `wait4` count for the same PID at
  exit, including helper startup and waited descendants.
  `wait_target_minor_faults` is their difference when both observations are
  available and the count is monotonic.
  It includes release, exec and runtime startup work. Faults can include file
  mappings and copy-on-write and can recur on the same page.
- `wait_max_rss_kb` is the kernel's raw Linux `wait4` peak resident set
  (`ru_maxrss`) in KiB. It covers the helper and target lifetime, including
  the largest qualifying waited descendant peak. It is a single-process
  high-water mark and can include pages used before exec. The worker records
  it even when a cgroup supplies the selected CPU or memory measurement.
- `rusage_baseline_user_ns` and `rusage_baseline_system_ns` describe user and
  system CPU from the helper's single pre-release `getrusage(RUSAGE_SELF)`
  observation. Their sum equals `rusage_baseline_ns`. Older helpers may supply
  only the total. The existing `wait_user_ns` and `wait_system_ns` cover the
  helper's entire lifetime through target termination and include CPU of
  waited descendants. When final wait usage and both baselines are available
  and each final component is at least its baseline, subtract the matching
  baseline from each final component. The resulting CPU includes release,
  exec and runtime startup. The baseline covers only the helper itself.
  A cgroup-selected verdict uses its own process-group accounting.

A measured zero is reported as zero. Missing measurements are omitted.
These counters do not participate in memory limits, time limits or verdicts.

On a calibrated Cloud Run helper, the wall deadline is an outer supervision
guardrail. It is never shorter than the public `limits.time_ms` and includes
enough bounded slack for a CPU-bound target to consume the host CPU budget that
corresponds to that normalized limit. `wall_time_ms` always reports actual
elapsed wall time. Sleeping or blocked programs are still terminated by this
guardrail, but its exact raw duration can be longer on a slower calibrated host.

Remote controllers allow for the maximum supported raw CPU expansion (4x) plus
the runner's wall slack for every sequential execution/SPJ stage, then add a
single 30-second operation overhead. Concurrent contestant/interactor limits
contribute their maximum, not their sum. This keeps the outer deadline from
preempting a valid calibrated execution before its per-instance scale is known;
a shorter caller deadline remains authoritative.

Fixed-work calibration attempts to compensate for host-throughput differences.
Its effect on timing stability and TLE fairness remains experimental; different
instruction mixes, managed runtimes, memory systems, or later host contention
may respond differently and can become less stable after calibration.

`capture_limits.stdout_bytes` and `capture_limits.stderr_bytes` optionally
apply a separate, per-stream cap to `log` events and the top-level and step
output fields above. An omitted object or member preserves the legacy
`min(limits.output_bytes, 64 KiB)` response cap; explicit `0` suppresses that
stream. Each explicit member must be between `0` and `8 MiB`.
These response limits do not alter output comparison, SPJ evaluation,
`limits.output_bytes` OLE detection, or step handoff data.
For legacy two-step requests, capture limits apply independently to each step.
Remote log forwarding therefore uses the sum of the two per-step capture
budgets for each stream, since legacy `log` events do not carry step IDs.
The remote receiver keeps a separate per-event and cumulative protocol safety
bound derived from the effective step output limits (including handoff space),
capped at `8 MiB` per step and stream. Display clipping within that safety
bound leaves the final verdict and score unchanged; exceeding the safety
bound is a protocol failure.
`limits.output_bytes` may be set up to `64 MiB` and remains the judging
boundary. Truncation flags cover both execution-limit and response-capture
clipping. A configured cap cannot expose bytes beyond the execution capture
boundary. Output-derived interactive and sandbox-initialization reasons obey
the stderr cap and fall back to a short structural reason when it is zero.

The `/execute` SSE writer also budgets the encoded JSON bytes, including control
character and HTML escaping. A complete final result frame fits within 64 MiB;
top-level and step stdout, stderr, and reason fields share the remaining space
after metadata and sidecars. Each clipped string retains a prefix at a UTF-8
boundary and sets its corresponding `stdout_truncated`, `stderr_truncated`, or
`reason_truncated` flag. Existing truncation flags remain set. Judging, scores,
raw handoff data, and binary sidecars are unaffected.

Non-result frames use at most 64 MiB of wire space, including at most 48 MiB
for logs. Four MiB of that allowance is reserved for heartbeats, so escaped
logs, images, or diagnostics cannot suppress liveness signals. Events beyond
the display budgets are omitted; exhausting the heartbeat allowance returns
an explicit stream error. The final result retains its own space within the
128 MiB stream limit.
This is a wire limit in addition to the per-stream capture limits; escaped logs
may therefore stop earlier. No binary sidecar is shortened to meet this limit.

Remote execution has a finite absolute deadline, independent of heartbeats.
Its default allowance is the sum of:

- request upload (30 seconds by default);
- queue waiting and result transfer (30 seconds combined);
- one cumulative streaming stdin download allowance (60 seconds), when used;
- sandbox startup `max(60 seconds, execution limit)` plus execution, for each
  sequential stage and the final SPJ;
- for interactive stages, the longer of the two role limits, with startup
  preceding their shared release barrier.

Communication sessions instead reserve 60 seconds for preparation and the
manager's wall allowance calculated for one runnable target CPU, including
Cloud Run contention slack. The control plane does not assume remote CPU or
cgroup capacity. Pipeline resource URLs are resolved before the remote call.
An earlier caller deadline still wins, and heartbeats only reset the separate
idle timer. For example, a one-second single run with streaming stdin has a
181-second default absolute allowance, including upload and transfer.

### Status Codes

| Status | Meaning |
|---|---|
| `Accepted` | Output matches expected |
| `Wrong Answer` | Output does not match |
| `Time Limit Exceeded` | Execution exceeded time limit |
| `Memory Limit Exceeded` | Peak RSS exceeded memory limit |
| `Workspace Limit Exceeded` | Workspace file growth exceeded `limits.workspace_bytes` |
| `Runtime Error` | Non-zero exit or signal |
| `Container Initialization Failed` | Workspace setup or process start failed |

`verdict_source` is optional diagnostic metadata. Local helper runners use it
to distinguish output comparison (`stdout`, `file_output`, `spj`,
`interactor`, `contestant:*`, `interactor:*`), process exit (`exit_code`,
`signal`, `signal_unattributed`, `wait_status`, `sandbox_init`), wall/CPU time (`wall_time`,
`cpu_time`, `cpu_time_final`, `cpu_time_cgroup`, `cpu_time_cgroup_final`,
`cpu_rlimit`), memory sources
(`memory_rss`, `memory_cgroup`, `memory_cgroup_final`, `memory_reported`,
`address_space`), pids limits (`pids_cgroup`, `pids_cgroup_final`), and
workspace sources (`workspace_bytes`, `workspace_entries`, `workspace_depth`,
`workspace_scan`). Remote runners may omit it.

`SIGKILL` is not itself evidence of a time limit. The local runner reports TLE
only when the parent recorded a wall/CPU kill reason or the request deadline is
confirmed. A host/container OOM kill, operator kill, or other unexplained
`SIGKILL` is reported as `Runtime Error` with
`verdict_source=signal_unattributed`.

For `communication-v1`, a successful response has
`started_participants == communication.participant_count` and
`verdict_source=manager`. Manager setup, runtime, and result-protocol failures
are `Runtime Error` with a `manager:*` source. Participant failures use a
`participant:<id>:*` source and retain ordinary RE/TLE/MLE status codes.
Cloud Run embedded helpers with `AONOHAKO_COMMUNICATION_ENABLED=true` provide
these semantics without child cgroups:
process groups and per-process limits handle normal cancellation and verdicts,
while the outer container remains the final aggregate memory, CPU, and PID
boundary. If that outer boundary kills the instance, no per-participant MLE is
available and the caller observes a transport/runtime failure.
Only Cloud Run's parent-side wall allowance is scaled for the manager and
participants according to runnable-process count and `GOMAXPROCS`; process CPU
limits remain the requested values.

---

## Queue & Rate Limiting

Both `/compile` and `/execute` share the same bounded queue:

- `/compile` rejects missing sources, more than 512 sources, source files over
  16 MiB decoded, source totals over 48 MiB decoded, and invalid or unknown
  `runtime_profile` values, invalid `problem_id` values, profile conflicts with
  problem policy, and policy-disabled direct profile requests before acquiring
  a stream or queue slot.
- `/compile` also rejects invalid or policy-disabled `go_module_mode` values,
  Go-module problem-policy conflicts, and Go module modes supplied for non-Go
  compiles before acquiring a stream or queue slot.
- `/compile` also rejects invalid or policy-disabled `rust_crate_mode` values,
  Rust-crate problem-policy conflicts, and Rust crate modes supplied for
  non-Rust compiles before acquiring a stream or queue slot.
- `/execute` rejects oversized `stdin` / `expected_stdout`, a request-wide
  decoded binary total over 48 MiB, out-of-range run limits, invalid or unknown
  `runtime_profile` values, invalid `problem_id` values, profile conflicts with
  problem policy, policy-disabled direct profile requests, invalid or
  policy-disabled `python_library_mode` values, Python-library problem-policy
  conflicts, and disallowed `enable_network=true` before acquiring a stream or
  queue slot.
- Remote `/compile` and `/execute` also check the complete JSON wire size after
  payload URL expansion and policy normalization, before stream or queue
  admission. The same `64 MiB` HTTP body limit includes base64 data, JSON field
  overhead, and text escaping. An expanded request over that limit returns HTTP
  `413` with `error=remote_request_too_large`; no SSE stream or remote operation
  starts.
  Embedded execution retains the existing per-field budgets. The size check
  counts bytes without constructing a second JSON payload, and the remote
  runner repeats it before encoding and uploading.
- **Active slots**: `AONOHAKO_MAX_ACTIVE_RUNS` (default: `1` for
  `embedded + helper`, also `1` in `AONOHAKO_DEPLOYMENT_TARGET=cloudrun`,
  otherwise `max(1, cpu−2)`). The `embedded + helper` backend rejects values
  other than `1`.
- **Pending queue**: `AONOHAKO_MAX_PENDING_QUEUE` (default: `16`; set `0`
  explicitly only for an unlimited development queue)
- **Open request streams**: `AONOHAKO_MAX_ACTIVE_STREAMS` (default: `64`; set
  `0` explicitly only for unlimited development streams). This caps
  simultaneous `/compile` and `/execute` streams before they join the run queue.
- **Request upload admission**: `AONOHAKO_MAX_ACTIVE_UPLOADS` (default: `0` in
  `dev`, `4` in `cloudrun` or `selfhosted`) and
  `AONOHAKO_MAX_PRINCIPAL_ACTIVE_UPLOADS` (default: `0` in `dev`, `2` in
  `cloudrun` or `selfhosted`). Admission happens before signed-body hashing,
  JSON decoding, Base64 validation, and payload URL fetches. It is retained
  until the request enters the bounded queue or terminates early. A platform
  request uses the claimed principal for this pre-auth cap; the global cap
  remains authoritative until its signature is verified.
- **Platform body hash concurrency**:
  `AONOHAKO_PLATFORM_BODY_HASH_CONCURRENCY` (default:
  `min(4, AONOHAKO_MAX_ACTIVE_STREAMS)` when streams are bounded, otherwise
  `min(4, AONOHAKO_MAX_ACTIVE_RUNS)`). This caps concurrent pre-auth body
  hashing for signed platform-auth requests separately from request streams.
- **Per-principal open request streams**:
  `AONOHAKO_MAX_PRINCIPAL_ACTIVE_STREAMS` (default: `0` in `dev`, `16` in
  `cloudrun` or `selfhosted`). This caps simultaneous streams for one bearer,
  platform, or anonymous remote principal.
  Authenticated platform identities use a SHA-256 digest of the complete
  principal as their bounded internal stream and request-rate key; long
  identities with the same prefix keep separate limits. This does not change
  the principal header or the value covered by the platform signature.
- **Per-principal request rate**:
  `AONOHAKO_MAX_PRINCIPAL_REQUESTS_PER_MINUTE` (default: `0` in `dev`, `60` in
  `cloudrun` or `selfhosted`). This caps `/compile` and `/execute` requests per
  fixed one-minute window for one bearer, platform, or anonymous remote
  principal. Set it to `0` on any deployment target to disable this
  process-local cap, for example on a trusted Cloud Run or self-hosted runner
  whose concurrency and fleet capacity are bounded at the deployment layer.
  Stale per-principal windows are cleaned up after they age out so
  high-cardinality principal traffic does not retain rate state indefinitely.
- **Request body read timeout**: `AONOHAKO_BODY_READ_TIMEOUT_SEC` (default:
  `30`). This bounds the HTTP request-body upload window before the response
  switches to SSE streaming.
- **SSE write timeout**: each initial flush and event write has a 10-second
  deadline. The deadline is cleared while a healthy stream is idle; a slow or
  disconnected reader cancels active work and releases its queue and stream
  capacity.
- **Remote SSE idle timeout**: `AONOHAKO_REMOTE_SSE_IDLE_TIMEOUT_SEC` (default:
  `30`). This bounds how long a remote `/compile` or `/execute` stream may stay
  silent before the control plane cancels it.
- **Remote protocol strictness**: `AONOHAKO_REMOTE_STRICT_PROTOCOL` defaults to
  `true` outside `dev` and requires remote SSE responses to include
  `X-Aonohako-Protocol-Version` with the current protocol value. Set it to
  `false` only for explicitly backward-compatible runner rollouts.

Numeric queue/timing environment variables are strict: malformed values,
negative values, or zero values where a positive integer is required fail server
startup instead of silently falling back.

When the active stream cap is reached, the server returns:

```
HTTP/1.1 429 Too Many Requests
Content-Type: application/json

{"error": "stream_limit_exceeded"}
```

When the global or claimed-principal upload cap is reached before the request
body is read, the server returns one of:

```json
{"error": "upload_limit_exceeded"}
```

```json
{"error": "principal_upload_limit_exceeded"}
```

When the per-principal stream cap is reached, the server returns:

```
HTTP/1.1 429 Too Many Requests
Content-Type: application/json

{"error": "principal_stream_limit_exceeded"}
```

When the per-principal request-rate cap is reached, the server returns:

```
HTTP/1.1 429 Too Many Requests
Content-Type: application/json

{"error": "principal_rate_limited"}
```

When the pending queue is full, the server returns:

```
HTTP/1.1 429 Too Many Requests
Content-Type: application/json

{"error": "queue_full"}
```

Before an SSE stream is admitted, every rejected `/compile` or `/execute`
request returns a JSON error envelope. The `error` field is a stable
machine-readable code; `message` is optional human-readable detail and may be
omitted for terse policy errors:

```json
{"error": "invalid_json", "message": "invalid json: ..."}
```

Both endpoints use the same request-body errors, including signed platform
body hashing and Bearer-authenticated JSON decoding:

| HTTP status | `error` | Meaning |
| --- | --- | --- |
| 413 | `request_body_too_large` | Body exceeds the 64 MiB JSON limit, including trailing whitespace. |
| 400 | `invalid_json` | Empty, incomplete, or syntactically invalid JSON. |
| 400 | `invalid_json_type` | A JSON value has the wrong type for a request field. |
| 400 | `unknown_json_field` | The request contains an unrecognized field. |
| 400 | `unexpected_trailing_json` | A second JSON value follows the request. |
| 400 | `invalid_request_body` | Reading or closing the request body failed. |

Missing or invalid Bearer credentials and invalid platform signature metadata
are rejected before reading the body. Signed platform requests apply the body
size limit while computing the digest, before verifying the complete signature.
These checks apply to both Content-Length and chunked request bodies.
An over-limit Content-Length is rejected without reading or buffering the body;
chunked bodies remain bounded while they are read.

Pre-SSE failures also include method mismatches (`method_not_allowed`), auth failures
(`unauthorized` / `server_auth_misconfigured`), request validation failures
(`invalid_request`, `invalid_runtime_profile`, `network_not_allowed`,
`invalid_go_module_mode`, `invalid_python_library_mode`,
`invalid_rust_crate_mode`), queue and stream
admission failures, and SSE initialization failure (`stream_init_failed`).
After the SSE stream is admitted, terminal failures are reported as SSE
`error` events before the final `result` event.

Request data admission also shares `AONOHAKO_MAX_RETAINED_REQUEST_BYTES` across
`/compile` and `/execute` (default 256 MiB). Its reservation persists while a
request is queued and until its handler finishes. Exhaustion returns HTTP 429
with `request_byte_budget_exceeded` before SSE initialization. URL fetches reserve
their maximum permitted field size before downloading; known-length JSON bodies
reserve their length, and unknown-length bodies reserve the 64 MiB input cap.
The budget covers retained request strings, not total process RSS.

Callers should implement exponential backoff on 429.

---

## HTTP Headers

| Header | Value |
|---|---|
| `Content-Type` | `text/event-stream` |
| `Cache-Control` | `no-cache` |
| `Connection` | `keep-alive` |
| `X-Accel-Buffering` | `no` |
| `X-Aonohako-Protocol-Version` | `2026-08-26` |

Remote control planes use the configured protocol policy. In the default
non-dev strict mode, missing or mismatched `X-Aonohako-Protocol-Version`
headers fail the remote request. In backward-compatible `dev` mode, missing
headers are accepted for older runners, but a present header value that does not
match the current protocol still fails closed.

The optional authenticated `POST /internal/clock-probes` collects a fixed reference batch on an enrolled direct worker. [Configuration, CPU affinity and wire format](../scripts/clock-probes/)
