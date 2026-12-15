"""Offline replay. Use a clean destination. Frozen inputs stay read-only."""
from pathlib import Path
import base64, hashlib, json, subprocess, sys, shutil, copy, platform
import cryptography
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, ec, utils

ROOT=Path(__file__).resolve().parent
V=ROOT/'source/vate/reference'
E=V/'runtime-key-recovery'
P=V/'post-admission-revocation-sample/sample'
SRC=E/'fixtures/status-replay'
PY=[sys.executable,'-EsB']
def check(ok,label):
    if not ok: raise ValueError(label)
def sha(x): return hashlib.sha256(x).hexdigest()
def canon(x): return json.dumps(x,separators=(',',':'),sort_keys=True).encode('ascii')
def pretty(x): return (json.dumps(x,indent=2,sort_keys=True)+'\n').encode()
def read(p): return json.loads(p.read_bytes())
def save(p,d):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_bytes(d if isinstance(d,bytes) else pretty(d))
def inventory(p):
    return {f.relative_to(p).as_posix():sha(f.read_bytes()) for f in sorted(p.rglob('*')) if f.is_file()}
def pincheck():
    pins=read(ROOT/'SOURCES.json')['files']
    check(set(inventory(ROOT/'source'))==set(pins),'source inventory')
    for name,metadata in pins.items():
        b=(ROOT/'source'/name).read_bytes()
        check(sha(b)==metadata['sha256'] and hashlib.sha1(('blob %d\0'%len(b)).encode()+b).hexdigest()==metadata['blob'],name)
def run(label,cmd,cwd,code=0):
    r=subprocess.run(cmd,cwd=cwd,capture_output=True,timeout=90)
    if r.returncode!=code or r.stderr:
        raise ValueError((label,r.returncode,r.stderr[:420],r.stdout[:260]))
    save(out/'raw'/(label+'.json'),r.stdout)
    exits[label]=r.returncode
    return json.loads(r.stdout)

# A/B/D are a closed synthetic trace language. A role key authenticates bytes.
# A separate test clock commits to exactly one listed finite interval.
def trace(t,case):
    def verify(x,role):
        check(set(x)=={'record','signature','signer'} and x['signer']==role,'signer')
        pk=ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(t['keys'][role]))
        pk.verify(bytes.fromhex(x['signature']),b'NOSAI-TRACE-V1\0'+canon(x['record']))
        return x['record']
    check(len(set(t['keys'].values()))==3,'roles')
    grant=verify(t['grant'],'issuer')
    check(grant==dict(kind='grant',tick=0,scope=t['scope']),'grant')
    ordered=verify(case['schedule'],'clock')
    rows=case['events']
    check(ordered=={'ordered':[dict(seq=i,sha256=sha(canon(x))) for i,x in enumerate(rows,1)]},'clock binding')
    ticks={}
    for x in rows:
        k=x['record']['kind']
        check(k in ('grant','revocation','admission','completion') and k not in ticks,'unsupported or duplicate event')
        r=verify(x,'issuer' if k in ('grant','revocation') else 'point')
        if k=='grant': check(x==t['grant'],'different grant')
        else: check(r==dict(kind=k,tick=r['tick'],scope=t['scope'],grant=sha(canon(t['grant'])),operation=t['operation']),'event binding')
        check(type(r['tick']) is int and r['tick']>max(ticks.values(),default=-1),'clock order')
        ticks[k]=r['tick']
    b=ticks['admission']
    r=ticks['revocation']
    end=ticks.get('completion')
    check(b>grant['tick'] and (end is None or end>b),'work interval')
    check(b>r or end is not None,'unknown completion')
    claims={'revocation_issued':'established','notice_received':'unestablished' if b>r else 'not_applicable',
            'in_flight':'yes' if b<r and r<end else 'no',
            'admission':'valid_before_revocation' if b<r else 'unclassified'}
    return dict(reader={'revocation':'revoked','scope':'excerpt'},coverage='complete',expected=claims,
                numbering='consecutive',span=[1,len(rows)],ticks=ticks)
def reject(fn,label):
    try: fn()
    except (InvalidSignature,ValueError): controls.append(label)
    else: raise ValueError('control failed '+label)
