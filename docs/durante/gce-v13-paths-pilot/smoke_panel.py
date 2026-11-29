"""Run ordinary requests with the exact controller and worker environment exports."""
import json
from pathlib import Path

from pilot_panel import ordinary, schedule
from panel import sha


def environment_for(operator, plan, arm, public):
    role = "controller" if public else "worker"
    raw = (Path(__file__).resolve().parent / (role + "-env.json")).read_bytes()
    if arm != "candidate" or sha(raw) != plan["exports"][role]:
        raise ValueError("different exported operator environment")
    return json.loads(raw)
