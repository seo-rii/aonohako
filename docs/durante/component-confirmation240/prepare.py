"""Bind the expanded Durante corpus to exact ordinary Aonohako HTTP requests."""

import argparse
import base64
from collections import Counter
import gzip
import importlib.util
import json
from pathlib import Path
import re
import tempfile

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parent / "component-confirmation100-blind"
spec = importlib.util.spec_from_file_location("archived_confirmation_packet", ARCHIVE / "packet.py")
packet = importlib.util.module_from_spec(spec)
spec.loader.exec_module(packet)

CASE_COUNT = 240
LANGUAGE_COUNTS = dict.fromkeys(packet.ENTRY, 40)
SOLVER_COUNT = 22
ORDER = "expanded-confirmation240-order-v1"
GCE_ORDER = "expanded-confirmation-ordinary-cpu1-v1"
WATCHDOG_MS = 20000
OUTPUT_BYTES = 2 << 20
GCE_REPEATS = 7
ABSOLUTE_NS = 10_000_000
RELATIVE_GATE = (3, 10)


def reference_schedule(names):
    if len(names) != CASE_COUNT or len(set(names)) != CASE_COUNT:
        raise ValueError("expected 240 unique case identifiers for the reference schedule")
    for rep in range(1, GCE_REPEATS + 1):
        yield from ((rep, name) for name in sorted(names,
                    key=lambda n: packet.digest(f"{GCE_ORDER}/{rep}/{n}".encode())))


def case_rows(path, input_field):
    doc = json.loads(path.read_bytes())
    rows = doc["cases"]
    names = [row["case_id"] for row in rows]
    if (len(rows) != CASE_COUNT or len(set(names)) != CASE_COUNT
            or any(not re.fullmatch(r"[a-z0-9-]+", name) for name in names)):
        raise ValueError("expected 240 distinct, safe case identifiers")
    if (len({row[input_field] for row in rows}) != CASE_COUNT
            or Counter(row["language"] for row in rows) != LANGUAGE_COUNTS
            or len({row["source_sha256"] for row in rows}) != SOLVER_COUNT):
        raise ValueError("expected unique inputs, 40 cases per runtime and 22 sources")
    return rows


def materialize(export, artifact_path, build_path, destination):
    corpus = export / "manifest.json"
    rows = case_rows(corpus, "stdin_sha256")
    build = json.loads(build_path.read_bytes())
    if packet.digest(artifact_path.read_bytes()) != build["artifact_archive_sha256"]:
        raise ValueError("artifact archive differs from its build receipt")
    groups = packet.read_artifacts(artifact_path)
    digests = {source: {name: packet.digest(raw) for name, raw in files.items()} for source, files in groups.items()}
    if {row["source_sha256"] for row in rows} != set(groups) or digests != {
        source: build_source["artifact_sha256"] for source, build_source in build["sources"].items()
    }:
        raise ValueError("archive lacks exact build provenance for one or more required sources")
    limits = dict(time_ms=WATCHDOG_MS, memory_mb=1536, wall_time_ms=60000, output_bytes=OUTPUT_BYTES)

    cases = []
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        folder = Path(temp)
        for row in sorted(rows, key=lambda r: packet.digest(f"{ORDER}/{r['case_id']}".encode())):
            name, language, source = (row[k] for k in ("case_id", "language", "source_sha256"))
            data = (export / (name + ".in")).read_bytes()
            expected = (export / (name + ".out")).read_bytes()
            if (packet.digest(data) != row["stdin_sha256"]
                    or packet.digest(expected) != row["stdout_sha256"]):
                raise ValueError(f"{name} input or output does not match the frozen corpus")
            files = groups[source]
            entry = packet.ENTRY[language]
            body = dict(lang=language, problem_id="component-live-" + name, entry_point=entry,
                        stdin=data.decode(),
                        binaries=[dict(name=k, data_b64=base64.b64encode(v).decode()) for k, v in sorted(files.items())],
                        emit_logs=True, capture_limits=dict(stdout_bytes=OUTPUT_BYTES),
                        expected_stdout=expected.decode(), limits=limits)
            wire = json.dumps(body, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
            if len(wire) >= 30 << 20 or len(expected) > OUTPUT_BYTES:
                raise ValueError(f"{name} exceeds the ordinary HTTP or stdout capture limit")
            (folder / (name + ".json.gz")).write_bytes(gzip.compress(wire, compresslevel=6, mtime=0))
            cases.append(dict(case_id=name, problem=row["problem"], variant=row["variant"], language=language,
                              entry_point=entry, source_sha256=source, request_sha256=packet.digest(wire),
                              input_sha256=row["stdin_sha256"], expected_sha256=row["stdout_sha256"],
                              artifact_digests=digests[source]))
        manifest = packet.pretty(dict(cases=cases))
        (folder / "manifest.json").write_bytes(manifest)
        names = [row["case_id"] for row in cases]
        schedule = "".join(f"{rep}/{name}\n" for rep, name in reference_schedule(names))
        (folder / "plan.json").write_bytes(packet.pretty(dict(
            corpus_manifest_sha256=packet.digest(corpus.read_bytes()),
            artifact_archive_sha256=build["artifact_archive_sha256"],
            artifact_build_receipt_sha256=packet.digest(build_path.read_bytes()),
            request_manifest_sha256=packet.digest(manifest),
            case_order=names, cloud_execute_per_case=15, gce_repeats=GCE_REPEATS, gce_order=GCE_ORDER,
            gce_schedule_sha256=packet.digest(schedule.encode()),
            acceptance=dict(absolute_ns=ABSOLUTE_NS, relative=RELATIVE_GATE, combination="or"),
        )))
        destination.mkdir(exist_ok=False)
        folder.rename(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--artifacts", type=Path, default=ARCHIVE / "artifacts.tar.gz")
    parser.add_argument("--build", type=Path, default=ARCHIVE / "build.json")
    args = parser.parse_args()
    materialize(args.export, args.artifacts, args.build, args.destination)
