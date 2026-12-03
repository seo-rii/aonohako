"""Run the enrolled Cloud artifacts through an ordinary Aonohako worker on CPU 1."""
from contextlib import ExitStack
import ctypes
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import secrets
import shutil
import stat
import tarfile
import subprocess
import time

import contract
import gzip


ROOT = Path("/trial")
OUT = ROOT / "out"
PORT = 18197
INSTANCE = "X-Aonohako-Worker-Instance"


def kernel():
    libc = ctypes.CDLL(None, use_errno=True)
    libc.prctl.argtypes = [ctypes.c_int] + [ctypes.c_ulong] * 4
    inherited = libc.prctl(42, 0, 0, 0, 0)
    contract.need(inherited >= 0, f"inspect inherited THP policy: errno {ctypes.get_errno()}")
    models = {line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
              if line.startswith("model name")}
    return dict(boot_id=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                kernel=os.uname().release, affinity=sorted(os.sched_getaffinity(0)), models=sorted(models),
                cpu1_thread_siblings=Path("/sys/devices/system/cpu/cpu1/topology/thread_siblings_list").read_text().strip(),
                page_size_bytes=os.sysconf("SC_PAGESIZE"), inherited_thp_disable=inherited)


def install_registered_runtime(binding):
    bundle = ROOT / "runtime.tar.gz"
    contract.need(contract.file_sha(bundle) == binding["runtime_bundle_sha256"], "different sealed reference runtime")
    runtime = Path("/tmp/clock-runtime")
    runtime.mkdir(mode=0o755)
    runtime.chmod(0o755)
    with tarfile.open(bundle, "r:gz") as archive:
        for member in archive:
            name = Path(member.name)
            contract.need(not name.is_absolute() and ".." not in name.parts and member.isfile(),
                          "unexpected member in the registered runtime bundle")
            dest = runtime / name
            dest.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
            with archive.extractfile(member) as source, dest.open("xb") as copied:
                shutil.copyfileobj(source, copied)
            dest.chmod(0o755 if member.mode & stat.S_IXUSR else 0o644)
    erlang = Path("/usr/lib/erlang")
    if not erlang.exists():
        shutil.copytree(runtime / "erlang", erlang)
    # The compiler resolves tools with Aonohako's fixed sandbox PATH.
    for name in ("erl", "erlc"):
        if shutil.which(name, path="/usr/local/bin:/usr/bin:/bin") is None:
            (Path("/usr/local/bin") / name).symlink_to(erlang / "bin" / name)
    if shutil.which("node", path="/usr/local/bin:/usr/bin:/bin") is None:
        node = Path("/usr/local/bin/node")
        shutil.copy2(runtime / "node/bin/node", node)
        node.chmod(0o755)


def executable_identity():
    # These installed executables identify the base image. Cloud and GCE also bind
    # the exact OCI image manifest and product server; this is outside timed work.
    variants = {"java": "java", "erlang_launcher": "erl", "node": "node", "pypy": "pypy3"}
    result = {}
    for name, command in variants.items():
        resolved = shutil.which(command)
        contract.need(resolved is not None, f"required product runtime is absent: {command}")
        executable = Path(resolved).resolve(strict=True)
        result[name] = dict(path=str(executable), sha256=contract.file_sha(executable))
    compiler = Path(shutil.which("erlc")).resolve(strict=True)
    result["erlang_compiler"] = dict(path=str(compiler), sha256=contract.file_sha(compiler))
    erlang = sorted(Path("/usr/lib/erlang").glob("erts-*/bin/erlexec"))
    if erlang:
        executable = erlang[-1].resolve(strict=True)
        result["erlang_native_launcher"] = dict(path=str(executable), sha256=contract.file_sha(executable))
    return result


