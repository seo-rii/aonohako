"""Run the registered native /execute requests seven times on one pinned Milan CPU."""
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import subprocess
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

from native_guest import body_for, result_events

ROOT = Path("/trial")


def digest(data):
    return sha256(data).hexdigest()


def collect():
    reg = json.loads((ROOT / "registration.json").read_bytes())
    assert digest(Path(__file__).read_bytes()) == reg["guest_sha256"]
    assert digest((ROOT / "native_guest.py").read_bytes()) == reg["native_guest_sha256"]
    assert digest((ROOT / "server").read_bytes()) == reg["server_sha256"]
    panel = json.loads((ROOT / "panel.json").read_bytes())
    rows = {c["case"]: c for c in panel["cases"]}
    assert os.sched_getaffinity(0) == {1}
    assert Path("/sys/devices/system/cpu/cpu1/topology/thread_siblings_list").read_text().strip() == "1"
    model = next(x.split(":", 1)[1].strip() for x in Path("/proc/cpuinfo").read_text().splitlines() if x.startswith("model name"))
    assert model == "AMD EPYC 7B13"
    interpreters = {}
    for lang, binary in (("python3", "/usr/bin/python3"), ("pypy3", "/usr/bin/pypy3")):
        path = Path(binary).resolve()
        interpreters[lang] = dict(path=str(path), sha256=digest(path.read_bytes()),
                                  version=subprocess.check_output([binary, "--version"], stderr=subprocess.STDOUT, text=True).strip())
    archive = json.loads((ROOT / "oci-config.json").read_bytes())
    image_path, = [s[5:] for s in archive["config"]["Env"] if s.startswith("PATH=")]
    fs = os.statvfs("/var/aono-clock-work")
    assert fs.f_frsize * fs.f_blocks == 256 << 20
    identity = dict(cpu_model=model, cpu=1, cpu_affinity=sorted(os.sched_getaffinity(0)),
                    thread_siblings_list="1", interpreter=interpreters, path=image_path,
                    boot_id=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                    server_sha256=reg["server_sha256"], image=reg["image"], registration_sha256=digest((ROOT/"registration.json").read_bytes()),
                    kernel=os.uname().release, deploy_target="dev", worker_endpoint="/execute")
    token = secrets.token_hex(32)
    env=dict(PATH=image_path, PORT="18636", AONOHAKO_DEPLOYMENT_TARGET="dev",
             AONOHAKO_INBOUND_AUTH="bearer", AONOHAKO_API_BEARER_TOKEN=token,
             AONOHAKO_TRUSTED_RUNNER_INGRESS="true", AONOHAKO_EXECUTION_TRANSPORT="embedded",
             AONOHAKO_SANDBOX_BACKEND="helper", AONOHAKO_REQUIRE_WORK_ROOT_TMPFS="true",
             AONOHAKO_WORK_ROOT="/var/aono-clock-work", AONOHAKO_WORK_ROOT_MAX_BYTES=str(256 << 20),
             AONOHAKO_WORK_ROOT_MAX_FILES=str(1 << 20), AONOHAKO_MAX_ACTIVE_RUNS="1",
             AONOHAKO_CPU_NORMALIZATION="false", AONOHAKO_CPU_SHORT_CASE_SAMPLING="false",
             AONOHAKO_DURANTE_OBSERVE="off")
    worker = subprocess.Popen([ROOT / "server"], env=env, umask=0o022)
    auth = {"Authorization": "Bearer " + token}
    origin = "http://127.0.0.1:18636"
    try:
        for _ in range(80):
            if worker.poll() is not None:
                raise RuntimeError("registered helper exited at startup")
            try:
                with urlopen(Request(origin+"/healthz", headers=auth), timeout=2) as response:
                    if response.status == 200: break
            except URLError:
                pass
            time.sleep(.15)
        else:
            raise RuntimeError("worker startup timed out")
        assert os.sched_getaffinity(worker.pid) == {1}
        assert digest(Path(f"/proc/{worker.pid}/exe").read_bytes()) == reg["server_sha256"]
        (ROOT/"identity.json").write_text(json.dumps(identity, indent=2)+"\n")
        with (ROOT/"trials.jsonl").open("x") as output:
            for n,(case,rep) in enumerate(reg["schedule"]):
                row = rows[case]
                raw = (ROOT/row["artifact"]).read_bytes()
                assert digest(raw) == row["program_sha256"]
                request = body_for(row, raw)
                assert digest(request) == row["body_sha256"] == reg["cases"][case]["body_sha256"]
                headers = dict(auth, **{"Content-Type": "application/json"})
                with urlopen(Request(origin+"/execute",data=request,headers=headers), timeout=30) as response:
                    assert response.status == 200 and response.headers.get_content_type() == "text/event-stream"
                    wire = response.read((8 << 20) + 1)
                assert len(wire) <= 8 << 20
                result, logged = result_events(wire)
                stdout = result.get("stdout", logged)
                assert stdout == row["solver_stdout"] and digest(stdout.encode()) == reg["cases"][case]["solver_stdout_sha256"]
                assert result["status"] == ("Accepted" if row["correct"] else "Wrong Answer")
                assert result["exit_code"] == 0 and result["verdict_source"] == "stdout"
                audit = result["cpu_accounting"]
                assert audit["selected_source"] == "wait_rusage" and audit["wait_target_ns"] == result["cpu_time_ns"] > 0
                output.write(json.dumps(dict(case=case,rep=rep,ordinal=n+1,body_sha256=digest(request),
                          native=result), sort_keys=True)+"\n")
                output.flush()
    finally:
        worker.terminate()
        worker.wait(timeout=15)


if __name__ == "__main__":
    collect()
