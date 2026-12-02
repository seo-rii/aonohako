"""Verify ordinary reference controls, the held-out case receipts, and every frozen price."""

import importlib.util
import json
import lzma
from hashlib import sha256
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path
from statistics import median

from price import REFERENCE_NS, RUNTIME, observed_boot, price

HERE = Path(__file__).resolve().parent
STUDIES = HERE.parent
FREEZE = "62d7928c3aeff30a8baf00062472f68526f6678a"
REGISTRATION_SHA = "1ecea7d65f942c831304301d2f686db37a589157b2a7b50c7fadc6c33304b949"


def load_study(name, path):
    spec = importlib.util.spec_from_file_location(name, STUDIES / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


common = load_study("shared_receipts", "component-corpus100/score.py")
memory = load_study("memory_observation", "component-corpus100-confirmation/price.py")
launch_price = common.price_function()


def check_reference(sha):
    path = STUDIES / "cloud-run-standard-clock/evidence/gce/trials.jsonl.gz"
    assert common.digest(path.read_bytes()) == sha
    controls = defaultdict(list)
    for row in common.lines(path):
        if row["policy"] == "default" and row["case"].endswith("-short"):
            assert row["returncode"] == 0 and row["cpu_ns"] > 0
            controls[row["case"]].append(row["cpu_ns"])
    assert len(controls) == 8 and all(len(v) == 7 for v in controls.values())
    for runtime, reference in REFERENCE_NS.items():
        times = [Fraction(median(controls[f"{runtime}-{task}-short"])) for task in ("walk", "rank")]
        assert median(times) == reference


def features(lang, slots, rates, probes):
    assert set(slots) == set(rates) == set(range(5))
    adjusted, memory_times, raw = [], [], []
    for slot, attempts in slots.items():
        assert len(attempts) == 3
        adjusted.append(median(launch_price(a, rates[slot], Counter())[0][1] for a in attempts))
        memory_times.append(median(memory.memory_observation(a) for a in attempts))
        raw.append(median(a["wait_target_ns"] for a in attempts))
    a2, a3 = sorted(adjusted)[1:3]
    runtime = RUNTIME[lang]
    boot = observed_boot(probes, runtime) if runtime is not None else None
    return sorted(raw)[1], a2, a3, sorted(memory_times)[1], lang, boot


def check_journal_encodings():
    evidence = HERE / "evidence"
    files = common.read(evidence / "journal-encodings.json")
    assert set(files) == {"cloud/http.jsonl.xz", "gce/raw-sse.jsonl.xz", "gce/trials.jsonl.xz"}
    for name, record in files.items():
        raw = sha256()
        with lzma.open(evidence / name, "rb") as journal:
            for chunk in iter(lambda: journal.read(1 << 20), b""):
                raw.update(chunk)
        assert raw.hexdigest() == record["uncompressed_sha256"]
    collector = common.read(evidence / "cloud/audit.json")
    reference = common.read(evidence / "gce/audit.json")["receipts_sha256"]
    assert collector["journal_sha256"] == files["cloud/http.jsonl.xz"]["uncompressed_sha256"]
    assert reference["trials.jsonl"] == files["gce/trials.jsonl.xz"]["uncompressed_sha256"]
    assert reference["raw-sse.jsonl.gz"] == files["gce/raw-sse.jsonl.xz"]["input_gzip_sha256"]


def replay():
    check_journal_encodings()
    reg = common.read(HERE / "registration.json")
    for name, sha in reg["source_sha256"].items():
        assert common.digest((HERE / name).read_bytes()) == sha
    check_reference(reg["ordinary_probe_reference_sha256"])
    assert reg["primary_price"]["reference_boot_ns"] == REFERENCE_NS
    names = ("component-corpus100", "component-corpus100-validation", "component-corpus100-confirmation", HERE.name)
    cases = [common.read(STUDIES / n / "request-manifest.json")["cases"] for n in names]
    assert len({r["input_sha256"] for rows in cases for r in rows}) == 400
    for group in zip(*cases, strict=True):
        for key in ("case_id", "source_sha256", "artifact_digests", "entry_point", "language"):
            assert all(r[key] == group[0][key] for r in group)
    return common.replay(root=HERE, freeze=FREEZE, registration_sha=REGISTRATION_SHA,
                         case_price=lambda c, slots, rates, probes: price(*features(c["language"], slots, rates, probes)))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("replay requires standard Python assertions")
    print(json.dumps(replay(), indent=2, sort_keys=True, allow_nan=False))