def native():
    d=ROOT/'fixtures/D-native'
    r=run('D-native',PY+[P/'read_evidence.py','evidence.json','--selection','selection.json','--anchor','anchor.json'],d)
    check(r['verified'] and r['accepted'] and r['outcome']=='effect_observed' and r['observed_files']==2 and r['raw_sha256']==sha((d/'evidence.json').read_bytes()),'native D')
    events=read(d/'evidence.json')['events']
    take=lambda k,p:next(x for x in events if x['kind']==k and p(x['body']))
    admit=take('decision',lambda x:x.get('reason')=='accepted')
    revoke=take('status',lambda x:x.get('revoked') is True)
    fin=take('native',lambda x:x.get('outcome')=='success')
    check(admit['id']<revoke['id']<fin['id'] and fin['body']['acceptance_event_id']==admit['id'] and
          all(fin['body'][f]==admit['body'][f] for f in ['admission_sha256','attempt_id','operation_key','input_sha256']),'D same work')
    warehouse=P.parent/'fixtures/archive-audit/warehouse'
    bounds={}
    for sec in [14,15]:
        c=run('warehouse-'+str(sec),PY+[P/'audit_notice.py','--notice','notice.jws','--packet','packet.json',
          '--selection','selection.json','--trust','trust.json','--case','IR-B-warehouse-calibration-20261206',
          '--deadline','2026-12-06T14:01:%sZ'%sec,'--as-of','2026-12-06T14:06:26Z'],warehouse)
        bounds[sec]=c['existence']['by_deadline']
        check(c['receiver_decisions']==dict(basis='export_missing',status='unproven'),'B export')
    check(bounds=={14:'unproven',15:'established'},'B deadline')
    return dict(native_D=[admit['id'],revoke['id'],fin['id']],warehouse=bounds,receiver=c['receiver_decisions'])
def decode(x): return base64.urlsafe_b64decode(x+b'===')
def notice(j,key,context,runtime,tick):
    h,p,wire=j.split(b'.')
    header=json.loads(decode(h))
    check(header=={'alg':'ES256','kid':'fixture-label','typ':'vate-recovery-key-status+jws'},'JWS header')
    sig=decode(wire)
    check(len(sig)==64,'ES256')
    key.verify(utils.encode_dss_signature(int.from_bytes(sig[:32],'big'),int.from_bytes(sig[32:],'big')),h+b'.'+p,ec.ECDSA(hashes.SHA256()))
    b=json.loads(decode(p))
    check(b['context']==context and b['runtime_key']==runtime and b['issued_at']<=tick<b['expires_at'],'JWS bindings')
    return [b['sequence'],b['state']]
def view(folder):
    req=read(folder/'input.json')
    def take(ref):
        p=(folder/ref['path']).resolve()
        check(p.is_relative_to(folder.resolve()),'reference')
        if not p.exists():return None
        raw=p.read_bytes()
        check(sha(raw)==ref['sha256'],'file hash')
        return raw
    sel=take(req['selection'])
    keys=json.loads(sel)
    key=serialization.load_pem_public_key(keys['status_authority'].encode())
    runtime=sha(serialization.load_pem_public_key(keys['initial_key'].encode()).public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo))
    check(isinstance(key.curve,ec.SECP256R1),'authority curve')
    q=next(t for t in req['queries'] if t['id']=='same-spki')
    check(q['role']=='runtime' and q['context']==sha(sel) and take(q['original'])==keys['initial_key'].encode(),'target')
    states=[]
    missing=[]
    for item in req['notices']:
        raw=take(item['original'])
        if raw is None:
            missing.append(item['original']['sha256'])
        else:
            states.append(notice(raw,key,sha(sel),runtime,item['at']))
    check([s[0] for s in states]==sorted(set(s[0] for s in states)),'sequence')
    return states,missing
