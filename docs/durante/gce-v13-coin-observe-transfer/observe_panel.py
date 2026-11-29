"""Identical ordinary public requests, operator diagnostics and counterbalanced order."""
import json


def request(plan, cell, artifact):
    key, _ = cell
    case = plan["cases"][key]
    return dict(lang="CPP20", problem_id="minimum-coins-pilot", binaries=[artifact],
                stdin=case["stdin"], expected_stdout=case["expected_stdout"], limits=plan["nominal_limits"])


def environment(plan, arm):
    if arm not in ("native", "observe"):
        raise ValueError("unknown public arm")
    setting = "v1" if arm == "observe" else "off"
    return {
        "AONOHAKO_DURANTE_FAMILIES": "cpp",
        "AONOHAKO_DURANTE_LATENCY_BOUND": setting,
        "AONOHAKO_DURANTE_MEMORY_OPERAND_BYTES": setting,
        "AONOHAKO_DURANTE_JUDGE_AUTO": "off",
        "AONOHAKO_DURANTE_JUDGE_AUTO_CONFIRM_TIMEOUT": "off",
        "AONOHAKO_DURANTE_RESOURCE_POLICY": json.dumps({"max_limits": plan["resource_limits"],
                                                         "memory_budget_mb": 2048, "reserved_memory_mb": 512}),
    }


def schedule(plan, phase):
    cells, arms = plan["protocol"]["cells"], plan["protocol"]["arms"]
    if phase == "repeat":
        cells, arms = cells[::-1], arms[::-1]
    for rep in range(plan["protocol"]["repetitions"]):
        for i, cell in enumerate(cells[rep:] + cells[:rep]):
            order = arms[::-1] if (rep + i) % 2 else arms
            for arm in order:
                yield rep, cell, arm
