"""Reuse the edit study's public client, selecting the registered coin problem."""
import json

import panel
from panel import route, schedule, sha


def request(plan, cell, artifact, kind):
    body = panel.request(plan, cell, artifact, kind)
    body["problem_id"] = plan["protocol"]["problem_id"]
    return body


def environment(operator, plan, public):
    env = panel.environment(operator, plan, public)
    registry = json.loads(env["AONOHAKO_DURANTE_JUDGE_CASES"])
    for case in registry["cases"]:
        case["problem_id"] = plan["protocol"]["problem_id"]
    env["AONOHAKO_DURANTE_JUDGE_CASES"] = json.dumps(registry)
    return env
