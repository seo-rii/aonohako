"""Run the registered Milan reference probes from an authenticated worker's local bundle."""
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tarfile
import tempfile

PANEL_SHA = "124d0e4488b6f0757b558d661b8378b8c361b3c9bedee82eff512bb5132aacb6"
RUNTIME_TREE_SHA = "54cd299ee625511db9b56047614b0087b6bf2a662cdd21a7e3b50ff6f778d755"
REFERENCE = "bb1f1c74595e6b6509e12a0cc60043090740112d6b5b070a22a619dd013fe038"
STANDARD_REFERENCE = "59509e48287d0eefed16f42d13f1fd24bac33166625876ae6d19d60cb369071b"
RUNTIMES = {
    "beam": "c00ced9c7eb5318e69a80fa9017bf2cc3cb949852888b86fad98b2d453eb910d",
    "js": "8142d37c6f2f372ef040419e7a111a6baf17df89f8078d02447d6c639ae20c1d",
    "jvm": "1a7e0b17c39003c75b457d686775ccb032e56fa9c8afe3c492d8eb3715e8951a",
    "pypy": "755160a356d823c0a133b54742890ddc0315ffffd4615166ccfaf4e70f7259d9",
}
VERSIONS = {
    "beam": "Erlang/OTP 25 [erts-13.1.5] [source] [64-bit] [smp:1:1] [ds:1:1:1] [async-threads:1] [jit:ns]",
    "js": "v22.16.0",
    "jvm": 'openjdk version "21.0.13" 2026-10-20\nOpenJDK Runtime Environment (build 21.0.13+9-1-deb13u2-Debian)\nOpenJDK 64-Bit Server VM (build 21.0.13+9-1-deb13u2-Debian, mixed mode, sharing)',
    "pypy": "Python 3.11.11 (7.3.19+dfsg-2, Apr 11 2025, 02:57:20)\n[PyPy 7.3.19 with GCC 14.2.0]",
}


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def verify_worker_affinity():
    mask = os.sched_getaffinity(0)
    require(len(mask) == 1, "the worker was not started on one logical CPU")
    # Go starts several OS threads. A probe pinned after the worker booted
    # cannot attest the affinity inherited by other threads' submissions.
    for thread in Path(f"/proc/{os.getppid()}/task").iterdir():
        try:
            require(os.sched_getaffinity(int(thread.name)) == mask, "worker thread CPU affinity differs")
        except ProcessLookupError:
            continue
    return mask


def protected(path):
    info = path.lstat()
    require(not path.is_symlink() and info.st_uid in (0, os.geteuid()) and not info.st_mode & 0o022,
            "probe runtime must be owned and writable only by the worker administrator")


def verify_runtime(root):
    protected(root)
    signed = hashlib.sha256()
    for path in sorted(root.rglob("*"), key=lambda p: p.relative_to(root).as_posix()):
        protected(path)
        if path.is_dir():
            continue
        require(path.is_file(), "invalid runtime entry")
        with path.open("rb") as stream:
            sha = hashlib.file_digest(stream, "sha256").hexdigest()
        executable = int(bool(path.stat().st_mode & 0o111))
        signed.update(f"{executable} {sha} {path.relative_to(root).as_posix()}\n".encode())
    require(signed.hexdigest() == RUNTIME_TREE_SHA, "auxiliary runtime tree differs")


def install_panel(archive, destination):
    # The same open file is hashed and unpacked. Only this registered archive
    # supplies code, runtime options, programs, answers or input bytes.
    with archive.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == PANEL_SHA, "probe archive differs")
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r:gz") as members:
            for item in members:
                name = Path(item.name)
                require(item.isfile() and not name.is_absolute() and ".." not in name.parts, "invalid probe path")
                target = destination / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as out:
                    out.write(members.extractfile(item).read())


def observed_profile(profile):
    if not profile:
        return {"reference_sha256": REFERENCE}
    require(profile == "standard-v1" and os.environ.get("PYPY_GC_NURSERY") == "4M", "unexpected runtime profile")
    # The trusted executable is the same binary whose SHA and version are checked by run().
    probe = ("import ctypes,gc,json; f=ctypes.CDLL(None).prctl; "
             "f.argtypes=[ctypes.c_int]+[ctypes.c_ulong]*4; "
             "print(json.dumps([f(42,0,0,0,0),gc.get_stats()._s.nursery_size]))")
    thp, nursery = json.loads(subprocess.check_output(["/usr/bin/pypy3", "-c", probe], text=True, timeout=10))
    require(type(thp) is int and thp == 1 and type(nursery) is int and nursery == 4194304,
            "PyPy did not inherit the standardized process settings")
    return dict(reference_sha256=STANDARD_REFERENCE, runtime_profile=profile, thp_disabled=thp, pypy_nursery_bytes=nursery)


def run(directory, slot, profile=""):
    require(0 <= slot < 5, "invalid enrollment slot")
    mask = verify_worker_affinity()
    verify_runtime(Path("/tmp/clock-runtime"))
    with tempfile.TemporaryDirectory(prefix="clock-calibration-") as scratch:
        root = Path(scratch)
        install_panel(directory / "panel.tar.gz", root)
        sys.path.insert(0, str(root))
        from guest import CalibratedPanel
        from native_guest import timed_out
        signal.signal(signal.SIGALRM, timed_out)
        panel = CalibratedPanel(root)
        require(set(panel.identity["affinity"]) == mask and panel.identity["runtime_sha256"] == RUNTIMES
                and panel.identity["runtime_versions"] == VERSIONS, "probe runtime or CPU differs")
        receipt = observed_profile(profile)
        cases = json.loads((root / "controls/panel.json").read_bytes())["cases"]
        groups = {c["case"]: [] for c in cases}
        require(len(groups) == 24, "expected 24 calibration probes")
        components = {name: [] for name in groups} if profile else None
        ordinal = 0
        for rep in range(3):
            def order(name):
                prefix = "standard" if profile else "common-cpu-v1/live-quorum-v1/probes"
                return hashlib.sha256(f"{prefix}/h{slot}/{rep}/{name}".encode()).digest()
            for name in sorted(groups, key=order):
                require(os.sched_getaffinity(0) == mask, "probe CPU affinity changed")
                row = panel.run(name, rep)
                ordinal += 1
                require(row["case"] == name and row["rep"] == rep and row["ordinal"] == ordinal
                        and row["affinity"] == sorted(mask), "unexpected probe identity or repetition")
                ns, user, system = row["cpu_ns"], row["user_ns"], row["system_ns"]
                require(type(user) is int and user >= 0 and type(system) is int and system >= 0
                        and type(ns) is int and ns == user + system > 0, "invalid CPU timing")
                if components is not None:
                    components[name].append(dict(user_ns=user, system_ns=system))
                groups[name].append(ns)
        require(verify_worker_affinity() == mask, "worker CPU affinity changed")
        if components is not None:
            receipt["component_probes"] = components
        return dict(receipt, probes=groups)


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1]), int(sys.argv[2]), *sys.argv[3:])))
