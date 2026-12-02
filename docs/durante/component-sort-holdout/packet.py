"""Bind four managed-runtime rank-query workloads to the shared compile and execute protocol."""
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

LANGUAGES = common.LANGUAGES
artifact_digests = common.artifact_digests
CASES = {f"{family}-sort-bs-lite" for family in LANGUAGES}


def read_packet(directory):
    registration = json.loads((directory / "registration.json").read_bytes())
    bundle = directory / "targets.tar.gz"
    if digest(bundle.read_bytes()) != registration["targets_sha256"]:
        raise ValueError("different registered input archive")
    if set(registration["case_order"]) != CASES or len(registration["case_order"]) != len(CASES):
        raise ValueError("expected four managed-runtime sorting cases")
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
