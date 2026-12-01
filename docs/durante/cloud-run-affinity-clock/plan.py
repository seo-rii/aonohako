"""Freeze fresh placements, the common conversion and paired per-case schedules."""
from hashlib import sha256
import json
from pathlib import Path
from make_bootstrap import HERE, build


def plan():
    previous = HERE.parent / "cloud-run-managed-clock"
    source = json.loads((previous / "registration.json").read_bytes())
    out = {k:source[k] for k in ("image","region","payload_sha256","panel_sha256","runtime_bundle_sha256","cases")}
    names = [c["case"] for c in source["cases"]]
    orders = {}
    for i in range(12):
        phase = f"h{i}"
        order = []
        for rep in range(3):
            def digest(name):
                return sha256(f"affinity-v1/{phase}/{rep}/{name}".encode()).digest()
            for name in sorted(names, key=digest):
                modes = ("default", "single") if digest(name)[-1] % 2 == 0 else ("single", "default")
                order.extend([[name, rep, m] for m in modes])
        orders[phase] = order
    out.update(orders=orders, batch_size=4, max_placements=12, min_exact_matches=2,
               cpu_model="AMD EPYC 7B13", common_scale=[183855269,261566250],
               bootstrap_sha256=sha256(build().encode()).hexdigest(),
               affinity_guest_sha256=sha256((HERE/"guest.py").read_bytes()).hexdigest())
    return out


if __name__ == "__main__":
    print(json.dumps(plan(), indent=2, sort_keys=True))
