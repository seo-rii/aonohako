"""Freeze real native execute requests and an interleaved schedule for two workers."""
import sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
COMMON=HERE.parent/"cloud-run-common-clock"
sys.path.insert(0,str(COMMON))
from register import register, encoded, order_for

PHASES=("h0","h1")


def make(archive):
    r=register(archive)
    names=[c["case"] for c in r["cases"]]
    r["orders"]={p:[row for row in order_for(p,names) if row[1]<3] for p in PHASES}
    return r


if __name__=="__main__":
    Path(sys.argv[2]).write_bytes(encoded(make(Path(sys.argv[1]))))
