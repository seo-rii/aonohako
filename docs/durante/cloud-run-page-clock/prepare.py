"""Build the paired trial from the immutable long-clock archive."""
import argparse
import gzip
from hashlib import sha256
import io
import json
from pathlib import Path
import tarfile

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "cloud-run-long-clock/registration.json"
PREVIOUS_SHA = "2a10b48815d410a198d0932bb95fc84b8fbbe17eb13bda8d6ad33a5c2a9b352a"


def schedule(cases, repetitions, phase):
    for rep in range(repetitions):
        ordered = sorted(cases, key=lambda key: sha256(f"page-clock/{phase}/{rep}/{key}".encode()).digest())
        for position, key in enumerate(ordered):
            policies = ("default", "off") if (position + rep) % 2 == 0 else ("off", "default")
            for policy in policies:
                yield key, rep, policy


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def build(source, archive, reg):
    previous = PREVIOUS.read_bytes()
    if sha256(previous).hexdigest() != PREVIOUS_SHA:
        raise ValueError("different long-clock registration")
    registered = json.loads(previous)
    if sha256(source.read_bytes()).hexdigest() != registered["payload_sha256"]:
        raise ValueError("different long-clock archive")
    targets = [c["case"] for c in registered["targets"]]
    orders = {}
    for phase in ("h0", "h1", "h2", "h3", "h4", "gce"):
        reps = registered["gce_repeats" if phase == "gce" else "cloud_repeats"]
        orders[phase] = list(schedule(registered["controls"], reps, phase)) + list(schedule(targets, reps, phase))
    trial = encoded(dict(orders=orders, long_registration_sha256=PREVIOUS_SHA))
    guest = (HERE / "guest.py").read_bytes()
    with tarfile.open(source) as old, archive.open("wb") as out, gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w") as tar:
            for member in old:
                if not member.isfile():
                    raise ValueError("unexpected entry in the registered archive")
                stream = old.extractfile(member)
                if member.name == "guest.py":
                    member.name = "long_guest.py"
                tar.addfile(member, stream)
            for name, data in [("guest.py", guest), ("trial.json", trial)]:
                entry = tarfile.TarInfo(name)
                entry.size = len(data)
                tar.addfile(entry, io.BytesIO(data))
    registered.update(orders=orders, long_registration_sha256=PREVIOUS_SHA, long_guest_sha256=registered["guest_sha256"],
                      trial_sha256=sha256(trial).hexdigest(), guest_sha256=sha256(guest).hexdigest(),
                      payload_sha256=sha256(archive.read_bytes()).hexdigest())
    reg.write_bytes(encoded(registered))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "archive", "registration"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    build(args.source, args.archive, args.registration)
