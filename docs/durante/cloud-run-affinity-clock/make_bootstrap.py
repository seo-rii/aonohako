"""Emit the Cloud Run python -c entrypoint from these three registered sources."""
import base64
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent


def build():
    modules = (("clock_bootstrap", HERE.parent / "cloud-run-common-clock/bootstrap.py"),
               ("runtime_bootstrap", HERE.parent / "cloud-run-managed-clock/runtime_bootstrap.py"))
    lines = ["import base64, os, sys, types"]
    for name, path in modules:
        encoded = base64.b64encode(path.read_bytes()).decode()
        lines.extend([f"m = types.ModuleType({name!r})", f"sys.modules[{name!r}] = m",
                      f"exec(base64.b64decode({encoded!r}), m.__dict__)"])
    guest = (HERE / "guest.py").read_bytes()
    lines.append(f"os.environ['AFFINITY_GUEST_SHA256'] = {sha256(guest).hexdigest()!r}")
    lines.append(f"exec(base64.b64decode({base64.b64encode(guest).decode()!r}))")
    return "\n".join(lines)


if __name__ == "__main__":
    print(build(), end="")
