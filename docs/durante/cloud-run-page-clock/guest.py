"""Measure two process page policies on the same immutable native workload panel."""
import argparse
import ctypes
from hashlib import sha256
from http.server import HTTPServer
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time

from long_guest import LongPanel
from native_guest import Handler, file_sha, timed_out

PR_SET_THP_DISABLE = 41
PR_GET_THP_DISABLE = 42
POLICIES = ("default", "off")


def prctl(option, value=0, flags=0):
    call = ctypes.CDLL(None, use_errno=True).prctl
    call.argtypes = [ctypes.c_int] + [ctypes.c_ulong] * 4
    call.restype = ctypes.c_int
    result = call(option, value, flags, 0, 0)
    if result < 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))
    return result


def set_policy(value):
    # GET returns 3 when the kernel permits huge pages only on explicit advice.
    if value not in (0, 1, 3):
        raise ValueError(f"unknown inherited THP state {value}")
    if prctl(PR_GET_THP_DISABLE) != value:
        prctl(PR_SET_THP_DISABLE, int(value != 0), value & 2)
    effective = prctl(PR_GET_THP_DISABLE)
    if effective != value:
        raise RuntimeError(f"requested THP state {value}, observed {effective}")
    return effective


def page_settings():
    result = {}
    base = Path("/sys/kernel/mm/transparent_hugepage")
    for key in ("enabled", "defrag", "hpage_pmd_size"):
        try:
            result[key] = (base / key).read_text().strip()
        except OSError as exc:
            result[key] = {"errno": exc.errno}
    try:
        result["proc_thp_enabled"] = next((line.split()[1] for line in
            Path("/proc/self/status").read_text().splitlines() if line.startswith("THP_enabled:")), None)
    except OSError as exc:
        result["proc_thp_enabled"] = {"errno": exc.errno}
    return result


class PagePanel(LongPanel):
    def __init__(self, root):
        super().__init__(root)
        self.cases = {f"{policy}/{key}": case for key, case in self.cases.items() for policy in POLICIES}
        self.trial = json.loads((root / "trial.json").read_bytes())
        inherited = None
        error = None
        settings = page_settings()
        try:
            inherited = prctl(PR_GET_THP_DISABLE)
            if inherited not in (0, 1, 3):
                raise ValueError(f"unrecognized inherited state {inherited}")
            try:
                set_policy(1)
            finally:
                set_policy(inherited)
        except (OSError, ValueError, RuntimeError) as exc:
            error = str(exc)
        self.identity.update(guest_sha256=file_sha(root / "guest.py"), long_guest_sha256=file_sha(root / "long_guest.py"),
                             trial_sha256=file_sha(root / "trial.json"), page_settings=settings,
                             inherited_thp_disable=inherited, policy_supported=error is None, policy_error=error)

    def run(self, key, rep):
        if not self.identity["policy_supported"]:
            raise RuntimeError(self.identity["policy_error"])
        policy, name = key.split("/", 1)
        argv, data, case, executable = self.cases[key]
        inherited = self.identity["inherited_thp_disable"]
        with tempfile.TemporaryFile() as inp, tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            inp.write(data)
            inp.seek(0)
            try:
                effective = set_policy(1 if policy == "off" else inherited)
                start = time.monotonic_ns()
                child = subprocess.Popen(argv, cwd=self.root, stdin=inp, stdout=out, stderr=err, start_new_session=True)
                try:
                    signal.alarm(60)
                    _, status, usage = os.wait4(child.pid, 0)
                except BaseException:
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    child.wait()
                    raise
                finally:
                    signal.alarm(0)
                elapsed = time.monotonic_ns() - start
                child.returncode = os.waitstatus_to_exitcode(status)
            finally:
                set_policy(inherited)
            out.seek(0)
            observed = sha256(out.read()).hexdigest()
            if child.returncode or err.tell() or observed != case["stdout_sha256"]:
                raise RuntimeError(f"wrong exit status, stderr or output for {key}")
        user = round(usage.ru_utime * 1_000_000) * 1000
        system = round(usage.ru_stime * 1_000_000) * 1000
        self.ordinal += 1
        return dict(**self.identity, case=name, request_key=key, rep=rep, policy=policy,
                    effective_thp_disable=effective, ordinal=self.ordinal, program_sha256=case["program_sha256"],
                    executable_sha256=executable, input_sha256=case["input_sha256"], stdout_sha256=observed,
                    returncode=child.returncode, user_ns=user, system_ns=system, cpu_ns=user + system,
                    elapsed_ns=elapsed, minor_faults=usage.ru_minflt, major_faults=usage.ru_majflt,
                    peak_rss_kib=usage.ru_maxrss)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    cli.add_argument("--batch", choices=["gce"])
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    panel = PagePanel(args.root)
    signal.signal(signal.SIGALRM, timed_out)
    if args.batch:
        if args.out is None or panel.identity["available_affinity"] != [1]:
            raise ValueError("reference process must start pinned to logical CPU 1")
        args.out.mkdir(exist_ok=True, parents=True)
        with (args.out / "identity.json").open("x") as stream:
            json.dump(panel.identity, stream, sort_keys=True)
        with (args.out / "trials.jsonl").open("x") as stream:
            if panel.identity["policy_supported"]:
                for case, rep, policy in panel.trial["orders"]["gce"]:
                    print(json.dumps(panel.run(f"{policy}/{case}", rep), sort_keys=True), file=stream, flush=True)
    else:
        with HTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), Handler) as server:
            server.panel = panel
            server.serve_forever()
