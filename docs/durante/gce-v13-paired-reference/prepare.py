"""Build the reproducible guest payload from registered v13 and solver artifacts."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
CONTROLLER = "8d7743569feac47ffd3d6c20e64d54d9af16a3a99eb333edd078d0aa56d6e0f5"
OPERATOR = "8da46e71af0b1385feab4d6df8535424cc273919a27805af2720d13aa18b51ea"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encoded(data):
    return (json.dumps(data, indent=2) + "\n").encode()


def answers(problem, seed, sizes):
    # Independent prefix-minimum and include/exclude oracles. Traverse the stream once.
    state = seed
    total = low = skip = take = 0
    best = None
    out = {}
    for n in range(1, max(sizes) + 1):
        state ^= (state << 13) & 0xffffffff
        state ^= state >> 17
        state ^= (state << 5) & 0xffffffff
        w = state % 1001
        if problem == "maxsub-floor":
            total += w - 500
            best = total - low if best is None else max(best, total - low)
            low = min(low, total)
        elif problem == "path-mwis":
            skip, take = max(skip, take), skip + w - 250
        else:
            raise ValueError(problem)
        if n in sizes:
            value = best if problem == "maxsub-floor" else max(skip, take)
            out[str(n)] = dict(stdin=f"{n} {seed}\n", expected_stdout=f"{value}\n")
    return out


def checked(data, digest):
    if sha(data) != digest:
        raise ValueError("artifact differs from its registration")
    return data


def build(args):
    prior = json.loads((HERE.parent / "gce-v13-judge-transfer/registration.json").read_bytes())
    runtime = prior["plan"]["arms"]["v13"]
    proto = json.loads((HERE / "protocol.json").read_bytes())
    operator = json.loads(args.operator.read_bytes())
    checked(json.dumps(operator, sort_keys=True).encode(), OPERATOR)
    payload = {name: (HERE / name).read_bytes() for name in ("guest.py", "guest.sh")}
    payload.update({"verify_durante_observation.py": (ROOT / "scripts/verify_durante_observation.py").read_bytes(),
        "bootstrap.sh": checked(args.bootstrap.read_bytes(), prior["payload"]["pilot/guest.sh"]),
        "controller": checked(args.controller.read_bytes(), CONTROLLER),
        "runtime.squashfs": checked(args.image.read_bytes(), runtime["image"].split(":")[1]),
        "operator.json": encoded(operator)})
    plan = dict(protocol=proto, controller=CONTROLLER, runtime=runtime, binaries={}, inputs={})
    historic = HERE.parent / "local-v13-contest-shadows/evidence.tar.gz"
    with tarfile.open(historic) as refs:
        for problem, source in [("maxsub-floor", args.maxsub), ("path-mwis", args.path)]:
            reg = json.load(refs.extractfile(problem + "/registration.json"))
            frozen = json.load(refs.extractfile(problem + "/frozen.json"))
            info = proto["problems"][problem]
            data = answers(problem, info["seed"], proto["sizes"])
            reference = frozen["cases"]["long-" + info["solvers"][0]]
            checked(data["2097152"]["expected_stdout"].encode(), reference["expected_sha256"])
            plan["inputs"][problem] = data
            with tarfile.open(fileobj=io.BytesIO(checked(source.read_bytes(), reg["archive_sha256"]))) as arc:
                for solver in info["solvers"]:
                    path = "bin/long-" + solver
                    digest = reg["payload"][path]
                    payload["bin/" + solver] = checked(arc.extractfile(path).read(), digest)
                    plan["binaries"][solver] = digest
    payload["plan.json"] = encoded(plan)
    with args.archive.open("xb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w|") as archive:
            for name, data in sorted(payload.items()):
                header = tarfile.TarInfo(name)
                header.size = len(data)
                header.mode = 0o755 if name.endswith(".sh") or name == "controller" or name.startswith("bin/") else 0o644
                archive.addfile(header, io.BytesIO(data))
    with args.archive.open("rb") as f:
        archive_sha = hashlib.file_digest(f, "sha256").hexdigest()
    args.plan.write_bytes(payload["plan.json"])
    args.registration.write_bytes(encoded(dict(archive_sha256=archive_sha,
        payload={key: sha(v) for key, v in sorted(payload.items())}, expected_rows={".": 92})))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("bootstrap", "controller", "image", "operator", "maxsub", "path", "archive", "plan", "registration"):
        parser.add_argument("--" + name, type=Path, required=True)
    build(parser.parse_args())
