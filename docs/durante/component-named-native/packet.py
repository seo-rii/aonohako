"""Read the fixed native programs and construct the two ordinary judge requests."""
import base64
from hashlib import sha256
import json
from pathlib import Path
import tarfile


def digest(data):
    return sha256(data).hexdigest()


def fingerprint(request):
    return digest(json.dumps(request, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                             allow_nan=False).encode())


def read_packet(root):
    root = Path(root)
    registration = json.loads((root / "registration.json").read_bytes())
    archive = root / "targets.tar.gz"
    if digest(archive.read_bytes()) != registration["targets_sha256"]:
        raise ValueError("different registered native archive")
    cases = {}
    with tarfile.open(archive, mode="r:gz") as contents:
        for name in registration["case_order"]:
            spec = registration["cases"][name]
            case = {key: spec[key] for key in ("language", "entry_point", "source_name")}
            for field in ("binary", "program", "input", "expected"):
                expected = spec[field + "_sha256"]
                member = contents.getmember("content/" + expected)
                if not member.isfile():
                    raise ValueError(f"missing bytes for {name}/{field}")
                data = contents.extractfile(member).read()
                if digest(data) != expected:
                    raise ValueError(f"changed {name}/{field}")
                case[field] = data
            cases[name] = case
    if len(cases) != 4 or len(cases) != len(registration["case_order"]):
        raise ValueError("expected four distinct submissions")
    return cases


def artifact_digests(case, artifacts):
    if len(artifacts) != 1 or artifacts[0]["name"] != case["entry_point"]:
        raise ValueError("expected one native Main executable")
    data = base64.b64decode(artifacts[0]["data_b64"], validate=True)
    if data != case["binary"] or data[:7] != b"\x7fELF\x02\x01\x01" or int.from_bytes(data[18:20], "little") != 62:
        raise ValueError("changed executable bytes or architecture")
    return {case["entry_point"]: digest(data)}


def artifact_map(cases):
    return {name: [dict(name=case["entry_point"], data_b64=base64.b64encode(case["binary"]).decode("ascii"))]
            for name, case in cases.items()}


def execute_request(name, case, artifacts, *, limit_ms=6000):
    artifact_digests(case, artifacts)
    return dict(lang=case["language"], problem_id="component-live-" + name, entry_point=case["entry_point"],
                stdin=case["input"].decode(), binaries=artifacts, emit_logs=True,
                capture_limits=dict(stdout_bytes=2 << 20), expected_stdout=case["expected"].decode(),
                limits=dict(time_ms=limit_ms, memory_mb=1536, wall_time_ms=30000, output_bytes=2 << 20))
