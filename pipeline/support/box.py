"""Only trusted code up to exec. Each project owns one persistent directory and UID."""
import ctypes as C,sys,resource as R,os,errno
def check(n):
 if n<0:raise OSError(C.get_errno(),os.strerror(C.get_errno()))
 return n
def enter():
 uid,base,gpu,seconds,command,*access=sys.argv[1:]
 assert len(access) in (0,2)
 uid=int(uid); seconds=int(seconds)
 assert os.getuid()==0 and uid>100000 and os.stat(base).st_uid==uid
 lib=C.CDLL(None,use_errno=True)
 sc=C.CDLL('libseccomp.so.2',use_errno=True)
 os.chdir(base)
 os.umask(0o077)
 os.nice(12)
 allowed=sorted(os.sched_getaffinity(0))
 off=4*(uid%max(1,len(allowed)//4))
 os.sched_setaffinity(0,allowed[off:off+4])
 for key,amt in [(R.RLIMIT_CORE,0),(R.RLIMIT_FSIZE,5*2**30),(R.RLIMIT_CPU,seconds*4+15),(R.RLIMIT_NPROC,160),(R.RLIMIT_NOFILE,2048)]:
  R.setrlimit(key,(amt,amt))
 if not gpu:R.setrlimit(R.RLIMIT_AS,(16*2**30,16*2**30))
 check(lib.prctl(38,1,0,0,0))
 os.setgroups([int(access[1])] if access else []);os.setgid(uid);os.setuid(uid)
 check(lib.prctl(1,9,0,0,0))
 assert os.geteuid()==os.getuid()==uid
 assert check(lib.syscall(444,0,0,1))>=5
 full=(1<<15)-1
 rules=check(lib.syscall(444,C.byref(C.c_uint64(full)),8,0))
 def allow(path,mode):
  if not os.path.exists(path):return
  fd=os.open(path,os.O_PATH|os.O_CLOEXEC)
  row=(C.c_uint64*2)(mode,fd)
  check(lib.syscall(445,rules,1,C.byref(row),0));os.close(fd)
 sdk=(access[0] if access else os.path.dirname(base))+'/sdk/go'
 allow(sdk,13)
 for path in ['/usr/bin','/usr/libexec','/usr/lib','/usr/lib64','/usr/include','/usr/share','/usr/local/lib/python3.12','/opt/conda/bin','/opt/conda/lib','/opt/conda/include','/opt/conda/share','/sys/devices/system/cpu','/sys/devices/system/node']:
  allow(path,13)
 for path in ['/dev/zero','/dev/random','/dev/urandom','/etc/ld.so.cache','/etc/localtime','/etc/os-release','/etc/debian_version','/etc/lsb-release','/proc/cpuinfo','/proc/meminfo','/proc/stat','/proc/version','/proc/filesystems']:
  allow(path,4)
 if gpu:
  for dev in [gpu,'ctl','-uvm','-uvm-tools']:allow('/dev/nvidia'+dev,6)
  for path in ['/sys/bus/pci/devices','/proc/driver/nvidia']:allow(path,12)
 allow('/dev/null',6)
 allow('.',full & ~(1<<6|1<<11))
 check(lib.syscall(446,rules,0));os.close(rules)
 sc.seccomp_init.restype=C.c_void_p
 ctx=C.c_void_p(sc.seccomp_init(0x7fff0000))
 if not ctx.value:raise RuntimeError('seccomp')
 blocked='socket connect bind listen accept accept4 ptrace process_vm_readv process_vm_writev pidfd_getfd pidfd_send_signal mount umount2 setns unshare pivot_root chroot open_by_handle_at name_to_handle_at kexec_load init_module finit_module delete_module keyctl add_key request_key bpf perf_event_open userfaultfd io_uring_setup io_uring_enter io_uring_register setsid setpgid sched_setaffinity msgget msgsnd msgrcv msgctl shmget shmat shmdt shmctl semget semop semctl semtimedop inotify_add_watch fanotify_init reboot swapon swapoff quotactl'
 for name in blocked.split():
  nr=sc.seccomp_syscall_resolve_name(name.encode())
  if nr>=0:check(sc.seccomp_rule_add(ctx,0x50000|errno.EPERM,nr,0))
 check(sc.seccomp_load(ctx));sc.seccomp_release(ctx)
 os.makedirs('.tmp',exist_ok=True)
 env=dict(HOME=base,TMPDIR=base+'/.tmp',LANG='C.UTF-8',PATH=base+'/.packages/bin:'+sdk+'/bin:/opt/conda/bin:/usr/bin:/bin',GOPATH=base+'/.go',GOPROXY='file://'+base+'/.gomodproxy',GOTOOLCHAIN='local',GOMAXPROCS='4',GOTELEMETRY='off',PYTHONPATH=base+'/.packages',PYTHONNOUSERSITE='1',OMP_NUM_THREADS='2',OPENBLAS_NUM_THREADS='2',MKL_NUM_THREADS='2',CUDA_VISIBLE_DEVICES=gpu,CUDA_DEVICE_ORDER='PCI_BUS_ID',GIT_CONFIG_NOSYSTEM='1',GIT_TERMINAL_PROMPT='0')
 os.execve('/bin/bash',['bash','--noprofile','--norc','-c',command],env)
if __name__=='__main__':enter()
