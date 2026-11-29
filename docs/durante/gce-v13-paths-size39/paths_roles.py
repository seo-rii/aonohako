"""Select the registered role for each public controller and its private worker."""
import json
from pathlib import Path


def environment_for(operator, plan, arm, public):
    root = Path(__file__).resolve().parent
    if arm == "native" and public:
        env = json.loads((root / "baseline-controller-env.json").read_bytes())
        env["AONOHAKO_DURANTE_JUDGE_AUTO"] = "off"
        env["AONOHAKO_DURANTE_JUDGE_AUTO_CONFIRM_TIMEOUT"] = "off"
        return env
    if arm not in ("native", "baseline", "candidate"):
        raise ValueError("unknown role")
    name = "controller-env.json" if public else "worker-env.json"
    if arm == "candidate":
        name = "size-" + name
    return json.loads((root / name).read_bytes())
