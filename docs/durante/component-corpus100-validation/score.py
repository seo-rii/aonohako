"""Verify the registered validation cohort and score its common price from original receipts."""

import importlib.util
import json
from pathlib import Path

from price import estimate

HERE = Path(__file__).resolve().parent
SHARED = HERE.parent / "component-corpus100/score.py"
spec = importlib.util.spec_from_file_location("first_hundred_replay", SHARED)
common = importlib.util.module_from_spec(spec)
spec.loader.exec_module(common)

FREEZE = "b86c76190b6fc66d32502e7d8ea21b9a97bd7091"
REGISTRATION_SHA = "6adc97809d5c3b349cffa3f46d967b006c4383f0bcc7e1d81d7c74b77d261e96"


def replay():
    reg = common.read(HERE / "registration.json")
    for name, expected in reg["source_sha256"].items():
        assert common.digest((HERE / name).read_bytes()) == expected
    first = common.read(SHARED.parent / "request-manifest.json")["cases"]
    second = common.read(HERE / "request-manifest.json")["cases"]
    assert len({r["input_sha256"] for r in first + second}) == 200
    for x, y in zip(first, second, strict=True):
        assert (x["case_id"], x["artifact_digests"], x["source_sha256"]) == (y["case_id"], y["artifact_digests"], y["source_sha256"])
    return common.replay(root=HERE, freeze=FREEZE, registration_sha=REGISTRATION_SHA, completed_price=estimate)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("replay requires standard Python assertions")
    print(json.dumps(replay(), indent=2, sort_keys=True, allow_nan=False))
