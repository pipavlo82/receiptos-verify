"""Make fresh synthetic variants in a new directory. Existing evidence is never overwritten."""
import json, base64, hashlib, sys
from pathlib import Path
from cryptography.hazmat.primitives import hashes, serialization as ser
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, utils

def raw(x):
    return json.dumps(x, sort_keys=True, separators=(',',':')).encode('ascii')
def sha(x):
    return hashlib.sha256(x).hexdigest()
def b64(x):
    return base64.urlsafe_b64encode(x).rstrip(b'=')
def get(x):
    return base64.urlsafe_b64decode(x+b'===')
def put(f,d):
    f.parent.mkdir(exist_ok=True,parents=True)
    f.write_bytes(d if isinstance(d,bytes) else (json.dumps(d,sort_keys=True,indent=2)+'\n').encode())
def timelines(root):
    keys={k:ed25519.Ed25519PrivateKey.generate() for k in ('issuer','point','clock')}
    def sign(k,body):
        return dict(signer=k,record=body,signature=keys[k].sign(b'NOSAI-TRACE-V1\0'+raw(body)).hex())
    pub={k:v.public_key().public_bytes(ser.Encoding.Raw,ser.PublicFormat.Raw).hex() for k,v in keys.items()}
    scope={'point':'test-provider-1','agent':'subject-1','permission':'create','epoch':7}
    grant=sign('issuer',dict(kind='grant',tick=0,scope=scope))
    def event(kind,t):
        return sign('issuer' if kind=='revocation' else 'point',
            dict(kind=kind,tick=t,scope=scope,grant=sha(raw(grant)),operation='job-01'))
    admit=event('admission',10)
    revoke=event('revocation',30)
    put(root/'trust.json',dict(keys=pub,scope=scope,operation='job-01',grant=grant))
    cases={'A':[grant,admit,event('completion',20),revoke],
           'B':[revoke,event('admission',40)],
           'D':[admit,revoke,event('completion',40)]}
    for name,rows in cases.items():
        receipt=sign('clock',{'ordered':[{'seq':n,'sha256':sha(raw(r))} for n,r in enumerate(rows,1)]})
        put(root/(name+'.json'),dict(events=rows,schedule=receipt))
def replacement(root):
    src=Path(__file__).resolve().parent/'source/vate/reference/runtime-key-recovery/fixtures/status-replay'
    request=json.loads((src/'input.json').read_bytes())
    selection=json.loads((src/request['selection']['path']).read_bytes())
    authority=ec.generate_private_key(ec.SECP256R1())
    selection['status_authority']=authority.public_key().public_bytes(ser.Encoding.PEM,ser.PublicFormat.SubjectPublicKeyInfo).decode()
    context=sha(raw(selection))
    request['selection']['sha256']=context
    put(root/'selection.json',raw(selection))
    for q in request['queries']:
        if q['context']==sha((src/request['selection']['path']).read_bytes()):q['context']=context
    def sign(h,p):
        inp=h+b'.'+b64(raw(p))
        r,s=utils.decode_dss_signature(authority.sign(inp,ec.ECDSA(hashes.SHA256())))
        return inp+b'.'+b64(r.to_bytes(32,'big')+s.to_bytes(32,'big'))
    for j,entry in enumerate(request['notices'],1):
        h,p,_=(src/entry['original']['path']).read_bytes().split(b'.')
        body=json.loads(get(p))
        body['context']=context
        data=sign(h,body)
        entry['original']['sha256']=sha(data)
        put(root/('notice%d.jws'%j),data)
        if j==2:
            alternate=sign(h,dict(body,state='active'))
            put(root/'notice2-prime.jws',alternate)
    put(root/'original.json',request)
    request['notices'][1]['original']['sha256']=sha(alternate)
    put(root/'supplied.json',request)
if __name__=='__main__':
    out=Path(sys.argv[1])
    out.mkdir(exist_ok=False)
    timelines(out/'timelines')
    replacement(out/'E3')
