import gzip
import json
import os
import time
from collections import Counter
from io import BytesIO
from threading import Lock
from urllib.parse import urlsplit

from aonohako.component import ComponentFleetClock
from aonohako.http_fleet import INSTANCE, _terminal

from common import COMMON_MS, WATCHDOG_MS, D, h, load_case, save, wire

def capture(workers, rows):
    clients=[]
    instances=tuple(meta["instance"] for _, meta in workers)
    assert len(workers)==len(set(instances))==5
    save("enrollment.json",[dict(meta,cohort="fresh") for _,meta in workers])
    stage="warmup"
    meta_by_case={c["case_id"]:c for c in rows}
    counters=Counter()
    lock=Lock()
    seq=0
    decisions=[]

    class Record:
        def __init__(self,slot,opener):
            self.slot,self.opener=slot,opener
        def open(self,req,timeout):
            nonlocal seq
            path=urlsplit(req.full_url).path
            started=time.monotonic_ns()
            obj=req.data or b""
            expected={k.lower():v for k,v in req.header_items()}.get(INSTANCE.lower())
            row=dict(slot=self.slot,phase=stage,cohort="fresh",path=path,block=None if stage=="warmup" else 0,
                     rep=None,mode="parallel",expected_instance=expected,request_sha256=h(obj))
            try:
                with self.opener.open(req,timeout=timeout) as response:
                    raw=response.read((32 << 20)+1)
                    headers,code=response.headers,response.status
                assert len(raw)<=(32 << 20)
                row.update(response_sha256=h(raw),response_instance=headers.get(INSTANCE),http_status=code)
                if path=="/execute":
                    case=meta_by_case[stage]
                    assert row["request_sha256"]==case["request_sha256"],"different execute payload"
                    row.update(stdin_sha256=case["input_sha256"],raw_limit_ms=WATCHDOG_MS,expected_stdout_sha256=case["expected_sha256"])
                if raw:
                    row["response_body"]=raw.decode("utf-8")
                if path=="/internal/clock-probes" and code==200:
                    row["body"]=json.loads(raw)
                if path=="/execute" and code==200:
                    terminal=_terminal(BytesIO(raw))
                    stdout=terminal.get("stdout")
                    answer=stdout.encode() if isinstance(stdout,str) else None
                    row.update(stdout_sha256=h(answer) if answer is not None else None,
                         stdout_bytes=len(answer) if answer is not None else None,
                         output_matches_oracle=answer is not None and h(answer)==case["expected_sha256"],
                         terminal={k:terminal[k] for k in ("status","verdict_source","exit_code","cpu_time_ns","cpu_accounting","reason") if k in terminal})
                stream=BytesIO(raw);stream.headers=headers;stream.status=code
                return stream
            except Exception as e:
                row.update(transport_error=type(e).__name__)
                if hasattr(e,"code"):
                    row["http_status"]=e.code
                raise
            finally:
                row["elapsed_ns"]=time.monotonic_ns()-started
                with lock:
                    seq+=1;row["ordinal"]=seq
                    k=(stage,path,self.slot)
                    if path=="/execute":row["rep"]=counters[k]
                    counters[k]+=1;journal.write(wire(row)+b"\n")

    with gzip.open(D/"http.jsonl.gz","xb",compresslevel=5) as journal:
        for slot,(worker,meta) in enumerate(workers):
            assert meta["slot"]==slot
            worker.opener=Record(slot,worker.opener);clients.append(worker)
        clock=ComponentFleetClock(clients,raw_watchdog_ms=WATCHDOG_MS,max_restarts=0,parallel_workers=True,clock="component-startup-v1")
        # The real, first public decision calibrates the cold SDK; subsequent decisions reuse its cached profiles.
        for case_row in rows:
            stage=case_row["case_id"]
            req=load_case(case_row)
            req["limits"]["time_ms"]=COMMON_MS
            start=time.monotonic_ns()
            row=dict(case=stage,cohort="fresh",block=0,clock="component-startup-v1",nominal_request_wire_sha256=h(wire(req)),
                     raw_request_sha256=case_row["request_sha256"],instances=list(instances))
            try:
                result=clock.judge(req,COMMON_MS,report_time=True)
                assert result.instances==instances
                assert result.restarts==0 and result.launches<=15
                row.update(status=result.status,within_limit=result.within_limit,
                           reference_cpu_ns=result.reference_cpu_ns.as_integer_ratio() if result.reference_cpu_ns is not None else None,
                           reference_cpu_lower_bound_ns=result.reference_cpu_lower_bound_ns.as_integer_ratio() if result.reference_cpu_lower_bound_ns is not None else None,
                           restarts=result.restarts,launches=result.launches)
            except Exception as e:
                row.update(status="Unavailable",reason=type(e).__name__,reference_cpu_ns=None,
                           launches=sum(counters[stage,"/execute",s] for s in range(5)))
            row["elapsed_ns"]=time.monotonic_ns()-start
            decisions.append(row)
            journal.flush()
            save("block-decisions.json",decisions)
    assert len(decisions)==len(rows)
    print("Completed",len(decisions),"SDK decisions with",sum(x["launches"] for x in decisions),"target launches",flush=True)
