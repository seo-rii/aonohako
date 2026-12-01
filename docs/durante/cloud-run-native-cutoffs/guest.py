"""Authenticated outer service supplies only registered requests to a real native aonohako worker."""
import argparse
import base64
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from uuid import uuid4


def digest(data):
    return sha256(data).hexdigest()


def body_for(row, artifact):
    native = row["language"] == "CPP20"
    request = dict(lang=row["language"], problem_id=row["problem"], stdin=row["stdin"], expected_stdout=row["expected_stdout"],
                   emit_logs=True, binaries=[dict(name="Main" if native else "Main.py", mode="exec" if native else "text",
                                                  data_b64=base64.b64encode(artifact).decode("ascii"))],
                   limits=dict(time_ms=row["limit_ms"], memory_mb=768, wall_time_ms=5000))
    return json.dumps(request, sort_keys=True, separators=(",", ":")).encode()


def result_events(raw):
    events = []
    for block in raw.decode().split("\n\n"):
        lines = block.splitlines()
        if len(lines)==2 and lines[0].startswith("event: ") and lines[1].startswith("data: "):
            events.append((lines[0][7:], json.loads(lines[1][6:])))
    if not events or events[-1][0]!="result" or sum(kind=="result" for kind,_ in events)!=1:
        raise ValueError("invalid worker event stream")
    stdout = "".join(data["chunk"] for typ,data in events if typ=="log" and data["stream"]=="stdout")
    return events[-1][1], stdout


def allow_helper_exec(root):
    # The worker re-executes os.Executable() after applying the contestant
    # credential. The bootstrap puts this verified ELF in a mode-0700 temp
    # directory; allow traversal without allowing listing or writes.
    root.chmod(0o711)
    (root / "bin").chmod(0o711)
    server = root / "bin/server"
    if not server.stat().st_mode & 0o001 or any(not parent.stat().st_mode & 0o001 for parent in server.parents):
        raise ValueError("native sandbox credential cannot traverse the registered worker path")