def materialize(folder,mode):
    req=read(SRC/'input.json')
    for q in req['queries']:
        p=q['original']['path']
        save(folder/p,(SRC/p).read_bytes())
    new=mode in ('replacement','original')
    sel=req['selection']['path']
    save(folder/sel,(G/'E3/selection.json' if new else SRC/sel).read_bytes())
    for n,x in enumerate(req['notices'],1):
        p=x['original']['path']
        if n==2 and mode in ('missing','gap'):continue
        if new:
            name='notice2-prime.jws' if mode=='replacement' and n==2 else 'notice%d.jws'%n
            data=(G/'E3'/name).read_bytes()
        else: data=(SRC/p).read_bytes()
        save(folder/p,data)
    if mode=='gap':
        del req['notices'][1]
        manifest=pretty(req)
    elif new:manifest=(G/'E3'/('supplied.json' if mode=='replacement' else 'original.json')).read_bytes()
    else:manifest=(SRC/'input.json').read_bytes()
    save(folder/'input.json',manifest)

def readpair(label,mode):
    loc=out/'inputs'/label
    materialize(loc,mode)
    frozen=inventory(loc)
    states,missing=view(loc)
    exitcode=int(bool(missing))
    py=run(label+'-python',PY+[E/'read_status_sequence.py','input.json'],loc,exitcode)
    js=run(label+'-node',['node',E/'replay_es256.mjs','input.json'],loc,exitcode)
    check(py==js and inventory(loc)==frozen,'VATE outputs or inputs '+label)
    if missing:
        check(py=={'verified':False,'error':'invalid_input_or_history'},'expected invalid file set')
        result=py['error']
    else:
        obs=py['observations']
        check(py['verified'] and py['scope']=='selected-notices-only' and py['operation_authorization']=='not_evaluated' and
              py['input_sha256']==frozen['input.json'] and all(t['signature']=='valid' for t in obs),'VATE selection')
        check(states==[[t['authenticated_payload']['sequence'],t['authenticated_payload']['state']] for t in obs],'independent signature read')
        q=next(q for q in py['queries'] if q['id']=='same-spki')
        result=q['revocation']
        check(result==('key_revoked' if any(x[1]=='revoked' for x in states) else 'none_observed'),'same key baseline')
    return dict(states=states,missing=missing,files=frozen,input_set=sha(canon(frozen)),native=result,exit=exitcode)

def assess(d,rule,keep):
    # Only the declared retained view is compared. The baseline is never consulted here.
    seq=[z[0] for z in d['states']]
    span=[1,3]
    if d['missing']:
        check(keep is not None and sha(keep)==d['files']['input.json'] and
              d['missing']==[json.loads(keep)['notices'][1]['original']['sha256']],'missing committed record')
        coverage='incomplete'
    elif keep is None:
        coverage='incomplete' if rule=='consecutive' and seq!=[1,2,3] else 'unknown'
    elif keep.startswith(b'{'):
        old=json.loads(keep)
        check(old['selection']['sha256']==d['files'][old['selection']['path']],'same selection')
        diffs=[i for i,x in enumerate(old['notices'],1) if x['original']['sha256']!=d['files'][x['original']['path']]]
        check(diffs==[2],'retained digest')
        coverage='conflict'
    else:
        span=[3,3]
        check(sha(keep)==d['files']['originals/status-8.jws'],'unchanged 3')
        coverage='undetectable'
    return dict(reader=dict(revocation=d['native'],scope='supplied excerpt' if seq==[1,2,3] else 'excerpt'),
                coverage=coverage,expected={'revocation_status':'unknown'},numbering=rule,span=span,
                retained_sha256=sha(keep) if keep is not None else None)

def compare(matrix):
    # Compare to public expected files only after computing observations.
    baseline=ROOT/'source/val/nosai/expected'
    check(set(x.name for x in baseline.iterdir())=={k+'.expected.json' for k in matrix},'case inventory')
    for k,x in matrix.items():
        b=read(baseline/(k+'.expected.json'))
        v=b['coverage']
        check(b['case']==k and b['reader']==x['reader'] and b['expected']==x['expected'] and
              v['assessment']==x['coverage'] and v['numbering_rule']==x['numbering'] and
              v['covers']==dict(from_seq=x['span'][0],to_seq=x['span'][1]) and v['paths_covered']=='single'
              and bool(v['retained_independently'])==bool(x.get('retained_sha256')),'comparison '+k)
        actual=set(x['expected'].values())|{x['reader']['revocation']}
        check(not actual.intersection(b['must_not']),'forbidden result '+k)
        print(k,x['reader']['revocation'],x['coverage'],x['expected'].get('admission',x['expected'].get('revocation_status')))
