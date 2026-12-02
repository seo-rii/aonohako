"""Apply the frozen completed-time price to 100 process- and oracle-bound launches per suite."""

import importlib.util
import json
from collections import Counter
from pathlib import Path

from price import estimate, memory_observation

HERE = Path(__file__).resolve().parent
SHARED = HERE.parent / "component-corpus100/score.py"
spec = importlib.util.spec_from_file_location("shared_receipts", SHARED)
common = importlib.util.module_from_spec(spec)
spec.loader.exec_module(common)
launch_prices = common.price_function()

FREEZE = "49503411012bfab38b414acccf69fdbe37c3b69c"
REGISTRATION_SHA = "aacb8bba7286bb21e43b445809b64472820215382e94023325c7b3534ca2e1a4"


def components(slots, rates):
    adjusted, memory = [], []
    for slot in range(5):
        group = slots[slot]
        adjusted.append([launch_prices(a, rates[slot], Counter())[0][1] for a in group])
        memory.append([memory_observation(a) for a in group])
    return adjusted, memory


def replay():
    reg = common.read(HERE / "registration.json")
    for name, expected in reg["source_sha256"].items():
        assert common.digest((HERE / name).read_bytes()) == expected
    directories = [SHARED.parent, HERE.parent / "component-corpus100-validation", HERE]
    suites = [common.read(d / "request-manifest.json")["cases"] for d in directories]
    assert len({r["input_sha256"] for cases in suites for r in cases}) == 300
    for rows in zip(*suites, strict=True):
        for key in ("case_id", "source_sha256", "artifact_digests", "entry_point", "language"):
            assert rows[0][key] == rows[1][key] == rows[2][key]
    return common.replay(root=HERE, freeze=FREEZE, registration_sha=REGISTRATION_SHA,
                         completed_launches=lambda slots, rates: estimate(*components(slots, rates)))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("replay requires standard Python assertions")
    print(json.dumps(replay(), indent=2, sort_keys=True, allow_nan=False))
