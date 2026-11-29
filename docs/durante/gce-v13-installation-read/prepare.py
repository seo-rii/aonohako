"""Build both Go benchmark binaries from the same checkout and package four sealed files."""
import argparse
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PACKAGE = ROOT / "internal/durante"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("runtime", "archive", "registration"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    plan = json.loads((HERE / "protocol.json").read_bytes())
    env = {**os.environ, "CGO_ENABLED": "0", "GOOS": "linux", "GOARCH": "amd64", "GOAMD64": "v1",
           "GOTOOLCHAIN": plan["go"], "GOFLAGS": "", "GOWORK": "off"}
    version = subprocess.check_output(["go", "env", "GOVERSION"], env=env, cwd=ROOT, text=True).strip()
    if version != plan["go"]:
        raise ValueError("wrong Go toolchain")
    payload = {name: (HERE / name).read_bytes() for name in ("guest.py", "protocol.json")}
    for name, fixture in plan["fixtures"].items():
        data = (args.runtime / name).read_bytes()
        if len(data) != fixture["bytes"] or digest(data) != fixture["sha256"]:
            raise ValueError("wrong sealed fixture: " + name)
        payload["runtime/" + name] = data
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        baseline = tmp / "baseline.go"
        production = PACKAGE / "runtime_installation.go"
        baseline.write_bytes(subprocess.check_output(
            ["git", "show", plan["baseline"] + ":internal/durante/runtime_installation.go"], cwd=ROOT))
        # Omit the candidate-only helper tests from both benchmark binaries.
        empty = tmp / "empty_test.go"
        empty.write_text("package durante\n")
        for arm in ("base", "candidate"):
            overlay = {str(PACKAGE / "installation_read_test.go"): str(empty)}
            if arm == "base":
                overlay[str(production)] = str(baseline)
            config = tmp / "overlay.json"
            config.write_text(json.dumps({"Replace": overlay}))
            target = tmp / (arm + ".test")
            subprocess.run(["go", "test", "-overlay", str(config), *plan["build"], "-c", "-o", str(target),
                            "./internal/durante"], check=True, env=env, cwd=ROOT)
            payload["bench/" + arm] = target.read_bytes()
    with args.archive.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w") as tar:
            for name, data in sorted(payload.items()):
                info = tarfile.TarInfo(name)
                info.mode = 0o755 if name.startswith("bench/") else 0o644
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
    registration = {"payload": {name: digest(data) for name, data in sorted(payload.items())},
                    "archive_sha256": digest(args.archive.read_bytes()), "trials": plan["rounds"] * 2}
    args.registration.write_text(json.dumps(registration, indent=2) + "\n")


if __name__ == "__main__":
    main()
