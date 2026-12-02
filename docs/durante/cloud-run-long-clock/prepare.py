"""Assemble a deterministic panel from the two frozen workload registries."""
import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import shutil
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
STUDIES = HERE.parent
sys.path.insert(0, str(STUDIES / "long-managed-algorithms"))
from long_cases import export


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def save(path, value):
    path.write_text(json.dumps(value, sort_keys=True, indent=2) + "\n")


def schedule(keys, repeats, phase):
    for rep in range(repeats):
        def ordering(key):
            return sha256(f"long-clock/{phase}/{rep}/{key}".encode()).digest()
        for key in sorted(keys, key=ordering):
            yield key, rep


def build(controls_archive, archive, registration):
    source = STUDIES / "cloud-run-probe-fleets/registration.json"
    ref = json.loads(source.read_bytes())
    if digest(source) != "ea69620e55454fde11f5d80419d898d0fb3150046e10036330b4d0ed6e3fca9e" or digest(controls_archive) != ref["payload_sha256"]:
        raise ValueError("expected the frozen #249 control archive")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        targets = export(root / "targets")
        if digest(root / "targets/registration.json") != "df995194c41dbd81dd204ab153fd2c2a2f0bd14f0c425562822d1a553b1a928a":
            raise ValueError("different extended target registry")
        with tarfile.open(controls_archive) as source_tar:
            for entry in source_tar:
                parts = PurePosixPath(entry.name).parts
                if parts[:2] != ("managed", "controls"):
                    continue
                if not entry.isfile() or len(parts) < 3 or ".." in parts:
                    raise ValueError("unexpected entry in the sealed control archive")
                dest = root.joinpath(*parts[1:])
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open("xb") as out:
                    shutil.copyfileobj(source_tar.extractfile(entry), out)
        shutil.copyfile(HERE / "guest.py", root / "guest.py")
        shutil.copyfile(STUDIES / "cloud-run-managed-clock/guest.py", root / "managed_guest.py")
        shutil.copyfile(STUDIES / "cloud-run-common-clock/guest.py", root / "native_guest.py")
        if digest(root / "controls/native_guest.py") != digest(root / "native_guest.py"):
            raise ValueError("the boot probes used a different native guest")
        control_panel = json.loads((root / "controls/panel.json").read_bytes())
        original_cases = {c["case"]: c for c in ref["cases"]}
        if (len(control_panel["cases"]) != 24 or any(c != original_cases[c["case"]] for c in control_panel["cases"])
                or {c["case"] for c in control_panel["cases"]} != set(ref["control_keys"])):
            raise ValueError("control cases differ from the registered panel")
        keys = [c["case"] for c in targets["targets"]]
        orders = {f"h{i}": list(schedule(ref["control_keys"], 3, f"h{i}"))
                           + list(schedule(keys, 3, f"h{i}")) for i in range(5)}
        orders["gce"] = list(schedule(keys, 7, "gce"))
        manifest = dict(orders=orders, control_panel_sha256=digest(root / "controls/panel.json"),
                        controls=ref["control_keys"], targets=targets["targets"])
        save(root / "panel.json", manifest)
        with archive.open("wb") as out, gzip.GzipFile(fileobj=out, filename="", mode="wb", mtime=0) as gz:
            with tarfile.open(mode="w", fileobj=gz) as tar:
                for path in sorted(root.rglob("*")):
                    if path.is_file():
                        entry = tarfile.TarInfo(str(path.relative_to(root)))
                        entry.size = path.stat().st_size
                        with path.open("rb") as content:
                            tar.addfile(entry, content)
        ref_identity = json.loads((STUDIES / "cloud-run-global-probes/evidence/gce/identity.json").read_bytes())
        save(registration, dict(**manifest, control_cases=control_panel["cases"], image=ref["image"],
                                payload_sha256=digest(archive), panel_sha256=digest(root / "panel.json"),
                                guest_sha256=digest(root / "guest.py"), native_guest_sha256=digest(root / "native_guest.py"),
                                managed_guest_sha256=digest(root / "managed_guest.py"),
                                runtime_bundle_sha256=ref["runtime_bundle_sha256"],
                                runtime_sha256=ref_identity["runtime_sha256"], runtime_versions=ref_identity["runtime_versions"],
                                boot_reference_journal_sha256=json.loads((STUDIES / "cloud-run-global-probes/evidence/gce/cloud.json").read_bytes())["journal_sha256"],
                                workers=5, cloud_repeats=3, gce_repeats=7, primary_rank=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("controls_archive", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("registration", type=Path)
    args = parser.parse_args()
    build(args.controls_archive, args.archive, args.registration)
