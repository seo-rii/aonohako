"""Use the same public requests and run each arm with its own registered role settings."""
import json
from pathlib import Path

from shared_panel import ordinary, schedule

HERE = Path(__file__).resolve().parent


def environment_for(operator, plan, arm, public):
    if arm not in ("native", "baseline", "candidate"):
        raise ValueError("unrecognized cost comparison arm")
    role = "controller" if public else "worker"
    prefix = "candidate-" if arm == "candidate" else ""
    env = json.loads((HERE / (prefix + role + "-env.json")).read_bytes())
    if arm == "native":
        env["AONOHAKO_DURANTE_JUDGE_AUTO"] = "off"
        env["AONOHAKO_DURANTE_JUDGE_AUTO_CONFIRM_TIMEOUT"] = "off"
    return env
