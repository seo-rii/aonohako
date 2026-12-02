"""Prepare immutable native compile and execute requests for the 32 registered submissions."""
import base64
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import tarfile


DURANTE_KIT = "7d8feac2a2d891d04d14ac5cfb0f5b81f548878f7c990ae0f25a066ec4d9dc5d"
AONO_SOURCE = "f64dbb899f90eab07fa1cd0922a95020b02d63be"
LANGUAGES = {"jvm": ("JAVA21", "Main.java", "Main"),
             "beam": ("ERLANG", "sol.erl", "sol:main"),
             "pypy": ("PYPY3", "Main.py", "Main.py"),
             "js": ("JAVASCRIPT", "Main.js", "Main.js")}


def digest(data):
    return sha256(data).hexdigest()


def unpack(archive, path):
    member = archive.getmember(path)
    if not member.isfile():
        raise ValueError(f"expected archive file {path}")
    return archive.extractfile(member).read()


def cases_for_panel(bundle, aonohako):
    if digest(bundle.read_bytes()) != DURANTE_KIT:
        raise ValueError("different registered Durante panel")
    cases = {}
    with tarfile.open(bundle) as archive:
        for manifest, root in (("panel.json", "targets"), ("dreaming/manifest.json", "dreaming"),
                               ("contest/manifest.json", "contest")):
            for row in json.loads(unpack(archive, manifest))["targets"]:
                key, runtime = row["case"], row["runtime"]
                language, filename, entry = LANGUAGES[runtime]
                runtime_file = dict(jvm="Main.java", beam="sol.erl", pypy="solve.py", js="solve.js")[runtime]
                if root == "targets":
                    if runtime == "beam":
                        runtime_file, filename, entry = "managed_panel.erl", "managed_panel.erl", "managed_panel:main"
                    path = f"{AONO_SOURCE}:docs/durante/managed-algorithms/{runtime_file}"
                    program = subprocess.check_output(["git", "-C", aonohako, "show", path])
                else:
                    if root == "dreaming" and runtime == "beam":
                        runtime_file, filename, entry = "dreaming.erl", "dreaming.erl", "dreaming:main"
                    source = row.get("source", "src/" + runtime_file)
                    program = unpack(archive, f"{root}/{source}")
                    if digest(program) != row["source_sha256"]:
                        raise ValueError(f"changed source for {key}")
                data = unpack(archive, f"{root}/{row['input']}")
                expected = unpack(archive, f"{root}/{row['expected']}")
                if digest(data) != row["input_sha256"] or digest(expected) != row["stdout_sha256"] or key in cases:
                    raise ValueError(f"changed or repeated input/answer for {key}")
                cases[key] = dict(program=program, input=data, expected=expected, language=language,
                                  source_name=filename, entry_point=entry)
    if len(cases) != 32:
        raise ValueError("expected 32 registered cases")
    return cases


def compile_request(case):
    source = dict(name=case["source_name"], data_b64=base64.b64encode(case["program"]).decode("ascii"))
    return dict(lang=case["language"], sources=[source], emit_logs=True)


def artifact_digests(case, artifacts):
    if not isinstance(artifacts, list) or not artifacts:
        raise ValueError("compile produced no artifacts")
    files = {}
    for item in artifacts:
        name = item.get("name")
        if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9.$_-]+", name) or name in files:
            raise ValueError("invalid or repeated compiled artifact name")
        raw = base64.b64decode(item["data_b64"], validate=True)
        files[name] = digest(raw)
    source = case["source_name"]
    expected = digest(case["program"])
    language = case["language"]
    if language == "PYPY3":
        valid = set(files) == {source, source + "c"} and files[source] == expected
    elif language == "JAVASCRIPT":
        valid = files == {source: expected}
    elif language == "ERLANG":
        valid = set(files) == {source.removesuffix(".erl") + ".beam"}
    else:
        valid = set(files) == {"Main.jar"} or ("Main.class" in files and all(n.endswith(".class") for n in files))
    if not valid:
        raise ValueError(f"unexpected {language} compile outputs {list(files)}")
    return files


def execute_request(name, case, artifacts, *, verdict="Accepted", limit_ms=6000):
    return dict(lang=case["language"], problem_id="component-live-" + name, entry_point=case["entry_point"],
                stdin=case["input"].decode(), binaries=artifacts, emit_logs=True,
                capture_limits=dict(stdout_bytes=2 << 20),
                expected_stdout="deliberately incorrect\n" if verdict == "Wrong Answer" else case["expected"].decode(),
                limits=dict(time_ms=limit_ms, memory_mb=1536, wall_time_ms=30000, output_bytes=2 << 20))


def fingerprint(body):
    return digest(json.dumps(body, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")).encode())


def case_manifest(cases):
    return {key: dict(language=case["language"], source_name=case["source_name"], entry_point=case["entry_point"],
                      program_sha256=digest(case["program"]), input_sha256=digest(case["input"]),
                      expected_sha256=digest(case["expected"]), compile_body_sha256=fingerprint(compile_request(case)))
            for key, case in sorted(cases.items())}


def write_packet(cases, output):
    import gzip
    import io

    with output.open("xb") as raw, gzip.GzipFile(fileobj=raw, filename="", mode="wb", mtime=0) as zipped:
        with tarfile.open(fileobj=zipped, mode="w") as archive:
            content = {digest(case[field]): case[field] for case in cases.values()
                       for field in ("program", "input", "expected")}
            for key, blob in sorted(content.items()):
                member = tarfile.TarInfo("content/" + key)
                member.size = len(blob)
                archive.addfile(member, io.BytesIO(blob))


def read_packet(root):
    registration = json.loads((root / "registration.json").read_bytes())
    bundle = root / "targets.tar.gz"
    if digest(bundle.read_bytes()) != registration["targets_sha256"]:
        raise ValueError("wrong sealed product workloads")
    cases = {}
    with tarfile.open(bundle) as archive:
        for key in registration["case_order"]:
            spec = registration["cases"][key]
            cases[key] = {field: spec[field] for field in ("language", "source_name", "entry_point")}
            for field in ("program", "input", "expected"):
                expected = spec[field + "_sha256"]
                value = unpack(archive, "content/" + expected)
                if digest(value) != expected:
                    raise ValueError(f"changed {key} {field}")
                cases[key][field] = value
    if len(cases) != 32 or case_manifest(cases) != registration["cases"]:
        raise ValueError("workload and registration differ")
    return cases
