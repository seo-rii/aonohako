"""Verify content-addressed C++ and Rust inputs and their compiled ELF artifacts."""
import base64
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import tarfile


SHARED = Path(__file__).resolve().parent.parent / "component-heap-holdout/packet.py"
if not SHARED.is_file():
    SHARED = Path(__file__).with_name("shared_packet.py")
SHARED_SHA = "c25fc49719c0e442ed77c149cac832f6269ce0266f312089892e6de556076bb7"
if sha256(SHARED.read_bytes()).hexdigest() != SHARED_SHA:
    raise ValueError("different common compile and execute packet implementation")
spec = importlib.util.spec_from_file_location("heap_common_packet", SHARED)
common = importlib.util.module_from_spec(spec)
spec.loader.exec_module(common)
digest = common.digest
compile_request = common.compile_request
execute_request = common.execute_request
case_manifest = common.case_manifest
fingerprint = common.fingerprint
write_packet = common.write_packet

LANGUAGES = {"cpp": ("CPP20", "Main.cpp", "Main"), "rust": ("RUST2024", "Main.rs", "Main")}
CASES = {f"{lang}-{name}" for lang in LANGUAGES for name in ("dijkstra-heap-lite", "dijkstra-heap-full", "lcs-full")}


def artifact_digests(case, artifacts):
    if not isinstance(artifacts, list) or len(artifacts) != 1 or artifacts[0]["name"] != case["entry_point"]:
        raise ValueError("expected a single native Main executable")
    data = base64.b64decode(artifacts[0]["data_b64"], validate=True)
    if not data.startswith(b"\x7fELF\x02\x01\x01") or len(data) < 64 or int.from_bytes(data[18:20], "little") != 62:
        raise ValueError("expected a little-endian x86-64 ELF executable")
    return {case["entry_point"]: digest(data)}


def read_packet(directory):
    registration = json.loads((directory / "registration.json").read_bytes())
    bundle = directory / "targets.tar.gz"
    if digest(bundle.read_bytes()) != registration["targets_sha256"]:
        raise ValueError("different registered input archive")
    if set(registration["case_order"]) != CASES or len(registration["case_order"]) != len(CASES):
        raise ValueError("expected six native-language holdout cases")
    cases = {}
    with tarfile.open(bundle) as archive:
        for name in registration["case_order"]:
            item = registration["cases"][name]
            case = {k: item[k] for k in ("language", "source_name", "entry_point")}
            for key in ("program", "input", "expected"):
                sha = item[key + "_sha256"]
                case[key] = common.unpack(archive, "content/" + sha)
                if digest(case[key]) != sha:
                    raise ValueError(f"changed {key} for {name}")
            cases[name] = case
    if case_manifest(cases) != registration["cases"]:
        raise ValueError("case manifest differs")
    return cases
