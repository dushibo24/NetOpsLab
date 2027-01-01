"""Verify every action. The compute semaphore is independent of agent count."""
import sys,os,signal,time,math,json,uuid,fcntl,re
from contextlib import contextmanager,nullcontext
from pathlib import Path
# This entry point also runs with -I. Never import from a task's working directory.
sys.path.insert(0,str(Path(__file__).resolve().parent))
import layout
sys.path.extend(map(str,(layout.REPO,layout.SUPPORT)))
from ledger import P,B,verify,load,put,topics,now
import tool,ml_space,priorities,resource_gate as gate
tool.sites.extend((layout.CONFIG/"public_hosts").read_text().split())
def resource(name,args):
    # GPU runs use tool.run's dedicated cross-process card lock and idle probe.
    if name=='run' and args.get('gpu'):return nullcontext(True)
    if name=='fetch':return slot('download')
    if name=='run' and isinstance(args.get('seconds'),int) and 1<=args['seconds']<=30:return slot('quick')
    return slot('compute')

@contextmanager
def admission(r,name,args,home):
    # Queue only the original, not-yet-started CPU invocation. Never repeat
    # a command, fetch, GPU attempt, trial arm or timed comparison.
    order=load(r/'assignment.json') if name=='run' and not args.get('gpu') and r.parent.parent==P/'projects' else {}
    main=(order.get('decision')=='RUN' and order.get('project')==r.parent.name
          and not order.get('trial') and not order.get('kit')
          and load(r/'admission.json').get('mode')=='execution')
    if not main:
        with resource(name,args) as ok:yield ok
        return
    quick=isinstance(args.get('seconds'),int) and 1<=args['seconds']<=30
    waiting=r/'cpu-wait.json'
    queued=False
    try:
        while not gate.take_compute(quick):
            if not queued:
                put(waiting,dict(since=now(),quick=quick))
                queued=True
            time.sleep(5)
            verify(r)
            if (P/'scheduler/PAUSE_RESEARCH').exists() or load(r/'assignment.json')!=order:
                yield False
                return
            if gate.tool_block(home,name,args):
                yield False
                return
    finally:
        if queued:waiting.unlink(missing_ok=True)
    yield True

@contextmanager
def slot(group="compute",attempts=90):
    if group in ('quick','compute'):
        for _ in range(attempts):
            if gate.take_compute(group=='quick'):
                yield True
                return
            time.sleep(1)
        yield False
        return
    root=P/'slots';root.mkdir(exist_ok=True)
    for _ in range(attempts):
        count={"archive":2,"download":ml_space.DOWNLOAD_SLOTS,"flash":4}[group]
        for i in range(count):
            with (root/(group+str(i))).open('a') as f:
                try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError:continue
                yield True
                return
        time.sleep(1)
    yield False
def peer(to='',message='',reply_to=''):
    mail=P/'mail';mail.mkdir(exist_ok=True)
    me=tool.current;ident=tool.logdir.parent.name
    if not to and not message and not reply_to:
        items=[load(p) for p in sorted(mail.glob('*.json'),reverse=True)]
        return json.dumps([x for x in items if x.get('to')==me and x['expires']>time.time() and (not x['target'] or x['target']==ident)][:10],ensure_ascii=False)
    if to not in topics or to==me or not 1<=len(message.strip())<=400 or '\n' in message:raise ValueError('public message only')
    dst=''
    if reply_to:
        if not re.fullmatch('[0-9]{19}-[0-9a-f]{10}',reply_to):raise ValueError('id')
        orig=load(mail/(reply_to+'.json'))
        if orig.get('to')!=me or orig['sender']!=to or orig['reply_to']:raise ValueError('destination')
        dst=orig['origin']
    mid=str(time.time_ns())+'-'+uuid.uuid4().hex[:10]
    put(mail/(mid+'.json'),dict(id=mid,sender=me,origin=ident,to=to,reply_to=reply_to,target=dst,message=message,expires=time.time()+172800))
    return json.dumps(dict(sent=mid))
