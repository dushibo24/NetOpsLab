from layout import PRIVATE
"""Controller-only SSH transport to a pinned, user-configured accelerator node."""
import os,configparser,pathlib,subprocess,tempfile,shlex,re,stat,signal
CONFIG=PRIVATE/'accelerators'/'worker'
def ssh(script,data=b'',timeout=40):
 d=CONFIG
 for f in (d,d/'password',d/'known_hosts',d/'connection.ini'):
  s=f.lstat()
  if s.st_uid!=os.getuid() or s.st_mode&0o077 or not (stat.S_ISDIR(s.st_mode) if f==d else stat.S_ISREG(s.st_mode)):raise ValueError('private configuration required')
 cfg=configparser.ConfigParser(interpolation=None);cfg.read(d/'connection.ini');entry=cfg['ssh']
 host=entry['host'];user=entry['username'];port=int(entry['port'])
 if not (re.fullmatch(r'[a-zA-Z0-9:][a-zA-Z0-9.:_-]*',host) and re.fullmatch(r'[a-zA-Z0-9_.@-]+',user) and 1<=port<=65535):raise ValueError('invalid endpoint')
 with tempfile.TemporaryDirectory(dir=d) as tmp:
  p=pathlib.Path(tmp)/'askpass'
  p.write_text("""#!/bin/sh
case "$1" in "$DESTINATION's password:"*) exec /bin/cat "$PWD/password" ;; *) exit 1 ;; esac
""");p.chmod(0o700)
  env=dict(os.environ,SSH_ASKPASS=str(p),SSH_ASKPASS_REQUIRE='force',DISPLAY=':0',LC_ALL='C',DESTINATION=user+'@'+host)
  cmd=['ssh','-T','-S','none','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile='+str(d/'known_hosts'),'-o','UpdateHostKeys=no','-o','PreferredAuthentications=password','-o','NumberOfPasswordPrompts=1','-o','PubkeyAuthentication=no','-o','ForwardAgent=no','-o','ClearAllForwardings=yes','-o','ConnectTimeout=12','-p',str(port),'-l',user,'--',host,'bash -lc '+shlex.quote('umask 077; '+script)]
  streaming=hasattr(data,"fileno")
  with subprocess.Popen(cmd,stdin=data if streaming else -1,stdout=-1,stderr=subprocess.DEVNULL,env=env,cwd=d,start_new_session=True) as proc:
   try:out=proc.communicate(None if streaming else data,timeout=timeout)[0]
   except subprocess.TimeoutExpired:
    os.killpg(proc.pid,signal.SIGKILL);proc.wait();raise TimeoutError('accelerator SSH timeout') from None
   if proc.returncode:raise RuntimeError('accelerator unavailable, exit '+str(proc.returncode))
   return out
