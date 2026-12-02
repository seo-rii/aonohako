"""Rebuild the test packet from a Durante checkout and its independent oracles."""
import argparse
import gzip
import io
import json
from pathlib import Path
import runpy
import subprocess
import tarfile
import tempfile

from packet import digest


CXX = ["g++", "-std=c++20", "-O2", "-static", "-s", "-march=x86-64-v2", "-Wl,--build-id=none"]
RUST = ["rustc", "--edition=2024", "-O", "--cfg", "ONLINE_JUDGE", "--crate-name", "main",
        "-C", "target-cpu=x86-64-v2", "-C", "target-feature=+crt-static", "-C", "strip=symbols",
        "-C", "link-arg=-Wl,--build-id=none"]
PROBLEMS = {"rice": "scattered_gaps", "money": "dense_scrambled"}
LANGUAGES = {"cpp": ("CPP20", "Main.cpp", CXX), "rust": ("RUST2024", "Main.rs", RUST)}


def build(checkout, revision, bundle):
    def original(path):
        return subprocess.check_output(["git", "-C", checkout, "show",
                                        revision + ":experiments/contest_accuracy/" + path])

    cases = {}
    blobs = {}
    previous = json.loads(original("plan.json"))
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        for problem, variant in PROBLEMS.items():
            generator = folder / (problem + ".py")
            generator.write_bytes(original(generator.name))
            given, expected = (v.encode() for v in runpy.run_path(str(generator))["make"](variant))
            historic, = [r for r in previous["cases"] if r["case_id"] == f"{problem}/{variant}"]
            if (digest(given), digest(expected)) != (historic["stdin_sha256"], historic["stdout_sha256"]):
                raise ValueError(f"oracle changed for {problem}")
            for family, (language, filename, compiler) in LANGUAGES.items():
                name = f"{family}-{problem}-{variant.replace('_', '-')}"
                source = original(problem + Path(filename).suffix)
                (folder / filename).write_bytes(source)
                subprocess.run([*compiler, filename, "-o", "Main"], cwd=folder, check=True)
                elf = (folder / "Main").read_bytes()
                if family == "cpp" and digest(elf) != historic["binary_sha256"]:
                    raise ValueError(f"{name} differs from the published C++ executable")
                run = subprocess.run([folder / "Main"], cwd=folder, input=given, capture_output=True, timeout=30, check=True)
                if run.stdout != expected:
                    raise ValueError(f"unexpected local answer for {name}")
                fields = dict(program=source, binary=elf, input=given, expected=expected)
                cases[name] = dict(language=language, entry_point="Main", source_name=filename,
                                   **{k + "_sha256": digest(value) for k, value in fields.items()})
                blobs.update((digest(value), value) for value in fields.values())
    with bundle.open("xb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as zipped:
        with tarfile.open(fileobj=zipped, mode="w") as archive:
            for key, content in sorted(blobs.items()):
                item = tarfile.TarInfo("content/" + key)
                item.size = len(content)
                archive.addfile(item, io.BytesIO(content))
    return cases


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("durante", type=Path)
    parser.add_argument("revision")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.durante, args.revision, args.output), indent=2, sort_keys=True))
