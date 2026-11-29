"""Send ordinary bodies, including an incorrect submission with the real answer."""
from completed_panel import environment_for, schedule
from three_panel import ordinary as previous_request


def ordinary(plan, cell, artifact):
    key, solver, limit, mode = cell
    if mode == "wrong-submission":
        cell = [key, solver, limit, "correct"]
    return previous_request(plan, cell, artifact)
