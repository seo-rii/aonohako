"""Recompute the ordinary seven-run reference against a frozen public request manifest only."""
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import gzip
import json
from statistics import median
import sys


def load(path):
    return json.loads(path.read_bytes())


def terminal(body):
    stdout=[]
    results=[]
    for block in body.replace('\r\n','\n').split('\n\n'):
        lines=block.splitlines()
        event=[l[6:].strip() for l in lines if l.startswith('event:')]
        if not event:continue
        kind,=event
        data=json.loads('\n'.join(l[5:].strip() for l in lines if l.startswith('data:')))
        if kind=='result':
            results.append(data)
        elif kind=='log' and data['stream']=='stdout':
            stdout.append(data['chunk'])
    result,=results
    emitted=''.join(stdout)
    if emitted and result.get('stdout'): assert result['stdout']==emitted
    return result,(result.get('stdout') or emitted).encode()


def main(registration, manifest, evidence):
    reg=load(registration); manifest_rows=load(manifest)['cases']
    count=len(manifest_rows); reps=reg['gce_repeats']
    assert count==100 and type(reps) is int and reps==7 and reg['gce_order']=='confirmation-ordinary-cpu1-v1'
    assert sha256(manifest.read_bytes()).hexdigest()==reg['request_manifest_sha256']
    cases={r['case_id']:r for r in manifest_rows}; order=reg['case_order']
    assert len(set(order))==len(order)==len(cases)==len({r['input_sha256'] for r in manifest_rows})==count
    assert set(order)==set(cases)
    audit=load(evidence/'audit.json'); identity=load(evidence/'identity.json')
    assert audit['rows']==count*reps and audit['qualifying_cases']==count
    assert audit['request_manifest_sha256']==reg['request_manifest_sha256']
    assert all(audit['input_hashes'][k]==v for k,v in reg['guest_sources'].items())
    assert identity['server_sha256']==reg['server_sha256'] and identity['runtime_bundle_sha256']==reg['runtime_bundle_sha256']
    assert identity['kernel']['models']==['AMD EPYC 7B13'] and identity['worker']['affinity']==[1] and identity['kernel']['cpu1_thread_siblings']=='1'
    assert load(evidence/'independent-deletion.json')['results']=={'disks':404,'instances':404}
    ranks = [name for rep in range(1,reps+1) for name in sorted(cases, key=lambda k: sha256(
        ('confirmation-ordinary-cpu1-v1/'+str(rep)+'/'+k).encode('utf-8')).hexdigest())]
    digest=sha256(''.join(f'{i//count+1}/{case}\n' for i,case in enumerate(ranks)).encode()).hexdigest()
    assert audit['ordinary_order_sha256']==digest and audit['gce_order']==reg['gce_order']
    assert audit['blinded'] and audit['samples_per_case']==reps and 'medians' not in audit
    runs=defaultdict(int)
    with gzip.open(evidence/'trials.jsonl.gz','rt') as trials,gzip.open(evidence/'raw-sse.jsonl.gz','rt') as raw:
        for i,(name,b1,b2) in enumerate(zip(ranks,trials,raw,strict=True)):
            row,envelope=json.loads(b1),json.loads(b2); case=cases[name]
            assert row['ordinal']==envelope['ordinal']==i+1 and row['case']==name and row['rep']==i//count+1
            assert row['valid'] and row['request_sha256']==case['request_sha256'] and row['artifacts']==case['artifact_digests']
            assert row['worker_nonce']==identity['worker']['worker_nonce'] and row['boot_id']==identity['kernel']['boot_id']
            body=envelope['response_body']
            assert sha256(body.encode()).hexdigest()==row['sse_sha256']
            term,stdout=terminal(body)
            assert term['status']=='Accepted' and term['verdict_source']=='stdout' and term['exit_code']==0 and not term.get('stdout_truncated')
            assert sha256(stdout).hexdigest()==case['expected_sha256']==row['stdout_sha256']
            a=term['cpu_accounting']
            assert a==row['accounting'] and a['selected_source']=='wait_rusage'
            cpu=a['wait_user_ns']+a['wait_system_ns']-a['rusage_baseline_ns']
            assert 0<cpu==a['wait_target_ns']==term['cpu_time_ns']==row['cpu_ns']
            runs[name]+=1
    assert set(runs)==set(cases) and all(n==reps for n in runs.values())
    print(f'verified {count*reps} ordinal, stdout, complete SSE and target CPU checks; all timing values remain blinded')

if __name__=='__main__':
    main(*map(Path,sys.argv[1:]))
