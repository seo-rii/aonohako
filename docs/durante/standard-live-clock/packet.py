"""Prepare the same compile and execute bodies for both Cloud and pinned GCE."""
import base64
from hashlib import sha256
import json
from pathlib import Path
import tarfile

PANEL = '39cb9a4969e71f5d783ba4b5e05b71c02d8b65d5f5b36c6f6dd9048e4e4a38ef'
# Delimit the machine-readable record in stderr while retaining the ordinary
# deterministic stdout checker. Hash only the selected interpreter binary.
PROBE = b"""import ctypes, gc, hashlib, json, os, sys
from pathlib import Path
exe = Path(sys.executable).resolve()
info = dict(executable_sha256=hashlib.sha256(exe.read_bytes()).hexdigest(), version=sys.version,
    executable=str(exe), flags=str(sys.flags), nursery_bytes=gc.get_stats()._s.nursery_size,
    nursery_env=os.environ.get("PYPY_GC_NURSERY"), thp_disabled=ctypes.CDLL(None).prctl(42,0,0,0,0))
print("AONO_STANDARD_ID=" + json.dumps(info,sort_keys=True), file=sys.stderr, flush=True)
print(42)
"""


def sealed(path):
    if sha256(path.read_bytes()).hexdigest() != PANEL:
        raise ValueError('different guest source panel')
    result = {}
    with tarfile.open(path) as archive:
        original = json.load(archive.extractfile('panel.json'))['targets']
        dreaming = json.load(archive.extractfile('dreaming/manifest.json'))['targets']
        for group, root, name in [(original,'targets/','pypy-subset-sum-extended'),(dreaming,'dreaming/','pypy-dreaming-long-path')]:
            case, = (r for r in group if r['case']==name)
            pieces={}
            for field,digest in [('program','program_sha256'),('input','input_sha256'),('expected','stdout_sha256')]:
                data=archive.extractfile(root+case[field]).read()
                if sha256(data).hexdigest()!=case[digest]:
                    raise ValueError(name+' '+field+' differs')
                pieces[field]=data
            result[name]=pieces
    result['diagnostic']={'program':PROBE,'input':b'','expected':b'42\n'}
    return result


def compile_request(case):
    return dict(lang='PYPY3',sources=[dict(name='Main.py',data_b64=base64.b64encode(case['program']).decode())],emit_logs=True)


def execute_request(name, case, artifacts, *, verdict='Accepted', limit_ms=5000):
    return dict(lang='PYPY3',problem_id='standard-live-'+name,entry_point='Main.py',stdin=case['input'].decode(),
                expected_stdout=(case['expected'].decode() if verdict!='Wrong Answer' else 'deliberately incorrect\n'),
                binaries=artifacts,emit_logs=True,limits=dict(time_ms=limit_ms,memory_mb=1536,wall_time_ms=30000))


def artifact_digests(case, artifacts):
    files = {a["name"]: sha256(base64.b64decode(a["data_b64"], validate=True)).hexdigest() for a in artifacts}
    expected = sha256(case["program"]).hexdigest()
    if len(artifacts) != 2 or set(files) != {"Main.py", "Main.pyc"} or files["Main.py"] != expected:
        raise ValueError("compile did not return the unchanged source and its compiled bytecode")
    return files


def fingerprint(body):
    return sha256(json.dumps(body,ensure_ascii=False,allow_nan=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def bundle(source, output):
    import gzip
    import io
    cases = sealed(source)
    with output.open("xb") as out, gzip.GzipFile(filename="", fileobj=out, mode="wb", mtime=0) as zipped:
        with tarfile.open(fileobj=zipped, mode="w") as archive:
            for case, parts in cases.items():
                for name, data in parts.items():
                    member = tarfile.TarInfo(case + "/" + name)
                    member.size = len(data)
                    archive.addfile(member, io.BytesIO(data))


def read_packet(root):
    reg = json.loads((root / "registration.json").read_bytes())
    path = root / "targets.tar.gz"
    if sha256(path.read_bytes()).hexdigest() != reg["targets_sha256"]:
        raise ValueError("different target bundle")
    result = {}
    with tarfile.open(path) as archive:
        for key, spec in reg["cases"].items():
            fields = {name: archive.extractfile(key + "/" + name).read() for name in ("program", "input", "expected")}
            if any(sha256(data).hexdigest() != spec[name + "_sha256"] for name, data in fields.items()):
                raise ValueError("wrong frozen content for " + key)
            if fingerprint(compile_request(fields)) != spec["compile_body_sha256"]:
                raise ValueError("different compile request")
            result[key] = fields
    return result
