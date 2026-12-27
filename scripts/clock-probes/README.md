# Calibrating an embedded worker against the fixed Milan CPU

Mount this directory into a worker to use the 24 fixed calibration programs. The checked-in archive is the original probe panel, SHA-256 `124d0e4488b6f0757b558d661b8378b8c361b3c9bedee82eff512bb5132aacb6`. The collector runs only the rank and walk inputs used for calibration. It starts fresh OpenJDK, Erlang/OTP, PyPy and Node processes using the registered flags and collects waited-child user plus system CPU. The seven GCE times for each probe identify the common CPU reference. [Registered programs and reference](../../docs/durante/cloud-run-global-probes/) · [Five-worker validation](../../docs/durante/cloud-run-live-quorum/)

Use the frozen runtime image identified by `aonohako@sha256:4300ef9276d94a8fd549e8720c6e47f950829dd8c661bd5a6c51082de3a57f77` with an updated server binary. The name before `@` is a registry-independent label for the archived measurements. Supply the registry path when pulling the image. Archive checksums and trial registration links reflect this label. Published SDK reference identifiers, measurements and recorded HTTP responses remain unchanged. Git history retains the original records. Check the deployed revision's image digest through the runtime platform when provisioning the service. `AONOHAKO_CLOCK_PROBE_IMAGE` records the operator's verified base image. The collector checks the actual launchers, runtime versions, auxiliary runtime file contents and modes, submitted programs, inputs and answers before publishing a sample. [Runtime bundle builder](../../docs/durante/cloud-run-managed-clock/runtime_bundle.py)

Provision the registered OTP/Node archive at `/tmp/clock-runtime` **inside the worker**. Its builder requires the pinned Debian OTP package and Node executable. Extract this verified archive as the worker administrator into a fresh directory on each new container before the worker starts. Sources must be regular files and the resulting tree must be writable only by its owner. The original study's runtime bootstrap performs this provisioning automatically. [Enrolled source hashes and versions](../../docs/durante/cloud-run-managed-clock/registration.json)

```sh
python3 docs/durante/cloud-run-managed-clock/runtime_bundle.py "$ERLANG_DEB" "$NODE_BIN" runtime.tar.gz
echo '42fd43f4f2370c208ef4d664401b8ba763b1f166a091b7b38c7b0e2c2ac68873  runtime.tar.gz' | sha256sum -c -
mkdir -m 0700 /tmp/clock-runtime
tar -xzf runtime.tar.gz -C /tmp/clock-runtime --no-same-owner --no-same-permissions
```

Configure the direct embedded worker with helper sandboxing and its normal inbound authentication. Use a one-vCPU, concurrency-one instance. The worker and all of its threads must inherit one logical CPU from startup. Mount the probe panel at `/opt/aonohako/clock-probes/panel.tar.gz` and apply the settings below to that worker process.

```sh
export AONOHAKO_CLOCK_PROBE_DIR=/opt/aonohako/clock-probes
export AONOHAKO_CLOCK_PROBE_IMAGE=aonohako@sha256:4300ef9276d94a8fd549e8720c6e47f950829dd8c661bd5a6c51082de3a57f77
export AONOHAKO_MAX_ACTIVE_RUNS=1
export AONOHAKO_CPU_NORMALIZATION=false
export AONOHAKO_CPU_SHORT_CASE_SAMPLING=false
export AONOHAKO_DURANTE_OBSERVE=off
cpu=$(python3 -c 'import os; print(min(os.sched_getaffinity(0)))')
exec taskset -c "$cpu" /path/to/server
```

Discover the current worker through the authenticated `GET /internal/worker-instance`. Send `POST /internal/clock-probes` with the same credentials, `X-Aonohako-Worker-Instance` equal to the returned worker ID, and a JSON body such as `{"slot":0}`. The five enrollment slots 0–4 reproduce their registered probe ordering. The response carries the serving worker ID and a JSON object with `reference_sha256` and `probes`. Each probe maps to three positive integer CPU measurements in nanoseconds, in repetition order. Verify the response ID and reference digest before using the results.

On its first successful request for a slot, the worker runs the entire batch under its ordinary single execution permit. Concurrent enrollment requests coalesce and repeated requests reuse that slot's successful measurements for the lifetime of the server. A replaced server returns HTTP 412 to a stale request before running probes. Missing runtime files, incorrect affinity, mismatched versions and failed controls return HTTP 503. The route is enabled only when the probe directory is configured.

### Standardized native runtime

An authenticated client can request `{"slot":0,"runtime_profile":"standard-v1"}` from a worker configured with `AONOHAKO_NATIVE_CPU_PROFILE=standard-v1`. The worker checks the requested profile before consulting its instance-local cache. The trusted PyPy calibration process reads both its effective transparent huge page flag and its actual nursery size before any of the 24 boot probes. A successful batch returns `runtime_profile: "standard-v1"`, `thp_disabled: 1`, `pypy_nursery_bytes: 4194304` and the standardized GCE audit SHA-256 `59509e48287d0eefed16f42d13f1fd24bac33166625876ae6d19d60cb369071b`. Clients bind the response to the requested worker instance and those exact fields. A different runtime profile returns HTTP 409 and an unavailable measurement returns HTTP 503.

The ordinary request body remains `{"slot":0}` on an ordinary worker. Its pinned reference was measured under ordinary settings. The standardized reference was measured on one real SMT-disabled Milan core under the same settings as the standardized worker. [Paired native comparison](https://github.com/seo-rii/aonohako/pull/280)

Set `include_component_probes` to `true` in the standardized request to receive `component_probes` alongside `probes`. For every registered control and repetition, the same waited child supplies the user CPU and system CPU times in nanoseconds. For example, `component_probes["jvm-rank-short"][0]` contains integer fields `user_ns` and `system_ns` whose sum equals `probes["jvm-rank-short"][0]`. Either component can be zero. The native collector inherits the worker's single-CPU affinity and verifies the control, repetition, ordering and CPU mask for each sample. The two response forms reuse the same 72 runs per slot. Omitting the flag or setting it to `false` returns the existing totals-only response. Requesting the components on an ordinary worker returns HTTP 409.
