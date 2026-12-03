import argparse
import importlib.util
import json
import os
import signal
import subprocess
import sys

from common import COMMON_MS,WATCHDOG_MS,WALL_MS,ASSETS, BOOT, BOOT_SHA, COLLECT, COLLECT_SHA, D, DATA, IMAGE, PANEL, RUNTIME, S, SDK, get, h, load_case, save

def token(option):
    if option not in ("print-access-token","print-identity-token"):
        raise ValueError("unsupported credentials")
    env=dict(os.environ,CLOUDSDK_CORE_DISABLE_FILE_LOGGING="true",CLOUDSDK_CORE_DISABLE_PROMPTS="1")
    return subprocess.check_output(["gcloud","auth",option,"--quiet"],env=env,text=True,stderr=subprocess.DEVNULL,timeout=120).strip()

def module():
    assert h(COLLECT.read_bytes())==COLLECT_SHA and h(BOOT.read_bytes())==BOOT_SHA
    source=importlib.util.spec_from_file_location('provisioner',COLLECT)
    m=importlib.util.module_from_spec(source)
    source.loader.exec_module(m)
    m.LOG=D; m.LABEL="aono-sdk-blind-confirmation";m.NAME_PREFIX="aono-sdk-blind-";m.token=token
    return m

def assets():
    raw={k:p.read_bytes() for k,p in (("server",S/"aonohako-server"),("runtime",RUNTIME),("panel",PANEL))}
    assert {k:h(data) for k,data in raw.items()}==ASSETS
    for path in subprocess.check_output(["git","--git-dir",str(S/"objects.git"),"ls-tree","-r","--name-only",SDK,"python/aonohako"],text=True).splitlines():
        assert (S/"sdk"/path).read_bytes()==subprocess.check_output(["git","--git-dir",str(S/"objects.git"),"show",SDK+":"+path])
    return raw

def main(args):
    m=module()
    if args.action=="iam":
        assert token("print-identity-token") and m.Admin().call(m.API+"/services?pageSize=1")[0]==200
        print("read-only credentials and access confirmed");return
    if args.action=="cleanup":
        m.purge();m.independent_cleanup();return
    payload=assets()
    if args.action=="parts":
        print("Verified exact standard worker and SDK");return
    freeze=args.freeze
    manifest=DATA/"manifest.json"
    assert len(freeze)==40 and h(manifest.read_bytes())==args.manifest_sha256
    rows=get(manifest)["cases"]
    if isinstance(rows,dict): rows=list(rows.values())
    prereg=get(args.registration)
    assert prereg["sdk_commit"]==SDK and prereg["clock"]=="component-startup-v1"
    assert h((S/"fixed_price.py").read_bytes())==(S/"fixed-price-sha256").read_text().strip()
    tree={p.relative_to(S/"sdk").as_posix():h(p.read_bytes()) for p in (S/"sdk/python/aonohako").rglob("*") if p.is_file()}
    assert prereg["sdk_files_sha256"]==tree
    assert set((S/"sdk/python/aonohako").rglob("*.pyc")) == set()
    order=prereg["case_order"]
    assert len(set(order))==len(rows)==len(order)>0
    assert set(order)=={r["case_id"] for r in rows}
    assert len(rows)==100 and set(r["language"] for r in rows)=={"CPP20","RUST2024","JAVA21","ERLANG","PYPY3","JAVASCRIPT"}
    assert sum(r["language"] in ("CPP20","RUST2024") for r in rows)==40
    assert (prereg["accepted_limit_ms"],prereg["raw_watchdog_ms"],prereg["wall_time_ms"])==(COMMON_MS,WATCHDOG_MS,WALL_MS)
    by_id={c["case_id"]:c for c in rows}
    rows=[by_id[name] for name in order]
    for row in rows:load_case(row)
    reg=get(args.registration)
    assert h(args.registration.read_bytes())==args.registration_sha256
    save("verified-inputs.json",dict(freeze=freeze,registration_sha256=args.registration_sha256,manifest_sha256=args.manifest_sha256,
                                    bootstrap_sha256=BOOT_SHA,collector_sha256=COLLECT_SHA,asset_sha256=ASSETS,
                                    sdk_commit=SDK,case_order=order,runner_sha256=h((S/"run.py").read_bytes()),
                                    capture_sha256=h((S/"capture.py").read_bytes()),source_inputs_sha256=h((S/"common.py").read_bytes())))
    if args.action=="check":
        print("Registered native requests and SDK source bindings verified");return
    assert (D/"GO").read_text().strip()==freeze
    sys.path.insert(0,str(S/"sdk/python"))
    from aonohako.http_fleet import HTTPWorker
    from capture import capture
    m.HTTPWorker=HTTPWorker
    def collect(workers,cases,_,unused,*,after_compile):
        workers.extend(after_compile())
        capture(workers,rows)
    m.run_cases=collect
    signal.signal(signal.SIGTERM,lambda *_:sys.exit(143))
    try:m.study({"commit":freeze},{"image":IMAGE},(BOOT.read_bytes(),payload,rows),None)
    finally:
        if list(D.glob("slot-*.json")):
            try:m.purge()
            finally:m.independent_cleanup()

if __name__=="__main__":
    from pathlib import Path
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=("cleanup","iam","parts","check","run"))
    parser.add_argument("--freeze");parser.add_argument("--manifest-sha256");parser.add_argument("--registration-sha256");parser.add_argument("--registration",type=Path)
    main(parser.parse_args())
