"""Drive and audit a live first-five native CPU quorum on the sealed contest panel."""
from collections import Counter
from functools import cache
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sys
import tarfile

HERE = Path(__file__).resolve().parent
NATIVE = HERE.parent / "cloud-run-native-cutoffs"
PROBES = HERE.parent / "cloud-run-global-probes"
sys.path.extend([str(PROBES), str(HERE.parent / "cloud-run-probe-fleets")])
from clock_model import calibrate
from export_reference import export_reference
from threshold_vote import BoundResult, TimingUnavailable, decide

AC, WA, TLE = "Accepted", "Wrong Answer", "Time Limit Exceeded"
LIMITS_MS = (1, 80, 2000)
ARCHIVE = "a58c1075cd8a42051c42566bf863ab2743beb7761a931ac792b13663e523be2b"
NATIVE_REGISTRATION = "da522dc255fed34c712993fc7beccb1160dcf7e0899461b16f52c7d2b4095a71"
NATIVE_GUEST = "230d18a3c25cacc0f916bcb42c1bd4f1c71333b956373c8d8917b43ac9117a2a"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


@cache
def originals():
    raw = (NATIVE / "registration.json").read_bytes()
    require(digest(raw) == NATIVE_REGISTRATION, "unverified parent native registration")
    records = json.loads(raw)["cases"]
    return {c["case"]: c for c in records if c["limit_ms"] == 2000}


@cache
def artifacts():
    archive = HERE / "target-artifacts.tar.xz"
    require(digest(archive.read_bytes()) == ARCHIVE, "target archive digest changed")
    with tarfile.open(archive, "r:xz") as stream:
        members = stream.getmembers()
        expected = {c["program_sha256"] for c in originals().values()}
        require(len(members) == len(expected) and {m.name for m in members} == expected
                and all(m.isreg() for m in members), "unexpected target archive membership")
        data = {m.name: stream.extractfile(m).read() for m in members}
    require(all(digest(raw) == key for key, raw in data.items()), "target program hash changed")
    return data


@cache
def parent_body_for():
    path = NATIVE / "guest.py"
    require(digest(path.read_bytes()) == NATIVE_GUEST, "different native request implementation")
    spec = importlib.util.spec_from_file_location("live_quorum_parent_native", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.body_for


@cache
def body_digest(name, raw_ms):
    case = originals()[name]
    data = artifacts()[case["program_sha256"]]
    return digest(parent_body_for()(case | {"limit_ms": raw_ms}, data))


def setup(reg, probe_groups):
    cases = originals()
    require(reg["cases"] == [{k: v for k, v in c.items() if k != "stdin"} for c in cases.values()]
            and all(body_digest(c, 2000) == row["body_sha256"] for c, row in cases.items()),
            "native request panel differs from the sealed registration")
    fixed = export_reference(PROBES)
    keys = fixed["control_keys"]
    require(reg["controls"] == keys and len(probe_groups) == 5 and all(set(g) == set(keys) for g in probe_groups),
            "expected exactly the five enrolled slots and frozen 24 reference probes")
    return calibrate(fixed["reference"], [[g[k] for k in keys] for g in probe_groups], selection="enrolled")


def validate_receipt(identity, case, request, receipt):
    require(isinstance(receipt, dict) and all(receipt.get(k) == v for k, v in identity.items()),
            "response differs from enrolled identity")
    require(receipt["case"] == case["case"] and type(receipt["rep"]) is int and receipt["rep"] == request.repetition
            and type(receipt["raw_limit_ms"]) is int and receipt["raw_limit_ms"] == request.raw_limit_ms,
            "response belongs to another native request")
    require(all(receipt[k] == case[k] for k in ("program_sha256", "input_sha256"))
            and receipt["registered_body_sha256"] == case["body_sha256"]
            and receipt["body_sha256"] == body_digest(case["case"], request.raw_limit_ms),
            "response does not match the exact native HTTP body")
    result, output = receipt["result"], receipt["stdout"]
    require(isinstance(result, dict) and isinstance(output, str) and digest(output.encode()) == receipt["stdout_sha256"]
            and type(receipt["elapsed_ns"]) is int and receipt["elapsed_ns"] > 0
            and receipt["status"] == result["status"] and receipt["cpu_ns"] == result.get("cpu_time_ns")
            and receipt.get("reason") == result.get("reason"), "inconsistent response envelope")
    if result["status"] in (AC, WA):
        require(not result.get("stdout_truncated") and not result.get("stderr_truncated")
                and result.get("stdout", output) == output,
                "missing, truncated or inconsistent completed stdout")
        expected = AC if output == case["expected_stdout"] else WA
        require(result["status"] == expected, "native checker and observed stdout disagree")
    return result


def run_fleet(reg, probe_groups, launch, *, identities=None):
    """Return the 21 sequential timing/verdict records in registered order.

    launch(name, nominal_limit_ms, request) returns the unmodified authenticated
    guest JSON. Transport errors terminate only the affected decision.
    """
    profile = setup(reg, probe_groups)
    if identities is None:
        identities = reg.get("worker_identities", [])
    require(len(identities) == 5
            and all(all(isinstance(i.get(k), str) and i[k] for i in identities)
                    and len({i[k] for i in identities}) == 5 for k in ("service", "revision", "instance_uuid")),
            "five distinct enrolled worker identities required")
    decisions = []
    for name, case in originals().items():
        for limit in LIMITS_MS:
            calls = []
            completions = set()

            def observed(request):
                call = dict(slot=request.slot, rep=request.repetition, raw_limit_ms=request.raw_limit_ms)
                calls.append(call)
                response = launch(name, limit, request)
                result = validate_receipt(identities[request.slot], case, request, response)
                call.update(status=result["status"], cpu_ns=response["cpu_ns"], elapsed_ns=response["elapsed_ns"],
                            body_sha256=response["body_sha256"], stdout_sha256=response["stdout_sha256"])
                if result["status"] in (AC, WA):
                    completions.add((result["status"], response["stdout_sha256"]))
                    require(len(completions) <= 1, "mixed completed output verdicts")
                return BoundResult(request, result)

            try:
                timing = decide(profile, limit * 1_000_000, observed, selection="enrolled")
                if timing.within_limit:
                    require(len(completions) == 1, "within-limit group has no unambiguous completed output")
                    ((status, _),) = completions
                else:
                    status = TLE
                result = dict(status=status, within_limit=timing.within_limit)
            except (KeyError, TypeError, ValueError, OSError, RuntimeError) as error:
                # Original response, including RE/wall/OOM and partial stdout,
                # remains in the corresponding service's raw decision journal.
                result = dict(status="Unavailable", within_limit=None, reason=str(error))
                if isinstance(error, TimingUnavailable):
                    result["native_status"] = error.response.result.get("status")
            result.update(launches=len(calls), elapsed_ns=sum(c.get("elapsed_ns", 0) for c in calls),
                          native_statuses=dict(Counter(c["status"] for c in calls if "status" in c)), calls=calls)
            decisions.append(dict(case=name, limit_ms=limit, result=result))
    return decisions