def setup(r):
    area,x=verify(r)
    tool.setup(area,r)
    tool.uid,tool.base=x['uid'],x['base']
    tool.peer=peer
    if r.is_relative_to(P):
        from sandbox_pool import pool
        tool.wheel_staging=pool()
        gate.ensure_baseline(Path(x['base']))
        raw_push=tool.push
        def push(f,name):
            ticket=gate.charge_download(x['base'],os.fstat(f.fileno()).st_size)
            try:return raw_push(f,name)
            finally:gate.finish_copy(ticket)
        tool.push=push
    tool.tools[:]=[t for t in tool.tools if t['name']!='train_table']
    model_study=load(r.parent/'item.json').get('scope')==priorities.TRAFFIC
    if model_study:
        import verified_fetch
        raw_fetch=tool.fetch
        def fetch(url,filename,size_bytes=None,checksum=None):
            if size_bytes is None and checksum is None:return raw_fetch(url,filename)
            if size_bytes is None or checksum is None:raise ValueError('need both size_bytes and checksum')
            def publish(f,n,digest,parts):
                verify(r)
                return tool.push(f,filename)+f'{filename} {n} bytes sha256 {digest} requests {parts}'
            return verified_fetch.receive(url,size_bytes,checksum,B,publish)
        tool.fetch=fetch
        schema=next(t for t in tool.tools if t['name']=='fetch')
        schema['inputSchema']['properties'].update(size_bytes={'type':'integer'},checksum={'type':'string'})
        schema['description']+=' For Zenodo public record files use both published size_bytes and checksum (md5: or sha256:) for verified range recovery.'
        tool.tools.append(tool.spec('space','Check disk BEFORE a large dataset download or expansion. archive_mib = new download size, zero for existing files. extra_mib = estimated additional extracted data, caches, intermediate results and checkpoints. Counts both staging and project copies. Advisory, no reservation.',dict(archive_mib='integer',extra_mib='integer'),['archive_mib','extra_mib']))
    import flashbench
    if flashbench.needed(r.parent) or flashbench.pure(r.parent):
        tool.tools.append(tool.spec('flash_agent','Real deepseek-flash + Claude Code, isolated fresh session with Bash. PUBLIC offline benchmark only (network performance or benign pure AI tasks as assigned). Supply clear task prompt and relative UTF-8 JSON data file, <=64 MiB. No secrets, user data, live systems, security tests, hidden labels or proposed solution. May request solution.py. Returns answer, run id, budget and optional solution file in cc_runs. Inspect before isolated scoring.',dict(prompt='string',filename='string'),['prompt','filename']))
    isolated_trial=bool(load(r/'assignment.json').get('trial'))
    if isolated_trial:
        tool.tools[:]=[t for t in tool.tools if t['name']=='run']
    else:
        import ascend
        from studies.llm.paired_agent import r13_pair
        if r.parent==r13_pair.J/r13_pair.PROJECT and r13_pair.notice(r.parent.name):
            tool.tools.append(tool.spec('r13_pair','Retrieve the frozen R13 pair status or both public development artifacts and receipts. Only a new explicit Astra R13_TRANSPORT3 order allows start=true once.',dict(start='boolean'),[]))
        order=load(r/'assignment.json')
        if (load(ascend.POLICY).get('enabled') and order.get('decision')=='RUN' and order.get('project')==r.parent.name
            and not order.get('kit') and order.get('gpu_once_seconds',1) and r.parent.parent==P/'projects'):
            tool.tools.append(tool.spec('ascend',ascend.DESCRIPTION,dict(script='string',inputs='string',outputs='string',seconds='integer'),['script']))
    original=tool.handle
    allowed={t['name']:t['inputSchema']['properties'] for t in tool.tools}
    def handle(name,args):
        verify(r)
        if name not in allowed or not set(args)<=set(allowed[name]):raise ValueError('unknown options')
        if name=='r13_pair':return r13_pair.deliver(r,**args)
        if name=='ascend':return ascend.invoke(r,**args)
        if name=='space' and model_study:
            sizes=[args.get(k) for k in ('archive_mib','extra_mib')]
            if not all(type(v) is int and v>=0 for v in sizes):raise ValueError('expected nonnegative integer MiB')
            return json.dumps(ml_space.plan(B,x['base'],*(v*ml_space.MIB for v in sizes)))
        if name=='flash_agent':return flashbench.invoke(r,**args)
        if name in ('peer','infer'):return original(name,args)
        if isolated_trial and name=='run' and not args.get('gpu'):
            args={'seconds':30,**args}
        if r.is_relative_to(P) and name in ('run','fetch','wheels'):
            reason=gate.tool_block(Path(x['base']),name,args)
            if reason:return 'DEFERRED: '+reason+'; preserve evidence and report the storage constraint. Do not retry in a loop.'
        monitor=gate.track_writes(Path(x['base'])) if r.is_relative_to(P) else nullcontext()
        with admission(r,name,args,Path(x['base'])) as ok,monitor:
            if not ok:return 'DEFERRED: shared resource pressure. Checkpoint and retry later.'
            verify(r)
            if name=='fetch' and model_study:ml_space.check_fetch(B,x['base'])
            if name=='run' and args.get('gpu'):
                # Optional per-order calibration window. Busy GPUs never consume it.
                limit=load(r/'assignment.json').get('gpu_once_seconds')
                if limit is not None:
                    mark=r/'gpu_attempt'
                    if not limit or mark.exists():return 'No more GPU in this round. Continue on CPU.'
                    try:mark.touch(exist_ok=False)
                    except FileExistsError:return 'GPU already requested. Continue on CPU.'
                    out=original(name,dict(args,seconds=min(int(args.get('seconds',300)),limit)))
                    if out.startswith('DEFERRED: no idle GPU'):mark.unlink(missing_ok=True)
                    return out
            return original(name,args)
    tool.handle=handle
if __name__=='__main__':
    r=Path(sys.argv[1]).resolve()
    setup(r)
    signal.alarm(max(1,math.ceil(load(r/'admission.json')['expires']-time.time())))
    tool.serve()
