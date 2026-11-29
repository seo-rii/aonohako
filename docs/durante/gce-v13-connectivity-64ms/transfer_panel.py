"""Use a separate service pair only for preselected ample-clock requests."""
import json
from pathlib import Path

from dc_panel import ordinary as prior_request, environment_for as prior_environment, schedule


def ordinary(plan, cell, artifact):
    key, solver, ms, mode = cell
    return prior_request(plan, [key, solver, ms, "correct"] if mode == "full-clock" else cell, artifact)


def endpoint_arm(arm, cell):
    return "diagnostic" if arm == "candidate" and cell[-1] == "full-clock" else arm


def environment_for(operator, plan, arm, public):
    if arm != "diagnostic":
        return prior_environment(operator, plan, arm, public)
    role = "controller" if public else "worker"
    return json.loads((Path(__file__).resolve().parent / ("diagnostic-" + role + "-env.json")).read_bytes())
