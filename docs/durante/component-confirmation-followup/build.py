"""Build the follow-up solvers locally and bind their exact Aonohako artifacts."""

import argparse
import gzip
from io import BytesIO
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

from plan import TARGETS, input_cases, packet, require, source_groups


SOURCE_NAMES = {"CPP20": "Main.cpp", "RUST2024": "Main.rs", "JAVA21": "Main.java", "ERLANG": "sol.erl",
                "PYPY3": "Main.py", "JAVASCRIPT": "Main.js"}
RECIPES = {
    "CPP20": ("cxx", ("-std=c++20", "-O2", "-static", "Main.cpp", "-o", "Main"), ("--version",)),
    "RUST2024": ("rustc", ("--edition=2024", "-C", "opt-level=3", "-C", "target-feature=+crt-static",
                           "Main.rs", "-o", "Main"), ("--version", "--verbose")),
    "JAVA21": ("javac", ("--release", "21", "-encoding", "UTF-8", "-d", ".", "Main.java"), ("-version",)),
    "ERLANG": ("erlc", ("-o", ".", "sol.erl"), None),
}


def compiler_tools(languages, executables):
    result = {}
    for language in sorted(languages & RECIPES.keys()):
        tool, flags, version_args = RECIPES[language]
        executable = shutil.which(executables[tool])
        require(executable is not None, f"missing {tool} for {language}")
        launcher = Path(executable).absolute()
        record = dict(launcher=str(launcher), launcher_sha256=packet.digest(launcher.read_bytes()), arguments=list(flags))
        if version_args:
            info = subprocess.run([str(launcher), *version_args], check=True, capture_output=True, text=True, timeout=20)
            record["version"] = (info.stdout + info.stderr).strip()
        result[language] = launcher, flags, record
    return result


def compile_one(work, language, data, tools):
    name = SOURCE_NAMES[language]
    if language not in RECIPES:
        return {name: data}, {"method": "byte-for-byte source copy"}
    executable, flags, record = tools[language]
    (work / name).write_bytes(data)
    subprocess.run([str(executable), *flags], cwd=work, check=True, timeout=180)
    if language == "JAVA21":
        files = sorted(work.glob("*.class"))
        require((work / "Main.class") in files, "Java compiler did not produce Main.class")
    elif language == "ERLANG":
        files = [work / "sol.beam"]
    else:
        files = [work / "Main"]
    return {path.name: path.read_bytes() for path in files}, record


def add_files(archive, key, files):
    for name, data in sorted(files.items()):
        info = tarfile.TarInfo(f"{key}/{name}")
        info.size = len(data)
        info.mode = 0o755 if name == "Main" else 0o644
        archive.addfile(info, BytesIO(data))


def build(args):
    require(not args.destination.exists() and not args.destination.is_symlink(), "use a new build directory")
    source_root = args.source_root.resolve()
    registries = {}
    rows = []
    for suite, manifest in args.manifest:
        require(suite in TARGETS and suite not in registries, f"invalid or repeated suite {suite}")
        path = Path(manifest)
        rows.extend(input_cases(suite, path))
        registries[suite] = packet.digest(path.read_bytes())
    groups = source_groups(rows)
    tools = compiler_tools({language for _, language in groups.values()}, vars(args))
    with tempfile.TemporaryDirectory(dir=args.destination.parent) as temporary:
        stage = Path(temporary) / "build"
        stage.mkdir()
        bundle = stage / "artifacts.tar.gz"
        records = {}
        with bundle.open("xb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode="w|") as archive:
                for key, (source, language) in sorted(groups.items()):
                    path = (source_root / source).resolve()
                    require(not Path(source).is_absolute() and path.is_relative_to(source_root), "source outside checkout")
                    data = path.read_bytes()
                    require(packet.digest(data) == key, f"source digest differs for {source}")
                    with tempfile.TemporaryDirectory(dir=temporary) as scratch:
                        files, fixture = compile_one(Path(scratch), language, data, tools)
                        add_files(archive, key, files)
                    records[key] = dict(source=source, language=language, build=fixture,
                                        artifact_sha256={name: packet.digest(raw) for name, raw in files.items()})
        (stage / "build.json").write_bytes(packet.pretty(dict(
            artifact_archive_sha256=packet.digest(bundle.read_bytes()), source_manifests=registries, sources=records)))
        stage.rename(args.destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_root", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--manifest", nargs=2, action="append", required=True, metavar=("SUITE", "PATH"))
    for name, executable in (("cxx", "g++"), ("rustc", "rustc"), ("javac", "javac"), ("erlc", "erlc")):
        parser.add_argument(f"--{name}", default=executable)
    build(parser.parse_args())
