"""Build ordinary requests for the three-problem configuration on both guest and replay."""
from shared_panel import environment_for, ordinary as shared_request, schedule


def ordinary(plan, cell, artifact):
    size, solver, ms, mode = cell
    if mode in ("correct", "wrong"):
        return shared_request(plan, cell, artifact)
    body = shared_request(plan, [size, solver, ms, "correct"], artifact)
    if mode != "off-limit":
        body["problem_id"] = plan["control_problem_ids"][mode]
    return body