class Worker:
    def __init__(self):
        self.bearer = secrets.token_hex(32)
        self.proc = None
        self.nonce = None

    def request(self, method, path, raw=None, expected=None):
        headers = {"Authorization": "Bearer " + self.bearer}
        if expected is not None:
            headers[INSTANCE] = expected
        if raw is not None:
            headers["Content-Type"] = "application/json"
        conn = HTTPConnection("127.0.0.1", PORT, timeout=contract.WALL_LIMIT_MS / 1000 + 30)
        try:
            conn.request(method, path, body=raw, headers=headers)
            response = conn.getresponse()
            raw_response = response.read(contract.MAX_WIRE_BYTES + 1)
            contract.need(len(raw_response) <= contract.MAX_WIRE_BYTES, "oversized product SSE")
            identities = [value for key, value in response.getheaders() if key.lower() == INSTANCE.lower()]
            contract.need(len(identities) == 1 and contract.NONCE.fullmatch(identities[0]), "ambiguous worker identity")
            return response.status, identities[0], response.getheader("Content-Type", ""), raw_response
        finally:
            conn.close()

    def discover(self):
        status, nonce, _, raw = self.request("GET", "/internal/worker-instance")
        contract.need(status == 204 and raw == b"" and (self.nonce is None or self.nonce == nonce),
                      "ordinary reference worker changed")
        self.nonce = nonce

    def start(self, log, *, controls=False):
        env = dict(PATH=os.environ["PATH"], PORT=str(PORT), AONOHAKO_DEPLOYMENT_TARGET="dev",
                   AONOHAKO_EXECUTION_TRANSPORT="embedded", AONOHAKO_SANDBOX_BACKEND="helper",
                   AONOHAKO_INBOUND_AUTH="bearer", AONOHAKO_API_BEARER_TOKEN=self.bearer,
                   AONOHAKO_MAX_ACTIVE_RUNS="1", AONOHAKO_WORK_ROOT="/var/aono-clock-work",
                   AONOHAKO_REQUIRE_WORK_ROOT_TMPFS="true", AONOHAKO_WORK_ROOT_MAX_FILES=str(1 << 20),
                   AONOHAKO_WORK_ROOT_MAX_BYTES=str(256 << 20), AONOHAKO_CPU_NORMALIZATION="false",
                   AONOHAKO_CPU_SHORT_CASE_SAMPLING="false", AONOHAKO_DURANTE_OBSERVE="off")
        if controls:
            env.update(AONOHAKO_NATIVE_CPU_PROFILE="standard-v1",
                       AONOHAKO_CLOCK_PROBE_DIR="/trial/probes", AONOHAKO_CLOCK_PROBE_IMAGE=contract.IMAGE)
        self.proc = subprocess.Popen([str(ROOT / "aonohako")], env=env, stdout=log, stderr=log, umask=0o022)
        for _ in range(100):
            contract.need(self.proc.poll() is None, "ordinary worker failed to boot")
            try:
                self.discover()
                break
            except ConnectionRefusedError:
                time.sleep(0.1)
        else:
            raise TimeoutError("ordinary worker did not open the reference listener")
        wrong = ("0" if self.nonce[0] != "0" else "1") + self.nonce[1:]
        status, nonce, _, raw = self.request("POST", "/execute", b"{}", expected=wrong)
        contract.need(status == 412 and nonce == self.nonce and
                      json.loads(raw)["error"] == "worker_instance_changed", "lost sandbox worker binding")

    def stop(self):
        if self.proc is None or self.proc.poll() is not None:
            return
        self.proc.terminate()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=10)

    def thread_affinity(self):
        tids = [int(p.name) for p in Path(f"/proc/{self.proc.pid}/task").iterdir()]
        masks = {tuple(sorted(os.sched_getaffinity(tid))) for tid in tids}
        contract.need(masks == {(1,)}, f"reference worker is not pinned to CPU 1: {masks}")
        return dict(affinity=[1], thread_count=len(tids), worker_nonce=self.nonce)

    def execute(self, request):
        status, nonce, kind, raw = self.request("POST", "/execute", request, expected=self.nonce)
        contract.need(nonce == self.nonce, "reference process changed while collecting")
        contract.need(status == 200 and kind.split(";", 1)[0] == "text/event-stream",
                      f"ordinary sandbox response is not a terminal SSE (HTTP {status})")
        return raw


