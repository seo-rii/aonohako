"""Shared validation of the sealed product-reference input and its receipts."""
import gzip
import tarfile
import base64
import hashlib
import json
from pathlib import Path
import re


CPU_MODEL = re.compile(r"Intel\(R\) Xeon\(R\) Platinum 8481C(?: CPU)?(?: @ [0-9.]+GHz)?")
PROBE_PANEL = "124d0e4488b6f0757b558d661b8378b8c361b3c9bedee82eff512bb5132aacb6"

def confirm_probes(receipt):
    need(receipt.get("runtime_profile") == "standard-v1" and receipt.get("thp_disabled") == 1
         and receipt.get("pypy_nursery_bytes") == 4 << 20
         and receipt.get("reference_sha256") == "59509e48287d0eefed16f42d13f1fd24bac33166625876ae6d19d60cb369071b",
         "unexpected registered fixed-control profile")
    names={f"{lang}-{kind}-{size}" for lang in ("jvm","beam","pypy","js")
           for kind in ("rank","walk") for size in ("short","medium","long")}
    totals,parts=receipt["probes"],receipt["component_probes"]
    need(set(totals)==set(parts)==names,"missing fixed controls")
    for n in names:
        need(len(totals[n])==len(parts[n])==3, "wrong fixed control repetitions")
        for t,q in zip(totals[n],parts[n]):
            need(type(t) is int and t>0 and set(q)=={"user_ns","system_ns"}
                 and all(type(v) is int and v>=0 for v in q.values())
                 and q["user_ns"]+q["system_ns"]==t, "inconsistent fixed control components")

GCE_ORDER = "intel-sapphire-ordinary-cpu1-v1"