class LiveJudge:
    def __init__(self, root, worker_port):
        raw=(root/"panel.json").read_bytes()
        panel=json.loads(raw)
        self.files={}
        for name,h in panel["files"].items():
            path=(root/name).resolve()
            if Path(name).is_absolute() or not path.is_relative_to(root):
                raise ValueError("invalid panel member")
            data=path.read_bytes()
            if digest(data)!=h:
                raise ValueError("altered panel file")
            self.files[name]=data
        if digest(self.files["bin/server"]) != panel["worker_sha256"]:
            raise ValueError("registered worker digest differs")
        allow_helper_exec(root)
        self.cases={r["case"]:r for r in panel["cases"]}
        self.url=f"http://127.0.0.1:{worker_port}"
        self.work=tempfile.TemporaryDirectory(prefix="native-judge-work-")
        os.chmod(self.work.name,0o755)
        env=dict(PATH=os.environ.get("PATH",os.defpath), PORT=str(worker_port), AONOHAKO_DEPLOYMENT_TARGET="dev",
                 AONOHAKO_INBOUND_AUTH="none", AONOHAKO_EXECUTION_TRANSPORT="embedded", AONOHAKO_SANDBOX_BACKEND="helper",
                 AONOHAKO_WORK_ROOT=self.work.name, AONOHAKO_WORK_ROOT_MAX_BYTES=str(256<<20), AONOHAKO_MAX_ACTIVE_RUNS="1",
                 AONOHAKO_CPU_NORMALIZATION="false", AONOHAKO_CPU_SHORT_CASE_SAMPLING="false", AONOHAKO_DURANTE_OBSERVE="off")
        self.worker=subprocess.Popen([root/"bin/server"], env=env, umask=0o022)
        try:
            for _ in range(120):
                if self.worker.poll() is not None:
                    raise RuntimeError("native worker exited")
                try:
                    with urllib.request.urlopen(self.url+"/readyz",timeout=1) as resp:
                        if resp.read()==b"ok":
                            break
                except (OSError, urllib.error.URLError):
                    pass
                time.sleep(.1)
            else:
                raise RuntimeError("worker readiness timeout")
            running=digest(Path(f"/proc/{self.worker.pid}/exe").read_bytes())
            if running!=panel["worker_sha256"] or running!=digest(self.files["bin/server"]):
                raise RuntimeError("running worker digest mismatch")
            self.ordinal=0
            cpu=next((v.split(":",1)[1].strip() for v in Path("/proc/cpuinfo").read_text().splitlines()
                      if v.startswith("model name") and ":" in v), "unknown")
            self.identity=dict(instance_uuid=str(uuid4()),service=os.environ.get("K_SERVICE",""),revision=os.environ.get("K_REVISION",""),
                               panel_sha256=digest(raw),guest_sha256=digest(self.files["guest.py"]),worker_sha256=running,
                               worker_pid=self.worker.pid, worker_endpoint="/execute",transport="embedded",backend="helper",
                               cpu_normalization=False,short_case_sampling=False,kernel=platform.release(),cpu_model=cpu,
                               runtime_sha256={s:digest(Path(s).resolve().read_bytes()) for s in ("/usr/bin/python3","/usr/bin/pypy3") if Path(s).exists()})
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.worker.poll() is None:
            self.worker.terminate()
            try:
                self.worker.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.worker.kill()
                self.worker.wait()
        self.work.cleanup()

    def run(self, name, rep):
        row=self.cases[name]
        body=body_for(row,self.files[row["artifact"]])
        if digest(body) != row["body_sha256"]:
            raise ValueError("unregistered worker request")
        if self.worker.poll() is not None:
            raise RuntimeError("native worker exited")
        begin=time.monotonic_ns()
        req=urllib.request.Request(self.url+"/execute",data=body,headers={"Content-Type":"application/json"})
        with urllib.request.urlopen(req,timeout=20) as resp:
            if resp.headers.get_content_type()!="text/event-stream":
                raise RuntimeError("unexpected response type")
            data=resp.read((8<<20)+1)
        elapsed=time.monotonic_ns()-begin
        if len(data)>8<<20:
            raise ValueError("oversized event stream")
        result,stdout=result_events(data)
        self.ordinal+=1
        return dict(**self.identity,case=name,rep=rep,ordinal=self.ordinal,body_sha256=digest(body),
                    program_sha256=row["program_sha256"],input_sha256=row["input_sha256"],
                    stdout=stdout,stdout_sha256=digest(stdout.encode()),result=result,status=result["status"],
                    elapsed_ns=elapsed,cpu_ns=result.get("cpu_time_ns"),reason=result.get("reason"))


class Handler(BaseHTTPRequestHandler):
    def reply(self,status,data):
        raw=json.dumps(data,allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path!="/identity":return self.reply(404,{"error":"unknown path"})
        return self.reply(200,self.server.judge.identity)

    def do_POST(self):
        if self.path!="/run":return self.reply(404,{"error":"unknown path"})
        try:
            size=int(self.headers.get("Content-Length","0"))
            if not 0<size<=2048:raise ValueError("invalid request length")
            request=json.loads(self.rfile.read(size))
            if type(request) is not dict or set(request)!={"case","rep"}:raise ValueError("invalid keys")
            name,rep=request["case"],request["rep"]
            if type(name) is not str or name not in self.server.judge.cases or type(rep) is not int or rep<0:
                raise ValueError("unregistered request")
        except (ValueError,UnicodeError):
            return self.reply(400,{"error":"invalid registered run request"})
        try:
            answer=self.server.judge.run(name,rep)
        except (ValueError,RuntimeError,OSError) as exc:
            return self.reply(500,{"error":str(exc)})
        self.reply(200,answer)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",required=True,type=Path)
    args=parser.parse_args()
    judge=LiveJudge(args.root.resolve(),8092)
    try:
        with HTTPServer(("0.0.0.0",int(os.environ.get("PORT","8080"))), Handler) as server:
            server.judge=judge
            server.serve_forever()
    finally:
        judge.close()
