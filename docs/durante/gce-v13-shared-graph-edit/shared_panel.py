"""Ordinary calls to a single controller serving two problem IDs."""
import json
from pathlib import Path

from confirm_panel import ordinary as base_request, schedule

HERE = Path(__file__).resolve().parent


def ordinary(plan, cell, artifact):
    size, solver, limit, mode = cell
    body = base_request(plan, [size, solver, limit], artifact)
    ids = plan["problem_ids"]
    problem = ids[size]
    if mode == "swapped-id":
        problem, = set(ids.values()) - {problem}
    elif mode == "wrong":
        body["expected_stdout"] = plan["protocol"]["wrong_expected_stdout"]
    elif mode != "correct":
        raise ValueError("unknown trial mode")
    body["problem_id"] = problem
    return body


def environment_for(operator, plan, arm, public):
    path = HERE / ("controller-env.json" if public else "worker-env.json")
    env = json.loads(path.read_bytes())
    if arm == "native":
        env["AONOHAKO_DURANTE_JUDGE_AUTO"] = "off"
        env["AONOHAKO_DURANTE_JUDGE_AUTO_CONFIRM_TIMEOUT"] = "off"
    elif arm != "candidate":
        raise ValueError("unknown trial arm")
    return env
