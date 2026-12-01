"""Recheck each enrolled answer and reaggregate the original v13 process journals."""
import argparse
from collections import Counter
import json
from pathlib import Path
import tarfile
import tempfile

from observe import HERE, MANAGED, CPUID, COLLECTOR_SHA256, VENDOR_COMMIT, collector, compact, digest


def replay(collector_path, enrollment):
    package = "vendor" if enrollment.startswith("vendor-") else "sealed"
    check = collector(collector_path, package)
    result = json.loads((HERE / enrollment / "results.json").read_bytes())
    if result["hostname"] != ("beam-study" if enrollment.endswith("short") else "beam-study.invalid"):
        raise ValueError("unexpected host mode")
    previous = json.loads((MANAGED / "durante-observations.json").read_bytes())
    source_commit = previous["upstream_commit"] if package == "sealed" else VENDOR_COMMIT
    if result["collector_sha256"] != COLLECTOR_SHA256[package] or result["source_commit"] != source_commit:
        raise ValueError("collector or package provenance differs")
    keys = ["panel_sha256", "payload_sha256"]
    if package == "sealed":
        keys.extend(("client_sha256", "drrun_sha256", "dynamorio_sha256"))
    for key in keys:
        if previous[key] != result[key]:
            raise ValueError("changed package or workload: " + key)
    cases = {r["case"]: r for r in json.loads((MANAGED / "registration.json").read_bytes())["cases"]
             if r["language"] == "beam"}
    expected = {(flavor, case, mode) for flavor in ("jit", "emu") for case in cases for mode in ("native", "metered")}
    seen = set()
    stats = Counter()
    total = Counter()
    archive = HERE / enrollment / "journals.tar.gz"
    if len(cases) != 15 or digest(archive) != result["archive_sha256"]:
        raise ValueError("missing registered cases or changed archive")
    with tempfile.TemporaryDirectory() as tmp, tarfile.open(archive) as tar:
        root = Path(tmp)
        for m in tar:
            path = Path(m.name)
            if path.is_absolute() or ".." in path.parts or not m.isfile():
                raise ValueError("unexpected archive member")
            dest = root / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as out:
                out.write(tar.extractfile(m).read())
        for r in result["records"]:
            key = r["flavor"], r["case"], r["variant"]
            if key not in expected or key in seen or r["name"] != "-".join(key):
                raise ValueError("unexpected record")
            seen.add(key)
            registered = cases[r["case"]]
            workdir = root / r["name"]
            if (digest(workdir / "stdout") != r["stdout_sha256"] or r["expected_sha256"] != registered["stdout_sha256"]
                    or r["input_sha256"] != registered["input_sha256"] or r["program_sha256"] != registered["program_sha256"]):
                raise ValueError("different submission, input or output")
            success = not r["watchdog"] and r["returncode"] == 0 and r["stdout_sha256"] == r["expected_sha256"]
            if r["variant"] == "metered":
                checked = compact(check.collect(workdir / "journal", r["root_pid"]))
                if checked != r["accounting"]:
                    raise ValueError("collector disagrees on " + r["name"])
                success &= (checked["valid"] and checked["complete"] and checked["cpuid_profile"] == CPUID
                            and checked["instructions"] > 0)
            elif r["accounting"] is not None:
                raise ValueError("unexpected native counter")
            total[r["flavor"], r["variant"]] += 1
            stats[r["flavor"], r["variant"]] += bool(success)
        if seen != expected:
            raise ValueError("missing observations")
    return {f"{key[0]}-{key[1]}": {"passed": stats[key], "total": count} for key, count in sorted(total.items())}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--collector", type=Path, required=True)
    cli.add_argument("--package", choices=("sealed", "vendor"), default="sealed")
    args = cli.parse_args()
    enrollments = ("short", "qualified-a", "qualified-b") if args.package == "sealed" else ("vendor-short", "vendor-qualified")
    print(json.dumps({e: replay(args.collector, e) for e in enrollments}, indent=2))
