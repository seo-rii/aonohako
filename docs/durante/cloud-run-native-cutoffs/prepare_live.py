"""Rebuild the 21 ordinary worker requests and a deterministic native-only service overlay."""
import argparse
from hashlib import sha256
import io
import json
from pathlib import Path
from guest import body_for
import tarfile

HERE = Path(__file__).resolve().parent

WORKER = "83ee9092c24a29ac73dc3b934e6bffd52e79a82a5e1153f833505ed6b7569437"
ARCHIVE = "0b0432158d9e4b795f9a3aeafd312626144625557d49fef36bb08b33f956f863"
COMMON = "8b3e4364efe664389291e4fda37dfc475b6e356290f134ead08762c924a8fbd4"
RADIX = {
    "radix": ("125067b56a1887b552e2bb043b90c2ff0fac4f58c78741766aa69aa1dfbf7217", "603431314\n"),
    "radix-ties": ("d944084057b48968881cde3caad43459f2acc819b78c68b65e3cf1a1a1abe657", "603726024\n"),
}


def digest(data):
    return sha256(data).hexdigest()


def render(data):
    return (json.dumps(data, sort_keys=True, indent=2) + "\n").encode()


def make(common, previous, output):
    manifest = (common / "panel.json").read_bytes()
    raw = previous.read_bytes()
    if digest(manifest) != COMMON or digest(raw) != ARCHIVE:
        raise ValueError("unexpected common panel or historical worker package")
    rows = {r["case"]:r for r in json.loads(manifest)["cases"]}
    files, cells = {}, []
    submissions = []
    for name in ("long-bundles", "dense-paths-heap", "broad-rmq-table", "historic-python3", "historic-pypy3"):
        r = rows[name]
        artifact = r["command"][-1]
        files[artifact] = (common / artifact).read_bytes()
        if digest(files[artifact]) != r["program_sha256"]:
            raise ValueError(f"unexpected submission {name}")
        submissions.append((name, r["language"], r["problem"], artifact, r["stdin"], r["expected_stdout"], r["expected_stdout"]))
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        files["bin/server"] = archive.extractfile("controller").read()
        if digest(files["bin/server"]) != WORKER:
            raise ValueError("unexpected qualified public server")
        for name,(expected, actual_output) in RADIX.items():
            artifact = "bin/" + name
            files[artifact] = archive.extractfile(artifact).read()
            if digest(files[artifact]) != expected:
                raise ValueError("unexpected inversion fixture")
            submissions.append((name, "CPP20", "inversions", artifact, "256 3072 4096 658417\n", RADIX["radix"][1], actual_output))
    files["guest.py"] = (HERE / "guest.py").read_bytes()
    for name,lang,problem,artifact,stdin,answer,actual in submissions:
        for ms in (1,80,2000):
            row = dict(case=f"{name}-{ms}", solver=name, language=lang, problem=problem, artifact=artifact, limit_ms=ms,
                       stdin=stdin,expected_stdout=answer,solver_stdout=actual,correct=actual==answer,
                       input_sha256=digest(stdin.encode()),stdout_sha256=digest(answer.encode()),program_sha256=digest(files[artifact]))
            row["body_sha256"] = digest(body_for(row, files[artifact]))
            cells.append(row)
    output.mkdir(parents=True, exist_ok=True)
    for name,data in files.items():
        target=output/name
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(data)
        if name.startswith("bin/"):
            target.chmod(0o755)
    panel=dict(worker_sha256=WORKER, files={k:digest(v) for k,v in files.items()}, cases=cells)
    (output/"panel.json").write_bytes(render(panel))
    return panel


if __name__ == "__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("common",type=Path)
    cli.add_argument("previous",type=Path)
    cli.add_argument("output",type=Path)
    cli.add_argument("--archive",type=Path)
    args=cli.parse_args()
    make(args.common,args.previous,args.output)
    if args.archive:
        # The common packer's guest source is corpus-specific. Archive this
        # panel's already-hashed guest alongside its files instead.
        import gzip
        panel=json.loads((args.output/"panel.json").read_bytes())
        with args.archive.open("wb") as out, gzip.GzipFile(fileobj=out,filename="",mode="wb",mtime=0) as gz, tarfile.open(fileobj=gz,mode="w") as ar:
            for name in sorted([*panel["files"],"panel.json"]):
                data=(args.output/name).read_bytes()
                info=tarfile.TarInfo(name)
                info.size=len(data)
                info.mode=0o755 if name.startswith("bin/") else 0o644
                ar.addfile(info,io.BytesIO(data))
