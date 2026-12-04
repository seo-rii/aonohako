"""Create and verify exact Aonohako request packets for the new Durante suites."""

import argparse
import base64
from collections import Counter, defaultdict
import gzip
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import re
import tempfile


HERE = Path(__file__).resolve().parent
spec = spec_from_file_location("ordinary_packet", HERE.parent / "component-confirmation100-blind/packet.py")
packet = module_from_spec(spec)
spec.loader.exec_module(packet)

TARGETS = {"runtime-matrix": dict.fromkeys(packet.ENTRY, 15),
           "native-sensitivity": {"CPP20": 24, "RUST2024": 24}}
SOURCES_PER_LANGUAGE = {"runtime-matrix": 3, "native-sensitivity": 1}
ENTRY_ARTIFACT = dict(packet.ENTRY, JAVA21="Main.class", ERLANG="sol.beam")
OUTPUT_LIMIT = 2 << 20
WIRE_LIMIT = 30 << 20
LIMITS = dict(time_ms=20000, memory_mb=1536, wall_time_ms=60000, output_bytes=OUTPUT_LIMIT)
REPEATS = 7
EXECUTES = 15
GATE = dict(absolute_ns=10_000_000, relative=[3, 10], combination="or")
SHA = re.compile(r"[0-9a-f]{64}")
CASE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
ARTIFACT = re.compile(r"[A-Za-z0-9.$_-]+")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_json(path):
    return json.loads(path.read_bytes())


def source_groups(rows):
    groups = {}
    for row in rows:
        source = row["source_sha256"]
        descriptor = row["source"], row["language"]
        require(groups.setdefault(source, descriptor) == descriptor, "conflicting source for one digest")
    return groups


def validate_cohort(suite, rows, input_field):
    names = [row["case_id"] for row in rows]
    require(len(names) == len(set(names)) and all(
        CASE.fullmatch(name) and name.startswith(suite + "-") for name in names), "invalid or repeated case ID")
    require(Counter(row["language"] for row in rows) == TARGETS[suite], "incorrect runtime counts")
    require(len({row[input_field] for row in rows}) == len(names), "repeated input")
    for row in rows:
        require(all(isinstance(row[key], str) and SHA.fullmatch(row[key]) for key in
                    ("source_sha256", input_field)), "invalid source or input digest")
        require(type(row["variant"]) is int and row["variant"] > 0, "invalid positive variant")
    sources = defaultdict(list)
    for row in rows:
        sources[row["language"], row["source_sha256"]].append(row)
    for language, count in TARGETS[suite].items():
        groups = [group for (lang, _), group in sources.items() if lang == language]
        require(len(groups) == SOURCES_PER_LANGUAGE[suite], f"incorrect {language} source count")
        for group in groups:
            variants = {row["variant"] for row in group}
            require(len(group) == len(variants) == count // len(groups),
                    f"incomplete {language} source variants")


def input_cases(suite, manifest):
    rows = read_json(manifest)["cases"]
    validate_cohort(suite, rows, "stdin_sha256")
    source_groups(rows)
    require(all(isinstance(row["stdout_sha256"], str) and SHA.fullmatch(row["stdout_sha256"]) for row in rows),
            "invalid oracle digest")
    return rows


def reference_schedule(names, namespace):
    for rep in range(1, REPEATS + 1):
        for name in sorted(names, key=lambda value: packet.digest(f"{namespace}/{rep}/{value}".encode())):
            yield rep, name


def plan_data(suite, names, manifest):
    order = f"followup-{suite}-ordinary-cpu1-v1"
    schedule = "".join(f"{rep}/{name}\n" for rep, name in reference_schedule(names, order))
    return dict(suite=suite, request_manifest_sha256=packet.digest(manifest), case_order=names,
                cloud_execute_per_case=EXECUTES, gce_repeats=REPEATS, gce_order=order,
                gce_schedule_sha256=packet.digest(schedule.encode()), acceptance=GATE)


