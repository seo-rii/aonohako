"""Stage the frozen collectors with local 240-case cardinality and order bindings."""

import argparse
from pathlib import Path

from prepare import ARCHIVE, CASE_COUNT, GCE_ORDER, LANGUAGE_COUNTS, packet


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"unexpected frozen collector source for {old!r}")
    return source.replace(old, new)


def stage(destination):
    archive = ARCHIVE / "acquisition"
    files = {}
    for source in sorted(archive.glob("*/*")):
        name = source.relative_to(archive).as_posix()
        code = source.read_text()
        if name == "cloud/run.py":
            code = replace_once(code, "len(rows)==100", f"len(rows)=={CASE_COUNT}")
            code = replace_once(code, 'sum(r["language"] in ("CPP20","RUST2024") for r in rows)==40',
                                f'all(sum(r["language"] == language for r in rows) == count '
                                f'for language, count in {LANGUAGE_COUNTS!r}.items())')
        if name in {"gce/contract.py", "gce/share_verify.py"}:
            code = code.replace("confirmation-ordinary-cpu1-v1", GCE_ORDER)
        if name == "gce/contract.py":
            code = replace_once(code, "== 100, \"expected 100 independent cases\"",
                                f'== {CASE_COUNT}, "expected {CASE_COUNT} independent cases"')
        if name == "gce/share_verify.py":
            code = replace_once(code, "count==100", f"count=={CASE_COUNT}")
        if source.suffix == ".py":
            compile(code, name, "exec")
        files[name] = code.encode()

    destination.mkdir(exist_ok=False)
    digests = {}
    for name, raw in files.items():
        out = destination / name
        out.parent.mkdir(exist_ok=True)
        out.write_bytes(raw)
        digests[name] = packet.digest(raw)
    (destination / "sha256.json").write_bytes(packet.pretty(digests))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    stage(parser.parse_args().destination)
