"""Build one offline artifact per source and reproduce the 100 byte-identical execute requests."""

import argparse
import base64
import gzip
import hashlib
import io
import json
import os
import re
import subprocess
import tarfile
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAMES = {"CPP20": ("Main.cpp", "Main"), "RUST2024": ("Main.rs", "Main"),
         "ERLANG": ("sol.erl", "sol:main"), "JAVA21": ("Main.java", "Main"),
         "PYPY3": ("Main.py", "Main.py"), "JAVASCRIPT": ("Main.js", "Main.js")}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def pretty(value):
    return (json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def compile_program(language, data, folder, erlang_root):
    source, entry = NAMES[language]
    (folder / source).write_bytes(data)
    if language in {"PYPY3", "JAVASCRIPT"}:
        return {source: data}
    env = dict(os.environ, SOURCE_DATE_EPOCH="0")
    if language == "JAVA21":
        args = ["javac", "--release", "17", "-g:none", source]
    elif language == "ERLANG":
        if erlang_root is None:
            args = ["erlc", "+deterministic", source]
        else:
            binary, = erlang_root.glob("erts-*/bin/erlexec")
            env.update(ROOTDIR=str(erlang_root), BINDIR=str(binary.parent), EMU="beam", PROGNAME="erl")
            args = [str(binary), "+S", "1:1", "+SDio", "1", "-noshell", "-eval",
                    'case compile:file("sol.erl",[deterministic,report]) of {ok,sol}->halt(0); _->halt(1) end.']
    elif language == "CPP20":
        args = ["g++", "-std=c++20", "-O2", "-static", "-s", "-march=x86-64-v2", "-Wl,--build-id=none", source, "-o", entry]
    elif language == "RUST2024":
        args = ["rustc", "--edition=2024", "-O", "--cfg", "ONLINE_JUDGE", "--crate-name", "main", "-C", "target-cpu=x86-64-v2",
                "-C", "target-feature=+crt-static", "-C", "strip=symbols", "-C", "link-arg=-Wl,--build-id=none", source, "-o", entry]
    else:
        raise ValueError(language)
    subprocess.run(args, check=True, cwd=folder, env=env)
    if language == "JAVA21":
        names = sorted(f.name for f in folder.glob("*.class"))
        if "Main.class" not in names:
            raise ValueError("missing Main.class")
    else:
        names = ["sol.beam" if language == "ERLANG" else entry]
    return {name: (folder / name).read_bytes() for name in names}


def build_archive(export, archive, erlang_root=None):
    rows = json.loads((export / "manifest.json").read_bytes())["cases"]
    files = {}
    for row in rows:
        sha = row["source_sha256"]
        if sha in files:
            continue
        data = (export / row["source"]).read_bytes()
        if digest(data) != sha:
            raise ValueError("wrong source")
        with tempfile.TemporaryDirectory() as tmp:
            files[sha] = compile_program(row["language"], data, Path(tmp), erlang_root)
    with archive.open("xb") as out, gzip.GzipFile(filename="", fileobj=out, mode="wb", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w") as tar:
            for sha, artifacts in sorted(files.items()):
                for name, data in sorted(artifacts.items()):
                    info = tarfile.TarInfo(f"{sha}/{name}")
                    info.size = len(data)
                    tar.addfile(info, io.BytesIO(data))


def read_artifacts(archive):
    groups = {}
    with tarfile.open(archive) as tar:
        for member in tar:
            if not member.isfile() or not re.fullmatch(r"[0-9a-f]{64}/[a-zA-Z0-9.$_-]+", member.name):
                raise ValueError("invalid artifact entry")
            group, name = member.name.split("/")
            files = groups.setdefault(group, {})
            if name in files:
                raise ValueError("duplicate artifact")
            files[name] = tar.extractfile(member).read()
    return groups


def materialize(export, archive, output):
    rows = json.loads((export / "manifest.json").read_bytes())["cases"]
    if (len(rows) != 100 or len({r["case_id"] for r in rows}) != 100 or len({r["stdin_sha256"] for r in rows}) != 100
            or list(sorted(Counter(r["problem"] for r in rows).values())) != [5] * 20):
        raise ValueError("expected 100 distinct inputs across 20 problems")
    groups = read_artifacts(archive)
    if set(groups) != {r["source_sha256"] for r in rows}:
        raise ValueError("different source set")
    output.mkdir(parents=True, exist_ok=False)
    cases = []
    # A fixed content-independent permutation interleaves problems and input sizes on both platforms.
    for r in sorted(rows, key=lambda r: digest(("global-clock-hundred-order-1/" + r["case_id"]).encode())):
        data = {}
        for key in ("source", "stdin", "stdout"):
            data[key] = (export / r[key]).read_bytes()
            if digest(data[key]) != r[key + "_sha256"]:
                raise ValueError("different " + key)
        name = r["case_id"]
        if not re.fullmatch(r"[a-z0-9-]+", name):
            raise ValueError("invalid case ID")
        lang = r["language"]
        files = groups[r["source_sha256"]]
        entry = NAMES[lang][1]
        body = dict(lang=lang, problem_id="component-live-" + name, entry_point=entry, stdin=data["stdin"].decode(),
                    binaries=[dict(name=n, data_b64=base64.b64encode(b).decode()) for n, b in sorted(files.items())],
                    emit_logs=True, capture_limits=dict(stdout_bytes=2 << 20), expected_stdout=data["stdout"].decode(),
                    limits=dict(time_ms=12000, memory_mb=1536, wall_time_ms=30000, output_bytes=2 << 20))
        wire = encode(body)
        if len(wire) >= 30 << 20 or len(data["stdout"]) > 2 << 20:
            raise ValueError("request does not fit transport budgets")
        (output / (name + ".json.gz")).write_bytes(gzip.compress(wire, compresslevel=6, mtime=0))
        cases.append(dict(case_id=name, problem=r["problem"], variant=r["variant"], language=lang, entry_point=entry,
                          source_sha256=r["source_sha256"], request_sha256=digest(wire), input_sha256=r["stdin_sha256"],
                          expected_sha256=r["stdout_sha256"], artifact_digests={n: digest(b) for n, b in sorted(files.items())}))
    (output / "manifest.json").write_bytes(pretty(dict(cases=cases)))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("export", type=Path)
    ap.add_argument("archive", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--compile", action="store_true", help="first rebuild the artifact archive using local toolchains")
    ap.add_argument("--erlang-root", type=Path)
    args = ap.parse_args()
    if args.compile:
        build_archive(args.export, args.archive, args.erlang_root)
    materialize(args.export, args.archive, args.output)
