"""Supervise only the dispatcher. A deliberate pause wins over every restart."""
import layout
import fcntl,json,os,signal,subprocess as sp,sys,time
from pathlib import Path
from layout import STATE as ROOT
def enabled(root):
 flag=root/'DEPLOYED'
 return flag.is_file() and flag.stat().st_size==0 and not (root/'scheduler/PAUSE_RESEARCH').exists()
def beat(root,pid,state,starts):
 f=root/'scheduler/supervisor.json'
 tmp=f.with_suffix('.tmp')
 tmp.write_text(json.dumps(dict(at=time.time(),supervisor=os.getpid(),dispatcher=pid,state=state,starts=starts)))
 tmp.replace(f)
def supervise(root=ROOT,cmd=None,interval=5,stale=180):
 folder=root/'scheduler'
 with (folder/'supervisor.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  starts=failures=0
  while enabled(root):
   t=time.time()
   proc=sp.Popen(cmd or [sys.executable,'-Bu',str(layout.CODE/'hybrid_manager.py')],cwd=root,start_new_session=True)
   starts+=1
   try:
    while proc.poll() is None:
     running=enabled(root)
     beat(root,proc.pid,'running' if running else 'draining',starts)
     try:proc.wait(timeout=interval);break
     except sp.TimeoutExpired:pass
     if not running or not enabled(root):continue
     try:heartbeat=(folder/'status.json').stat().st_mtime
     except FileNotFoundError:heartbeat=t
     if time.time()-max(t,heartbeat)>stale:
      print('Dispatcher heartbeat stale, restarting',proc.pid,flush=True)
      break
   finally:
    if proc.poll() is None:
     # Only this dispatcher's group. Flash leases live in independent sessions.
     try:os.killpg(proc.pid,signal.SIGTERM)
     except ProcessLookupError:pass
     try:proc.wait(timeout=10)
     except sp.TimeoutExpired:proc.kill();proc.wait()
   if not enabled(root):break
   failures=1 if time.time()-t>stale else min(6,failures+1)
   beat(root,None,'backoff',starts)
   print('Dispatcher exited',proc.returncode,'restart',starts,flush=True)
   time.sleep(min(60,interval*2**(failures-1)))
  beat(root,None,'stopped',starts)
if __name__=='__main__':
 os.umask(0o077)
 supervise()
