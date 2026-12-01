"""Preregister policies and enrollment without inspecting any submission time."""
import argparse
from hashlib import sha256
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
COMMON=HERE.parent/"cloud-run-common-clock"
sys.path.insert(0,str(COMMON))
from register import register, encoded, order_for

LABELS=("AMD EPYC 9B14", "Intel(R) Xeon(R) CPU @ 2.20GHz","Intel(R) Xeon(R) Platinum 8481C CPU @ 2.70GHz")
SLOTS=tuple(f"h{i}" for i in range(12))


def plan(payload):
    reg=register(payload)
    reg["orders"]={p:order_for(p,[c["case"] for c in reg["cases"]]) for p in SLOTS}
    reg["required_cpu_models"]=list(LABELS)
    reg["max_placements"]=12
    reg["batch_size"]=4
    return reg


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("payload",type=Path)
    cli.add_argument("output",type=Path)
    args=cli.parse_args()
    args.output.write_bytes(encoded(plan(args.payload)))
