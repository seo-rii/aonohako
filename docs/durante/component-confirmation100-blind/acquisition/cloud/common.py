from pathlib import Path
from hashlib import sha256
import base64, gzip, json, re

S = Path(__file__).resolve().parent
D = Path((S/"logdir").read_text().strip())
DATA = Path((S/"packetdir").read_text().strip())
COMMON_MS = 10_000
WATCHDOG_MS = 20_000
WALL_MS = 60_000
SDK = (S/"sdk-commit").read_text().strip()
IMAGE = "asia.gcr.io/hancomac/aonohako-jungol@sha256:4300ef9276d94a8fd549e8720c6e47f950829dd8c661bd5a6c51082de3a57f77"
BOOT = S/"boot-source.py"
COLLECT = S/"provisioner.py"
PANEL = S/"panel.tar.gz"
RUNTIME = S/"runtime.tar.gz"
ASSETS = {"panel":"124d0e4488b6f0757b558d661b8378b8c361b3c9bedee82eff512bb5132aacb6","runtime":"42fd43f4f2370c208ef4d664401b8ba763b1f166a091b7b38c7b0e2c2ac68873","server":"5f6119ea2b6999e29c02c8ccaf0ad956b41436ab63d35100693027ab9190a5b7"}
BOOT_SHA="f643b7f75067e0279cd5f8aa41def05c3c7b320f8b1a34c331da01f3c7c3d579"
COLLECT_SHA="acf307b6e7b213b64e0840678dc9daa77bc52ab6388800d1d60b97498af2ecb7"

def h(data): return sha256(data).hexdigest()
def get(path): return json.loads(path.read_bytes())
def wire(obj):return json.dumps(obj,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()
def save(name,obj):
    dest=D/name
    temp=dest.with_suffix(dest.suffix+".tmp")
    temp.write_bytes(json.dumps(obj,sort_keys=True,separators=(",",":")).encode()+b"\n");temp.replace(dest)

def load_case(manifest_row):
    c=manifest_row
    name=c["case_id"]
    assert re.fullmatch(r"[A-Za-z0-9_.-]+",name)
    b=gzip.decompress((DATA/(name+".json.gz")).read_bytes())
    assert h(b)==c["request_sha256"],name
    req=json.loads(b)
    assert wire(req)==b and req["emit_logs"] is True
    assert h(req["stdin"].encode())==c["input_sha256"] and h(req["expected_stdout"].encode())==c["expected_sha256"]
    assert req["lang"]==c["language"] and req["entry_point"]==c["entry_point"]
    assert req["limits"]["time_ms"]==WATCHDOG_MS and req["limits"]["wall_time_ms"]==WALL_MS and req["limits"]["memory_mb"]==1536
    assert req["limits"]["output_bytes"]==2<<20 and req["capture_limits"]["stdout_bytes"]==2<<20
    art={x["name"]:h(base64.b64decode(x["data_b64"],validate=True)) for x in req["binaries"]}
    assert len(art)==len(req["binaries"]) and art==c["artifact_digests"]
    return req
