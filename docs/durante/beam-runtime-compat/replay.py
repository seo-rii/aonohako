"""Recheck each enrolled answer and reaggregate the original process journals using the matching official collector."""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median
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
    provenance = json.loads((HERE / "build-provenance.json").read_bytes())
    if (result["flavors"]["jit"]["executable_sha256"] != provenance["packaged_emulator_sha256"]
            or result["flavors"]["emu"]["executable_sha256"] != provenance["interpreter_sha256"]):
        raise ValueError("emulator executable changed")
    if package == "vendor":
        binaries = provenance["vendor_artifacts"]
        for key, path in (("client_sha256", "lib/libdurante.so"), ("drrun_sha256", "dynamorio/bin64/drrun"),
                          ("dynamorio_sha256", "dynamorio/lib64/release/libdynamorio.so")):
            if result[key] != binaries[path]:
                raise ValueError("changed vendor " + path)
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


def replay_native_cost(data):
    enrolled = json.loads((MANAGED / "registration.json").read_bytes())
    reference = json.loads((HERE / "qualified-a/results.json").read_bytes())
    cases = {row["case"]: row for row in enrolled["cases"] if row["language"] == "beam"}
    if (data["panel_sha256"] != enrolled["panel_sha256"] or data["flavors"] != reference["flavors"]
            or data["cpu_model"] != reference["cpu_model"]
            or data["hostname"] != reference["hostname"] or len(data["affinity"]) != 1
            or set(data["cases"]) != set(cases)):
        raise ValueError("different native controls")
    samples = {}
    for row in data["rows"]:
        key = row["case"], row["flavor"], row["rep"]
        if key in samples or row["case"] not in cases or row["stdout_sha256"] != cases[row["case"]]["stdout_sha256"]:
            raise ValueError("duplicate execution or different native output")
        if any(type(row[k]) is not int or row[k] < 0 for k in ("user_us", "system_us")):
            raise ValueError("invalid native CPU time")
        samples[key] = row["user_us"] + row["system_us"]
    expected = {(c, f, rep) for c in cases for f in ("emu", "jit") for rep in range(7)}
    if set(samples) != expected or any(x == 0 for x in samples.values()):
        raise ValueError("incomplete native schedule")
    for case, summary in data["cases"].items():
        times = {f: median(samples[case, f, n] for n in range(7)) for f in ("jit", "emu")}
        if summary != dict(median_us=times, emu_over_jit=times["emu"]/times["jit"]):
            raise ValueError("different native medians")
    return len(samples)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--collector", type=Path, required=True)
    cli.add_argument("--package", choices=("sealed", "vendor"), default="sealed")
    args = cli.parse_args()
    enrollments = ("short", "qualified-a", "qualified-b") if args.package == "sealed" else ("vendor-short", "vendor-qualified")
    result = {e: replay(args.collector, e) for e in enrollments}
    result["verified_native_cpu_runs"] = replay_native_cost(json.loads((HERE / "native-cost.json").read_bytes()))
    print(json.dumps(result, indent=2))
