"""Register an identical archive and randomized interleaving on four Cloud Run services."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import tarfile

PHASES = tuple(f"h{i}" for i in range(8))
REGION = "asia-northeast3"
BASE_IMAGE = "asia.gcr.io/hancomac/aonohako-jungol@sha256:4300ef9276d94a8fd549e8720c6e47f950829dd8c661bd5a6c51082de3a57f77"


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def order_for(phase, names):
    order = []
    for rep in range(7):
        ranked = sorted(names, key=lambda name: sha256(f"common-cpu-v1/{phase}/{rep}/{name}".encode()).digest())
        order.extend([[case, rep] for case in ranked])
    return order


def register(payload):
    with tarfile.open(payload) as archive:
        panels = [m for m in archive.getmembers() if m.name.removeprefix("./") == "panel.json" and m.isfile()]
        if len(panels) != 1:
            raise ValueError("archive requires one panel.json")
        panel_bytes = archive.extractfile(panels[0]).read()
    panel = json.loads(panel_bytes)
    names = [c["case"] for c in panel["cases"]]
    if not names or len(set(names)) != len(names):
        raise ValueError("empty or duplicate corpus identities")
    return dict(image=BASE_IMAGE, region=REGION, generation=2, cpu=1, concurrency=1,
                payload_sha256=sha256(payload.read_bytes()).hexdigest(), panel_sha256=sha256(panel_bytes).hexdigest(),
                orders={p:order_for(p,names) for p in PHASES}, cases=panel["cases"])


if __name__ == "__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("payload",type=Path)
    cli.add_argument("registration",type=Path)
    args=cli.parse_args()
    args.registration.write_bytes(encoded(register(args.payload)))
