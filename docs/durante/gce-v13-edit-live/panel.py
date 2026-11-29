"""Shared request identities and the frozen two-price routing rule."""
import hashlib
import json
from fractions import Fraction

AC = "Accepted"
TLE = "Time Limit Exceeded"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def schedule(plan, phase):
    cells = [(size, solver, limit) for size, data in plan["inputs"].items()
             for solver in plan["protocol"]["solvers"] for limit in data["limits_ms"]]
    if phase == "repeat":
        cells.reverse()
    for rep in range(plan["protocol"]["repetitions"]):
        offset = rep % len(cells)
        for i, (size, solver, limit) in enumerate(cells[offset:] + cells[:offset]):
            yield [rep, size, solver, limit], (["native", "clock"] if (rep + i) % 2 else ["clock", "native"])


def request(plan, cell, artifact, kind):
    _, size, _, limit = cell
    p, data = plan["protocol"], plan["inputs"][size]
    body = dict(problem_id="edit-live", lang="CPP20", binaries=[artifact], stdin=data["stdin"],
                expected_stdout=data["expected_stdout"], emit_logs=True,
                limits=dict(time_ms=limit, wall_time_ms=p["nominal_wall_ms"],
                            memory_mb=p["nominal_memory_mb"], output_bytes=p["output_bytes"]))
    if kind == "clock":
        body.update(work_measurement=True, work_measurement_judge=True, work_measurement_time=True,
                    work_measurement_limits=p["raw_limits"])
    return body


def route(receipt, upper, limit):
    execution = receipt["work_measurement_execution"]
    if receipt["status"] == TLE and execution["termination_source"] in ("durante_work_clock", "durante_work_clock_final"):
        return "timed_out"
    if receipt["status"] != AC or execution["termination_source"] != "stdout":
        raise ValueError("clock did not reach an eligible decision: " + str(receipt.get("status")))
    report = receipt["work_measurement"]
    if not report["complete"] or not execution["output_matches"]:
        raise ValueError("clock completion lacked checked counts and output")
    work = report["instructions"] + report["rep_bytes"]
    return "accepted" if work * Fraction(upper) <= limit * 1_000_000 else "fallback"


def environment(operator, plan, public):
    operator = dict(operator)
    models = json.loads(operator["AONOHAKO_DURANTE_TIME_MODELS"])
    model = models["models"][0]
    model.update(model_id=plan["policy"]["model_id"], reference_id=plan["policy"]["reference_id"])
    model["coefficients"] = {k: plan["policy"][k] for k in model["coefficients"]}
    models["profiles"][0]["model_id"] = model["model_id"]
    cases = []
    for data in plan["inputs"].values():
        for limit in data["limits_ms"]:
            entry = dict(problem_id="edit-live", source_language="CPP20", stdin_sha256=sha(data["stdin"].encode()),
                         time_ms=limit, model_binding=plan["binding"])
            if public:
                entry.update(wall_time_ms=plan["protocol"]["nominal_wall_ms"], memory_mb=plan["protocol"]["nominal_memory_mb"])
            cases.append(entry)
    operator.update(AONOHAKO_DURANTE_JUDGE_AUTO="off", AONOHAKO_DURANTE_TIME_MODELS=json.dumps(models),
                    AONOHAKO_DURANTE_JUDGE_CASES=json.dumps(dict(schema=2 if public else 1, cases=cases)))
    return operator
