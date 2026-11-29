"""Choose the registered role files and send identical ordinary requests to all arms."""
import json
from pathlib import Path

from three_panel import ordinary, schedule


def environment_for(operator, plan, arm, public):
    root = Path(__file__).resolve().parent
    if arm not in ("native", "baseline", "candidate"):
        raise ValueError("unregistered arm")
    name = "controller-env.json" if public else "worker-env.json"
    if public and arm != "candidate":
        name = "baseline-" + name
    env = json.loads((root / name).read_bytes())
    if arm == "native":
        env["AONOHAKO_DURANTE_JUDGE_AUTO"] = "off"
        env["AONOHAKO_DURANTE_JUDGE_AUTO_CONFIRM_TIMEOUT"] = "off"
    return env
