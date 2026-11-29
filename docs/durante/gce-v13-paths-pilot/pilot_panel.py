"""Build exactly the ordinary requests and registration used on both guests."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for name in ("gce-v13-paths-confirm", "gce-v13-coin-live", "gce-v13-edit-live"):
    sys.path.append(str(HERE.parent / name))

from confirm_panel import ordinary as graph_request, schedule
from coin_panel import environment


def ordinary(plan, cell, artifact):
    size, solver, limit, mode = cell
    body = graph_request(plan, [size, solver, limit], artifact)
    if mode == "wrong":
        body["expected_stdout"] = plan["protocol"]["wrong_expected_stdout"]
    elif mode == "unregistered":
        body["problem_id"] += "-unregistered"
    elif mode not in ("correct", "tight"):
        raise ValueError("unknown graph trial mode")
    return body


def environment_for(operator, plan, arm, public):
    model = plan["models"]["candidate"]
    env = environment(operator, dict(plan, **model), public)
    active = public and arm == "candidate"
    env["AONOHAKO_DURANTE_JUDGE_AUTO"] = "on" if active else "off"
    if public:
        env["AONOHAKO_DURANTE_JUDGE_AUTO_CONFIRM_TIMEOUT"] = "on" if active else "off"
    return env
