"""Worker process-tree resource isolation.

Windows production: one Job Object per worker, total committed job memory,
job-wide CPU affinity and KILL_ON_JOB_CLOSE. Worker waits on a stdin gate.
Linux: deliberately pilot-only, per-process address-space cap + RSS polling
and process group kill (not equivalent to Windows job memory accounting).
"""
import ctypes as ct
import os,signal,subprocess,time,threading
from pathlib import Path

MIB=1024**2

if os.name=='nt':
    from ctypes import wintypes as wt
    SIZE=ct.c_size_t
    class Basic(ct.Structure):
        _fields_=[('PerProcessUserTimeLimit',ct.c_longlong),('PerJobUserTimeLimit',ct.c_longlong),
          ('LimitFlags',wt.DWORD),('MinimumWorkingSetSize',SIZE),('MaximumWorkingSetSize',SIZE),
          ('ActiveProcessLimit',wt.DWORD),('Affinity',SIZE),('PriorityClass',wt.DWORD),('SchedulingClass',wt.DWORD)]
    class IO(ct.Structure):
        _fields_=[(x,ct.c_ulonglong) for x in ('ReadOperationCount','WriteOperationCount','OtherOperationCount',
            'ReadTransferCount','WriteTransferCount','OtherTransferCount')]
    class Extended(ct.Structure):
        _fields_=[('BasicLimitInformation',Basic),('IoInfo',IO),('ProcessMemoryLimit',SIZE),
          ('JobMemoryLimit',SIZE),('PeakProcessMemoryUsed',SIZE),('PeakJobMemoryUsed',SIZE)]
    k=ct.WinDLL('kernel32',use_last_error=True)
    def signature(name,restype,args):
        fn=getattr(k,name);fn.restype=restype;fn.argtypes=args;return fn
    create=signature('CreateJobObjectW',wt.HANDLE,[ct.c_void_p,wt.LPCWSTR])
    setinfo=signature('SetInformationJobObject',wt.BOOL,[wt.HANDLE,ct.c_int,ct.c_void_p,wt.DWORD])
    query=signature('QueryInformationJobObject',wt.BOOL,[wt.HANDLE,ct.c_int,ct.c_void_p,wt.DWORD,ct.POINTER(wt.DWORD)])
    assign=signature('AssignProcessToJobObject',wt.BOOL,[wt.HANDLE,wt.HANDLE])
    terminate=signature('TerminateJobObject',wt.BOOL,[wt.HANDLE,wt.UINT])
    close=signature('CloseHandle',wt.BOOL,[wt.HANDLE])
    current=signature('GetCurrentProcess',wt.HANDLE,[])
    get_affinity=signature('GetProcessAffinityMask',wt.BOOL,[wt.HANDLE,ct.POINTER(SIZE),ct.POINTER(SIZE)])
    set_affinity=signature('SetProcessAffinityMask',wt.BOOL,[wt.HANDLE,SIZE])
    def checked(v):
        if not v:raise ct.WinError(ct.get_last_error())
        return v
    class WindowsJob:
        def __init__(self,cpu,memory):
            self.handle=checked(create(None,None))
            try:
                info=Extended()
                info.BasicLimitInformation.LimitFlags=0x2000|0x200|0x10
                info.BasicLimitInformation.Affinity=1<<cpu
                info.JobMemoryLimit=memory
                checked(setinfo(self.handle,9,ct.byref(info),ct.sizeof(info)))
            except BaseException:
                close(self.handle);self.handle=None;raise
        def attach(self,p):
            # Popen's handle has PROCESS_SET_QUOTA and PROCESS_TERMINATE.
            checked(assign(self.handle,int(p._handle)))
            checked(set_affinity(int(p._handle),1<<self.cpu)) if hasattr(self,'cpu') else None
        def peak(self):
            info=Extended()
            return int(info.PeakJobMemoryUsed) if query(self.handle,9,ct.byref(info),ct.sizeof(info),None) else None
        def kill(self):
            if self.handle:checked(terminate(self.handle,124))
        def dispose(self):
            if self.handle:
                close(self.handle);self.handle=None

def allowed_cpus():
    if os.name=='nt':
        a=SIZE();system=SIZE()
        checked(get_affinity(current(),ct.byref(a),ct.byref(system)))
        return [i for i in range(ct.sizeof(SIZE)*8) if a.value&(1<<i)]
    return sorted(os.sched_getaffinity(0))