def wire_bytes(row, files, data, answer):
    name, language = row["case_id"], row["language"]
    require(ENTRY_ARTIFACT[language] in files, f"missing entry artifact for {name}")
    body = dict(lang=language, problem_id="component-followup-" + name, entry_point=packet.ENTRY[language],
                stdin=data.decode(), binaries=[dict(name=key, data_b64=base64.b64encode(raw).decode())
                                               for key, raw in sorted(files.items())],
                emit_logs=True, capture_limits=dict(stdout_bytes=OUTPUT_LIMIT),
                expected_stdout=answer.decode(), limits=LIMITS)
    wire = json.dumps(body, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    require(len(answer) <= OUTPUT_LIMIT and len(wire) < WIRE_LIMIT, f"transport limit for {name}")
    return wire


def build_packet(suite, export, archive_path, build_path, destination):
    manifest = export / "manifest.json"
    rows = input_cases(suite, manifest)
    build = read_json(build_path)
    manifest_digest = packet.digest(manifest.read_bytes())
    if "source_manifests" in build:
        require(build["source_manifests"].get(suite) == manifest_digest, "unbound exported source manifest")
    archive_digest = packet.digest(archive_path.read_bytes())
    require(archive_digest == build["artifact_archive_sha256"], "artifact archive digest mismatch")
    used = source_groups(rows)
    groups = packet.read_artifacts(archive_path)
    require(set(used) <= groups.keys() and groups.keys() == build["sources"].keys(),
            "missing artifact group or incomplete build receipt")
    hashes = {key: {name: packet.digest(raw) for name, raw in group.items()} for key, group in groups.items()}
    require(hashes == {key: data["artifact_sha256"] for key, data in build["sources"].items()},
            "artifact digest differs from build receipt")
    for key, (source, language) in used.items():
        receipt = build["sources"][key]
        require((source, language) == (receipt["source"], receipt["language"]), "artifact source or language mismatch")

    require(not destination.exists() and not destination.is_symlink(), "use a new output packet directory")
    with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
        output = Path(temporary) / "packet"
        output.mkdir()
        records = []
        order = f"followup-{suite}-cloud-order-v1"
        for row in sorted(rows, key=lambda r: packet.digest(f"{order}/{r['case_id']}".encode())):
            name = row["case_id"]
            data = (export / (name + ".in")).read_bytes()
            answer = (export / (name + ".out")).read_bytes()
            require((packet.digest(data), packet.digest(answer)) ==
                    (row["stdin_sha256"], row["stdout_sha256"]), f"registered input or oracle differs for {name}")
            wire = wire_bytes(row, groups[row["source_sha256"]], data, answer)
            (output / (name + ".json.gz")).write_bytes(gzip.compress(wire, compresslevel=6, mtime=0))
            record = {key: row[key] for key in ("case_id", "problem", "variant", "language", "source_sha256")}
            records.append(dict(record, entry_point=packet.ENTRY[row["language"]], request_sha256=packet.digest(wire),
                                input_sha256=row["stdin_sha256"], expected_sha256=row["stdout_sha256"],
                                artifact_digests=hashes[row["source_sha256"]]))
        raw_manifest = packet.pretty(dict(suite=suite, cases=records))
        (output / "manifest.json").write_bytes(raw_manifest)
        plan = plan_data(suite, [row["case_id"] for row in records], raw_manifest)
        plan.update(corpus_manifest_sha256=manifest_digest,
                    artifact_archive_sha256=archive_digest, artifact_build_receipt_sha256=packet.digest(build_path.read_bytes()))
        (output / "plan.json").write_bytes(packet.pretty(plan))
        output.rename(destination)


def packet_cases(directory):
    raw = (directory / "manifest.json").read_bytes()
    manifest = json.loads(raw)
    suite, rows = manifest["suite"], manifest["cases"]
    validate_cohort(suite, rows, "input_sha256")
    names = [row["case_id"] for row in rows]
    require(names == sorted(names, key=lambda name: packet.digest(f"followup-{suite}-cloud-order-v1/{name}".encode())),
            "unexpected Cloud case order")
    plan = read_json(directory / "plan.json")
    require(all(plan[key] == expected for key, expected in plan_data(suite, names, raw).items()),
            "packet binding or frozen acceptance plan mismatch")
    return plan, rows


def verify_packet(directory):
    plan, rows = packet_cases(directory)
    for row in rows:
        name = row["case_id"]
        with gzip.open(directory / (name + ".json.gz"), "rb") as stream:
            raw = stream.read(WIRE_LIMIT)
        require(len(raw) < WIRE_LIMIT and packet.digest(raw) == row["request_sha256"], f"wire digest for {name}")
        body = json.loads(raw)
        require(body["entry_point"] == row["entry_point"] == packet.ENTRY[row["language"]] and body["lang"] == row["language"],
                f"entry point for {name}")
        data, answer = body["stdin"].encode(), body["expected_stdout"].encode()
        require((packet.digest(data), packet.digest(answer)) == (row["input_sha256"], row["expected_sha256"]),
                f"input or oracle digest for {name}")
        files = {item["name"]: base64.b64decode(item["data_b64"], validate=True) for item in body["binaries"]}
        require(len(files) == len(body["binaries"]) and files and all(ARTIFACT.fullmatch(key) for key in files) and
                {key: packet.digest(data) for key, data in files.items()} == row["artifact_digests"], f"artifact set for {name}")
        require(raw == wire_bytes(row, files, data, answer), f"noncanonical request or limits for {name}")
    return plan["suite"], len(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    pack, verify = commands.add_parser("pack"), commands.add_parser("verify")
    pack.add_argument("suite", choices=TARGETS)
    for name in ("export", "archive_path", "build_path", "destination"):
        pack.add_argument(name, type=Path)
    verify.add_argument("directory", type=Path)
    options = vars(parser.parse_args())
    if options.pop("command") == "pack":
        build_packet(**options)
    else:
        suite, count = verify_packet(options["directory"])
        print(f"Verified {count} exact {suite} requests.")
