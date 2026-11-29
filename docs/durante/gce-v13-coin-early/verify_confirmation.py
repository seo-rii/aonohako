"""Exercise one-call automatic timeout confirmation with the registered coin overlay."""
import argparse
import base64
from contextlib import ExitStack
import json
import os
from pathlib import Path
import re
import sys
import tarfile


ROOT = Path(__file__).resolve().parent
# Expected attempt sequences are independent of the status of a near-limit native run.
CASES = (
    ("direct", "1730039", "accumulator", 46, "measured", "Accepted"),
    ("direct-wa", "1730039", "accumulator", 46, "measured", "Wrong Answer"),
    ("rescue", "1730039", "accumulator", 23, "confirmed", "Accepted"),
    ("rescue-wa", "1730039", "accumulator", 23, "confirmed", "Wrong Answer"),
    ("nominal-tle", "1730039", "amount-first", 6, "confirmed", "Time Limit Exceeded"),
    ("quiet", "1730039", "accumulator", 23, "confirmed", "Accepted"),
    ("explicit", "1730039", "accumulator", 23, "measured", "Time Limit Exceeded"),
    ("unregistered", "1730039", "accumulator", 3000, "native", "Accepted"),
    ("boundary", "2750059", "accumulator", 17, "confirmed", None),
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_result(transport, name, route, verdict, expected_stdout, result, stdout, events):
    targets = re.findall(r"\[001\].*?filename=(\S+)/(drrun|Main) pid=(\d+)", "\n".join(events))
    expected = {"native": ["Main"], "measured": ["drrun"], "confirmed": ["drrun", "Main"]}[route]
    if transport.endswith("-observe"):
        expected = [*expected, "drrun"]
        observation = result.get("work_measurement_observation", {})
        require(observation.get("state") == "complete", f"{transport}/{name}: missing native observation")
    require([t[1] for t in targets] == expected and len({t[2] for t in targets}) == len(expected),
                f"{transport}/{name}: wrong attempt sequence {targets}")
    status = result["status"]
    require(status == verdict if verdict else status in ("Accepted", "Time Limit Exceeded"),
                f"{transport}/{name}: {status}, {result.get('reason')}")
    require((result.get("verdict_source") == "durante_judge") == (route == "measured") and
                ("work_measurement_judgment" in result) == (route == "measured"),
                f"{transport}/{name}: wrong verdict authority")
    if route != "measured":
        allowed_sources = ("cpu_time", "cpu_time_final", "cpu_time_cgroup", "cpu_time_cgroup_final") if status == "Time Limit Exceeded" else ("stdout",)
        require(result.get("verdict_source") in allowed_sources and result.get("cpu_time_ns", 0) > 0,
                f"{transport}/{name}: missing ordinary CPU or stdout verdict")
    require(stdout in ("", expected_stdout) if status == "Time Limit Exceeded" else
                stdout == ("" if name == "quiet" else expected_stdout), f"{transport}/{name}: output stream")
    expected_score = 1 if route == "measured" and status == "Accepted" else None
    require(result.get("score") == expected_score, f"{transport}/{name}: score")


def replay():
    plan = json.loads((ROOT / "plan.json").read_bytes())
    evidence = ROOT / "evidence" / "confirmation.tar.gz"
    with tarfile.open(evidence) as archive:
        host = json.load(archive.extractfile("output/platform.json"))
        rows = list(map(json.loads, archive.extractfile("output/trials.jsonl")))
        traces = list(map(json.loads, archive.extractfile("output/exec-trace.txt")))
    require(host["affinity"] == [1] and host["siblings"] == "1", "unexpected CPU placement")
    cells = [(transport, case) for transport in ("remote", "embedded", "remote-observe", "embedded-observe")
             for case in CASES if not transport.endswith("-observe") or case[0] == "rescue"]
    for (transport, case), row, trace in zip(cells, rows, traces, strict=True):
        name, size, _, _, route, verdict = case
        require((transport, name) == (row["transport"], row["name"]) == tuple(trace[:2]), "different test order")
        check_result(transport, name, route, verdict, plan["inputs"][size]["expected_stdout"],
                     row["result"], row["stdout"], trace[2])
    print(f"Verified {len(cells)} public confirmation requests and their CPU 1 process traces.")


def main(args):
    from coin_panel import environment, request, sha
    import verify_durante_observation as api

    plan = json.loads(args.frozen.read_bytes())
    rt = plan["runtime"]
    operator = json.loads((ROOT / "operator.json").read_bytes())
    config = dict(plan, policy=plan["upper_policy"], binding=plan["upper_binding"])
    host = dict(boot_sha256=sha(Path("/proc/sys/kernel/random/boot_id").read_text().strip().encode()),
                affinity=sorted(os.sched_getaffinity(0)),
                siblings=Path("/sys/devices/system/cpu/cpu1/topology/thread_siblings_list").read_text().strip(),
                controller=sha((ROOT / "controller").read_bytes()), phase=args.phase)
    api.require(host["affinity"] == [1] and host["siblings"] == "1", "expected an isolated CPU 1")
    for name, digest in rt["files"].items():
        api.require(sha((Path("/opt/durante") / name).read_bytes()) == digest, "different sealed runtime")
    api.require(sha((ROOT / "runtime.squashfs").read_bytes()) == rt["image"].split(":")[1], "different image")
    out = ROOT / "output"
    out.mkdir()
    (out / "platform.json").write_text(json.dumps(host) + "\n")
    settings = dict(runtime_image=rt["image"], latency_bound=False)
    current = argparse.Namespace(server=str(ROOT / "controller"), **settings)
    sealed = argparse.Namespace(server="/opt/durante/server", **settings)

    def env(role):
        work = args.work_root / role
        work.mkdir(mode=0o755)
        values = environment(operator, config, not role.startswith("worker"))
        if not role.startswith("worker"):
            values.update(AONOHAKO_DURANTE_JUDGE_AUTO="on", AONOHAKO_DURANTE_JUDGE_AUTO_CONFIRM_TIMEOUT="on")
        if role.endswith("-observe"):
            values["AONOHAKO_DURANTE_OBSERVE"] = "on"
        return dict(values, AONOHAKO_WORK_ROOT=str(work))

    with ExitStack() as stack:
        worker = stack.enter_context(api.server(sealed, 18511, False, operator_env=env("worker"), umask=0o022))
        observed_worker = stack.enter_context(api.server(sealed, 18514, False, operator_env=env("worker-observe"), umask=0o022))
        endpoints = {
            "remote": stack.enter_context(api.server(current, 18512, False, remote=worker, operator_env=env("remote"), umask=0o022)),
            "embedded": stack.enter_context(api.server(current, 18513, False, operator_env=env("embedded"), umask=0o022)),
            "remote-observe": stack.enter_context(api.server(current, 18515, False, remote=observed_worker, operator_env=env("remote-observe"), umask=0o022)),
            "embedded-observe": stack.enter_context(api.server(current, 18516, False, operator_env=env("embedded-observe"), umask=0o022)),
        }
        traces = stack.enter_context((out / "exec-trace.txt").open("x"))
        rows = stack.enter_context((out / "trials.jsonl").open("x"))
        for transport, endpoint in endpoints.items():
            for name, size, solver, ms, route, verdict in CASES:
                if transport.endswith("-observe") and name != "rescue":
                    continue
                blob = (ROOT / "bin" / solver).read_bytes()
                api.require(sha(blob) == plan["binaries"][solver], "different contestant")
                binary = dict(name="Main", mode="exec", data_b64=base64.b64encode(blob).decode())
                body = request(plan, [0, size, solver, ms], binary, "clock" if name == "explicit" else "native")
                if name.endswith("-wa"):
                    body["expected_stdout"] = "wrong\n"
                body["emit_logs"] = name != "quiet"
                trace = args.trace_dir / "trace"
                trace.write_text("\n")
                result, stdout = api.post(endpoint, "/execute", body, timeout=205)
                events = [s for s in trace.read_text().splitlines() if "sched_process_exec:" in s]
                traces.write(json.dumps([transport, name, events]) + "\n")
                rows.write(json.dumps(dict(transport=transport, name=name, result=result, stdout=stdout)) + "\n")
                rows.flush()
                check_result(transport, name, route, verdict, plan["inputs"][size]["expected_stdout"],
                             result, stdout, events)


if __name__ == "__main__":
    if sys.argv[1:] == ["--verify"]:
        replay()
        sys.exit(0)
    parser = argparse.ArgumentParser()
    parser.add_argument("phase")
    for key in ("work-root", "trace-dir", "frozen"):
        parser.add_argument("--" + key, type=Path, required=True)
    main(parser.parse_args())