NATIVE_LIMIT_MS = 20_000
WALL_LIMIT_MS = 60_000
MAX_WIRE_BYTES = 64 << 20
NONCE = re.compile(r"[a-f0-9]{32}")
COMMIT = re.compile(r"[a-f0-9]{40}")
SHA256 = re.compile(r"[a-f0-9]{64}")
IMAGE = "asia.gcr.io/hancomac/aonohako-jungol@sha256:4300ef9276d94a8fd549e8720c6e47f950829dd8c661bd5a6c51082de3a57f77"


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def file_sha(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def read_json(path):
    return json.loads(path.read_bytes())


def write_json(path, value):
    with path.open("x") as stream:
        print(json.dumps(value, sort_keys=True, allow_nan=False), file=stream, flush=True)


def repeats(registration):
    count = registration["gce_repeats"]
    need(count == 7 and type(count) is int and registration["gce_order"] == GCE_ORDER,
         "expected the confirmed 7-round ordinary CPU1 ordering contract")
    return count


def schedule(case_order, count):
    need(count == 7 and len(set(case_order)) == len(case_order) == 100, "expected 100 independent cases")
    for rep in range(1, count + 1):
        order = sorted(case_order, key=lambda name: hashlib.sha256(
            f"{GCE_ORDER}/{rep}/{name}".encode("utf-8")).digest())
        yield from ((rep, name) for name in order)



def rows_by_id(manifest):
    rows = manifest["cases"] if isinstance(manifest, dict) else manifest
    if isinstance(rows, dict):
        rows = [dict(row, case_id=name) for name, row in rows.items()]
    cases = {row["case_id"]: row for row in rows}
    need(0 < len(rows) == len(cases), "expected distinct registered case IDs")
    need(len({r["input_sha256"] for r in rows}) == len(rows),
         "repeated reference input bytes in the mixed suite")
    return cases


def input_files(study):
    binding = read_json(study / "artifact-binding.json")
    reg = read_json(study / "registration.json")
    need(COMMIT.fullmatch(binding["freeze"]), "invalid public commit")
    need(file_sha(study / "registration.json") == binding["registration_sha256"] and
         file_sha(study / "aonohako") == binding["server_sha256"] and
         file_sha(study / "requests.tar") == binding["artifact_bundle_sha256"] and
         file_sha(study / "manifest.json") == binding["request_manifest_sha256"] == reg["request_manifest_sha256"] and
         file_sha(study / "runtime.tar.gz") == binding["runtime_bundle_sha256"], "reference input binding differs")
    need(reg["image"] == IMAGE, "different OCI image")
    for key in ("server_sha256", "runtime_bundle_sha256"):
        need(reg[key] == binding[key], f"different {key}")
    need(file_sha(study/"probes"/"panel.tar.gz")==reg["calibration_panel_sha256"]==PROBE_PANEL, "unexpected control panel")
    order = reg["case_order"]
    rows = rows_by_id(read_json(study / "manifest.json"))
    need(len(order) == len(set(order)) == len(rows) and set(order) == set(rows), "invalid registered order")
    request_bytes = {}
    with tarfile.open(study / "requests.tar", mode="r:") as archive:
        for member in archive:
            need(member.isfile() and member.name.endswith(".json.gz"), "unexpected request member")
            name = member.name[:-8]
            need(name in rows and name not in request_bytes, "unbound or duplicated request member")
            with archive.extractfile(member) as blob:
                wire = gzip.decompress(blob.read())
            validate_wire(wire, rows[name])
            request_bytes[name] = wire
    need(set(rows) == set(request_bytes), "missing request payload")
    return binding, order, rows, request_bytes, repeats(reg)


def validate_wire(wire, row):
    body = json.loads(wire)
    need(digest(wire) == row["request_sha256"] and len(wire) < MAX_WIRE_BYTES, "different execute wire")
    need(body["lang"] in ("CPP20", "RUST2024", "JAVA21", "ERLANG", "PYPY3", "JAVASCRIPT"), "unsupported submission language")
    need(body["lang"] == row["language"] and body["entry_point"] == row["entry_point"], "different language/entry")
    need(body["limits"] == dict(time_ms=NATIVE_LIMIT_MS, memory_mb=1536, wall_time_ms=WALL_LIMIT_MS, output_bytes=2 << 20),
         "different limits from raw Cloud arm")
    need(body["capture_limits"]["stdout_bytes"] == 2 << 20 and body["emit_logs"] is True,
         "different oracle capture contract")
    need(digest(body["stdin"].encode()) == row["input_sha256"] and
         digest(body["expected_stdout"].encode()) == row["expected_sha256"], "different oracle or input")
    content = {f["name"]: digest(base64.b64decode(f["data_b64"], validate=True)) for f in body["binaries"]}
    need(len(content) == len(body["binaries"]) > 0 and content == row["artifact_digests"], "wrong artifact set")
    need(not any(k.startswith("work_measurement") for k in body), "unexpected metered request")
    return body

def decode_terminal(raw):
    terminal = None
    chunks = {"stdout": [], "stderr": []}
    for frame in raw.decode("utf-8").split("\n\n"):
        event_lines, data_lines = [], []
        for line in frame.splitlines():
            if line.startswith("event:"):
                event_lines.append(line[6:].removeprefix(" "))
            if line.startswith("data:"):
                data_lines.append(line[5:].removeprefix(" "))
        if not event_lines and not data_lines:
            continue
        need(len(event_lines) == 1 and data_lines, "invalid SSE frame")
        need(terminal is None, "SSE data after terminal result")
        data = json.loads("\n".join(data_lines))
        if event_lines[0] == "result":
            terminal = data
        if event_lines[0] == "log" and data["stream"] in chunks:
            chunks[data["stream"]].append(data["chunk"])
    need(type(terminal) is dict, "missing SSE terminal result")
    for stream, parts in chunks.items():
        combined = "".join(parts)
        data = terminal.get(stream, "")
        need(type(data) is str and (not combined or not data or data == combined),
             f"inconsistent {stream} data")
        terminal[stream] = combined or data
    return terminal


def validate_completed(result, expected):
    need(result.get("status") == "Accepted" and result.get("verdict_source") == "stdout"
         and type(result.get("exit_code")) is int and result["exit_code"] == 0,
         "reference target did not complete correctly")
    need(not result.get("stdout_truncated") and not result.get("stderr_truncated")
         and result["stdout"].encode() == expected, "incorrect or truncated oracle output")
    need(not any(result.get(key) is not None for key in (
        "cpu_time_normalization", "cpu_time_sampling", "work_measurement",
        "work_measurement_shadow", "raw_cpu_time_ns")), "submission did not run on the ordinary clock")
    accounting = result["cpu_accounting"]
    user = accounting["wait_user_ns"]
    system = accounting["wait_system_ns"]
    baseline = accounting["rusage_baseline_ns"]
    selected = accounting["wait_target_ns"]
    need(all(type(value) is int and value >= 0 for value in (user, system, baseline, selected))
         and accounting["selected_source"] == "wait_rusage"
         and 0 < selected == user + system - baseline == result["cpu_time_ns"],
         "missing or inconsistent target-only native wait4 time")
    need(not any(key in accounting for key in ("rusage_baseline_user_ns", "rusage_baseline_system_ns",
                                                "wait_max_rss_kb", "wait_minor_faults")),
         "reference unexpectedly enabled standard-v1 telemetry")
    return dict(cpu_ns=selected, wait_user_ns=user, wait_system_ns=system,
                rusage_baseline_ns=baseline, selected_source=accounting["selected_source"])