def run():
    os.umask(0o077)
    contract.need(os.geteuid() == 0 and os.environ.get("PYPY_GC_NURSERY") is None
                  and os.environ.get("AONOHAKO_NATIVE_CPU_PROFILE") is None, "unexpected reference policy")
    host = kernel()
    contract.need(host["affinity"] == [1] and host["cpu1_thread_siblings"] == "1"
                  and len(host["models"]) == 1 and contract.CPU_MODEL.fullmatch(host["models"][0]) and host["page_size_bytes"] == 4096
                  and host["inherited_thp_disable"] == 0, "unexpected reference hardware or inherited THP")
    binding, order, cases, wires, repeats = contract.input_files(ROOT)
    prior_umask = os.umask(0o022)
    try:
        install_registered_runtime(binding)
    finally:
        os.umask(prior_umask)
    common = dict(freeze=binding["freeze"], registration_sha256=binding["registration_sha256"],
                  server_sha256=binding["server_sha256"], request_manifest_sha256=binding["request_manifest_sha256"],
                  boot_id=host["boot_id"],
                  runtime_bundle_sha256=binding["runtime_bundle_sha256"])
    control=Worker()
    with (OUT / "control-worker.log").open("xb") as control_log:
        try:
            control.start(control_log, controls=True)
            control_affinity=control.thread_affinity()
            request=b'{"slot":0,"runtime_profile":"standard-v1","include_component_probes":true}'
            code,nonce,kind,body=control.request("POST","/internal/clock-probes",request,expected=control.nonce)
            report=dict(**common, slot=0, worker_nonce=nonce, http_status=code, content_type=kind,
                        request_sha256=contract.digest(request), panel_sha256=contract.PROBE_PANEL,
                        response_sha256=contract.digest(body), response_body=body.decode("utf-8"))
            contract.write_json(OUT/"controls-http.json", report)
            contract.need(code==200 and kind.split(";")[0]=="application/json" and nonce==control.nonce,"fixed control endpoint failure")
            contract.confirm_probes(json.loads(body))
            control.discover()
            contract.need(control.thread_affinity()["affinity"]==[1],"control worker lost CPU1 affinity")
        finally:
            control.stop()
    contract.need(control.proc.poll() is not None, "control worker did not terminate")
    report.update(control_pid=control.proc.pid, worker=control_affinity, confirmed_exit=control.proc.returncode)
    contract.write_json(OUT/"controls.json",report)
    worker = Worker()
    with ExitStack() as resources:
        log = resources.enter_context((OUT / "worker.log").open("xb"))
        resources.callback(worker.stop)
        worker.start(log)
        contract.need(worker.nonce != control.nonce and worker.proc.pid != control.proc.pid,
                      "target and control processes are not distinct")
        identity = dict(**common, runtime="ordinary", control_nonce=control.nonce, target_pid=worker.proc.pid, kernel=host, executables=executable_identity(),
                        guest_sha256=contract.file_sha(Path(__file__)), worker=worker.thread_affinity(),
                        raw_watchdog_ms=contract.NATIVE_LIMIT_MS, rejected_nonce_http=412)
        contract.write_json(OUT / "identity.json", identity)
        journal = resources.enter_context((OUT / "trials.jsonl").open("x"))
        raw_journal = resources.enter_context(gzip.open(OUT / "raw-sse.jsonl.gz", "wt", compresslevel=1))
        failures = 0
        for ordinal, (rep, name) in enumerate(contract.schedule(order, repeats), 1):
            case = cases[name]
            request = wires[name]
            raw = worker.execute(request)
            row = dict(**common, ordinal=ordinal, rep=rep, case=name, mode="ordinary",
                       worker_nonce=worker.nonce, request_sha256=contract.digest(request),
                       input_sha256=case["input_sha256"], expected_sha256=case["expected_sha256"],
                       language=case["language"], artifacts=case["artifact_digests"], sse_sha256=contract.digest(raw),
                       sse_bytes=len(raw))
            print(json.dumps({"ordinal": ordinal, "response_body": raw.decode()}), file=raw_journal)
            try:
                result = contract.decode_terminal(raw)
                stdout = result.pop("stdout")
                stderr = result.pop("stderr")
                row.update(stdout_sha256=contract.digest(stdout.encode()), stderr_sha256=contract.digest(stderr.encode()),
                           stdout_bytes=len(stdout.encode()), stderr_bytes=len(stderr.encode()),
                           status=result.get("status"), verdict_source=result.get("verdict_source"),
                           exit_code=result.get("exit_code"), stdout_truncated=result.get("stdout_truncated"),
                           stderr_truncated=result.get("stderr_truncated"), wall_time_ms=result.get("wall_time_ms"))
                # Only the manifest's exact stdout is needed to replay validation.
                # Remove the potentially large stdout and stderr bytes before logging.
                row["accounting"] = result.get("cpu_accounting")
                timing = contract.validate_completed(dict(result, stdout=stdout), json.loads(request)["expected_stdout"].encode())
                row.update(valid=True, **timing)
            except (ValueError, KeyError, TypeError) as error:
                row.update(valid=False, validation_error=str(error)[:240])
                failures += 1
            print(json.dumps(row, sort_keys=True, allow_nan=False), file=journal, flush=True)
        worker.discover()
        worker.thread_affinity()
        contract.write_json(OUT / "summary.json", dict(**common, completed=len(order) * repeats,
                                                       failed=failures, worker_nonce=worker.nonce))
        contract.need(failures == 0, f"{failures} ordinary reference samples were ineligible")


if __name__ == "__main__":
    run()