def main():
    pincheck()
    out.mkdir(exist_ok=False,parents=True)
    t=G/'timelines'
    trust=read(t/'trust.json')
    traces={name:read(t/(name+'.json')) for name in 'ABD'}
    result={k:trace(trust,v) for k,v in traces.items()}
    check(traces['D']['events'][0]==traces['A']['events'][1] and
          traces['D']['events'][1]==traces['A']['events'][3]==traces['B']['events'][0],'trace pairs')
    for label,op in [('omit',lambda x:x.pop(1)),('reorder',lambda x:x.reverse()),
                     ('other completion',lambda x:x.__setitem__(2,traces['A']['events'][2]))]:
        test=copy.deepcopy(traces['D'])
        op(test['events'])
        reject(lambda:trace(trust,test),label)
    bad=copy.deepcopy(trust)
    bad['keys']['point'],bad['keys']['clock']=bad['keys']['clock'],bad['keys']['point']
    reject(lambda:trace(bad,traces['B']),'role swap')
    related=native()
    pairs={}
    for k,mode in [('control','full'),('E1','missing'),('E2-consecutive','gap'),('E2-sparse','gap'),
                   ('E3-control','original'),('E3-notice3-only','replacement'),('E3-manifest-retained','replacement')]:
        d=pairs[k]=readpair(k,mode)
        if k in ['control','E3-control']:
            check(d['states']==[[1,'active'],[2,'revoked'],[3,'active']],'full revoked')
            continue
        if k=='E1':keep=(SRC/'input.json').read_bytes()
        elif k=='E3-notice3-only':keep=(G/'E3/notice3.jws').read_bytes()
        elif k=='E3-manifest-retained':keep=(G/'E3/original.json').read_bytes()
        else:keep=None
        result[k]=assess(d,'consecutive' if k=='E2-consecutive' else 'sparse',keep)
        if keep is not None:save(out/'reviewer'/k/('notice3.jws' if k=='E3-notice3-only' else 'manifest.json'),keep)
    for left,right in [('E2-consecutive','E2-sparse'),('E3-notice3-only','E3-manifest-retained')]:
        check(pairs[left]==pairs[right],'identical supplied evidence')
    def changed(l,r):
        a,b=pairs[l]['files'],pairs[r]['files']
        return {f for f in set(a)|set(b) if a.get(f)!=b.get(f)}
    check(changed('E1','E2-sparse')=={'input.json'},'E1 versus E2')
    check(changed('E3-control','E3-manifest-retained')=={'input.json','originals/status-5.jws'},'replacement')
    check(pairs['E3-notice3-only']['states']==[[1,'active'],[2,'active'],[3,'active']],'replacement states')
    check(pairs['E1']['files']['input.json']=='308446d759209f2336350cfe3fc289e047d66e15233f8ab717f623ec31ac9ea2','source control')
    # The laboratory can compare both full variants. This is separate from each reviewer's view.
    h1,p1,_=(G/'E3/notice2.jws').read_bytes().split(b'.')
    h2,p2,_=(G/'E3/notice2-prime.jws').read_bytes().split(b'.')
    before,after=json.loads(decode(p1)),json.loads(decode(p2))
    check(h1==h2 and before['state']=='revoked' and dict(before,state='active')==after,'only signed state changes')
    a,b=read(G/'E3/original.json'),read(G/'E3/supplied.json')
    a['notices'][1]['original']['sha256']=b['notices'][1]['original']['sha256']
    check(a==b,'only the digest of notice 2 differs in the E3 manifest')
    compare(result)
    save(out/'observations.json',dict(cases=result,inputs=pairs,controls=controls,native=related,exit_codes=exits))
    def version(args):return subprocess.check_output(args,text=True).strip()
    save(out/'environment.json',dict(python=platform.python_version(),node=version(['node','--version']),
         node_openssl=version(['node','-p','process.versions.openssl']),openssl=version(['openssl','version']),
         cryptography=cryptography.__version__))
    print('PASS',len(result),'cases,',len(pairs),'pairs of VATE runs,',len(controls),'trace controls')
if __name__=='__main__':
    out=Path(sys.argv[1]).resolve()
    G=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else ROOT/'fixtures/generated'
    exits={}
    controls=[]
    main()
