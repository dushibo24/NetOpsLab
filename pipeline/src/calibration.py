"""Out-of-band calibration. No research admission or exclusion from calibration opinions."""
import layout
from ledger import *
import anchors,random,traceback
D=P/'calibration'
def audit():
    policy=read(layout.PROMPTS/'intake_value')
    root=D/hashlib.sha256(policy.encode()).hexdigest()[:16]
    save(root/'policy',policy)
    cases=[(root/'anchors'/name,q,a) for name,q,a,_ in anchors.cases]
    def matches(f):
        x=load(f)
        if x.get('policy'):return x['policy']==root.name
        return any(read(prompt).startswith(policy+'\n题面\n') for prompt in f.parent.glob('review1-*/prompt'))
    vals=sorted((f for f in (P/'intake').glob('*/result.json') if matches(f)),key=lambda f:f.stat().st_mtime_ns)
    for i in range(len(vals)//24):
        block=vals[i*24:i*24+24]
        for ix,f in enumerate(random.Random(root.name+str(i)).sample(block,2)):
            x=load(f)
            cases.append((root/'samples'/str(i)/str(ix),x['problem'],x['application']))
    done=[];pending=[]
    for d,q,a in cases:
        res=load(d/'vote.json')
        if res:done.append(res)
        else:pending.append((d,q,a))
    # Shadow disagreements do not infer truth. Retain project status separately.
    put(root/'summary.json',dict(at=now(),completed=len(done),pending=len(pending),comparisons=done))
    if not pending:return False
    d,q,a=pending[0];d.mkdir(exist_ok=True,parents=True)
    fixed=d.parent.name=='anchors'
    extra='\n本题为封闭校准样例，所有给定事实都已核实，无需检索或给链接。' if fixed else ''
    ans=ask(d,policy+extra+'\n题面\n'+q,[str(layout.CODE/'ask.sh'),'480']).strip()
    tag=ans.splitlines()[0].strip()
    if tag not in ('SUPPORTED','UNCERTAIN','WEAK'):raise ValueError('vote')
    if not fixed:
        from records import searched
        if not searched(d/'events.jsonl') or 'https://' not in ans:raise ValueError('search')
    put(d/'vote.json',dict(case=str(d.relative_to(root)),reference=a,answer=tag,match=a==tag))
    return True
if __name__=='__main__':
    while not (P/'DEPLOYED').exists():
        try:delay=5 if audit() else 150
        except Exception:traceback.print_exc();delay=90
        for i in range(delay):
            if (P/'DEPLOYED').exists():break
            time.sleep(1)