def worker_gate(cpu,memory):
    # No optimizer import or model construction before parent has attached job.
    import sys
    if sys.stdin.buffer.read(1)!=b'G':raise SystemExit(125)
    if os.name=='nt':
        a=SIZE();system=SIZE()
        checked(get_affinity(current(),ct.byref(a),ct.byref(system)))
        if a.value!=(1<<cpu):raise RuntimeError(f'worker affinity wrong: mask={a.value}')
    else:
        import resource
        if os.sched_getaffinity(0)!={cpu}:raise RuntimeError('worker not pinned')
        resource.setrlimit(resource.RLIMIT_AS,(memory,memory))

class GuardedProcess:
    def __init__(self,cmd,cpu,memory,seconds,log_dir,portable=False):
        if cpu not in allowed_cpus():raise RuntimeError(f'CPU {cpu} is unavailable')
        if os.name!='nt' and not portable:raise RuntimeError('strict production runner requires Windows Job Objects')
        self.cpu=cpu;self.memory=memory;self.seconds=seconds;self.dir=Path(log_dir)
        self.start=time.monotonic();self.deadline=self.start+seconds
        self.peak_bytes=0;self.p=None;self.job=None;self.files=[];self.closed=False
        self.lock=threading.RLock();self.timer=None;self.timed_out=False;self.watch_error=None;self.exited_at=None;self.killed_at=None
        env=os.environ.copy()
        for key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS','VECLIB_MAXIMUM_THREADS'):
            env[key]='1'
        env['PYTHONHASHSEED']='0';env['PYTHONUNBUFFERED']='1'
        try:
            if os.name=='nt':
                self.job=WindowsJob(cpu,memory);self.job.cpu=cpu
            for k in ('stdout.log','stderr.log'):
                self.files.append(open(self.dir/k,'wb'))
            kw={'creationflags':subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=='nt' else {'start_new_session':True}
            self.p=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=self.files[0],stderr=self.files[1],env=env,**kw)
            if os.name=='nt':self.job.attach(self.p)
            else:os.sched_setaffinity(self.p.pid,{cpu})
            if time.monotonic()>=self.deadline:raise TimeoutError('process launch reached deadline')
            # Independent watchdog, not delayed by result serialization or other
            # worker launches in the scheduler.
            self.timer=threading.Timer(max(0,self.deadline-time.monotonic()),self.expire)
            self.timer.daemon=True;self.timer.start()
            self.p.stdin.write(b'G');self.p.stdin.flush();self.p.stdin.close()
        except BaseException:
            self.finish();raise
    def rss(self):
        if self.job:return self.job.peak()
        # Linux verification-only measurement, sum RSS of current descendants.
        import psutil
        try:
            p=psutil.Process(self.p.pid)
            total=0
            for x in [p,*p.children(recursive=True)]:
                try:total+=x.memory_info().rss
                except (psutil.NoSuchProcess,psutil.ZombieProcess):pass
            return total
        except (psutil.NoSuchProcess,psutil.ZombieProcess):return 0
    def kill_tree(self):
        if self.p is None:return
        if self.job:
            peak=self.job.peak()
            if peak is not None:self.peak_bytes=max(self.peak_bytes,peak)
            self.job.kill()
        else:
            try:os.killpg(self.p.pid,signal.SIGKILL)
            except ProcessLookupError:pass
    def expire(self):
        with self.lock:
            if self.closed:return
            if self.p.poll() is not None:
                self.exited_at=time.monotonic()
                return
            self.timed_out=True;self.killed_at=time.monotonic()
            try:self.kill_tree()
            except Exception as e:self.watch_error=repr(e)
    def poll(self):
        with self.lock:
            if self.watch_error:return 'monitor_error'
            if self.timed_out:return 'timeout'
            rc=self.p.poll()
            if rc is None and time.monotonic()>=self.deadline:
                self.expire()
                return 'monitor_error' if self.watch_error else 'timeout'
            if rc is not None and self.exited_at is None:self.exited_at=time.monotonic()
            try:
                size=self.rss()
                if size is not None:self.peak_bytes=max(self.peak_bytes,size)
                if os.name!='nt' and size is not None and size>self.memory:return 'memory_limit'
            except Exception:
                return 'monitor_error'
            return 'exited' if rc is not None else None
    def finish(self):
        with self.lock:
            if self.closed:return
            self.closed=True
            if self.timer:self.timer.cancel()
            try:
                if self.p is not None:
                    self.kill_tree()
                    try:self.p.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        self.p.kill();self.p.wait(timeout=5)
            finally:
                if self.job:self.job.dispose()
                if self.p is not None and self.p.poll() is None:
                    self.p.kill();self.p.wait(timeout=5)
                for f in self.files:f.close()
    def elapsed(self):return (self.killed_at if self.killed_at is not None else self.exited_at if self.exited_at is not None else time.monotonic())-self.start
