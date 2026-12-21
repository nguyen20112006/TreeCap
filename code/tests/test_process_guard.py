"""Resource isolation diagnostic: no EDA solver and no real board."""
import argparse,json,os,sys,subprocess,tempfile,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from process_guard import GuardedProcess,worker_gate,allowed_cpus,MIB
from benchmark_worker import atomic_json

def diagnostic(a):
    worker_gate(a.cpu,a.memory)
    path=Path(a.directory)
    if a.child=='hang':
        sub=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'],stdin=subprocess.DEVNULL)
        atomic_json(path/'diag.json',dict(root=os.getpid(),descendant=sub.pid,cpu=allowed_cpus()))
        time.sleep(60)
    elif a.child=='memory':
        try:
            data=bytearray(a.memory*2)
            atomic_json(path/'diag.json',dict(allocation_unexpectedly_succeeded=len(data)))
            return 3
        except MemoryError:
            atomic_json(path/'diag.json',dict(memory_error=True,cpu=allowed_cpus()))
    elif a.child=='error':
        atomic_json(path/'diag.json',dict(intentional_error=True,cpu=allowed_cpus()))
        return 17
    else:atomic_json(path/'diag.json',dict(cpu=allowed_cpus()))
    return 0

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--child');p.add_argument('--cpu',type=int);p.add_argument('--memory',type=int)
    p.add_argument('--directory');args=p.parse_args()
    if args.child:return diagnostic(args)
    if os.name!='nt':import psutil
    def no_running(pid):
        if os.name!='nt':
            return not psutil.pid_exists(pid) or psutil.Process(pid).status()==psutil.STATUS_ZOMBIE
        import ctypes as c
        from ctypes import wintypes as w
        k=c.WinDLL('kernel32',use_last_error=True)
        k.OpenProcess.restype=w.HANDLE
        k.OpenProcess.argtypes=[w.DWORD,w.BOOL,w.DWORD]
        k.GetExitCodeProcess.argtypes=[w.HANDLE,c.POINTER(w.DWORD)]
        k.CloseHandle.argtypes=[w.HANDLE]
        h=k.OpenProcess(0x1000,False,pid)
        if not h:return c.get_last_error()==87  # nonexistent PID
        try:
            exit_code=w.DWORD()
            return bool(k.GetExitCodeProcess(h,c.byref(exit_code))) and exit_code.value!=259
        finally:k.CloseHandle(h)
    cpu=allowed_cpus()[0];portable=os.name!='nt'
    with tempfile.TemporaryDirectory() as temp:
        for kind,limit,seconds in [('hang',2048,0.75),('memory',96,5),('error',2048,5),('ok',2048,5)]:
            dest=Path(temp)/kind;dest.mkdir()
            cmd=[sys.executable,str(Path(__file__).resolve()),'--child',kind,'--cpu',str(cpu),
                 '--memory',str(limit*MIB),'--directory',str(dest)]
            proc=GuardedProcess(cmd,cpu,limit*MIB,seconds,dest,portable)
            if kind=='hang':
                # Simulate a busy scheduler: the independent watchdog should
                # kill the process tree before we poll.
                time.sleep(1.1)
                assert proc.p.poll() is not None,'watchdog failed while scheduler was busy'
            while (status:=proc.poll()) is None:time.sleep(.02)
            proc.finish()
            d=json.loads((dest/'diag.json').read_text()) if (dest/'diag.json').exists() else {}
            if kind=='hang':
                assert status=='timeout' and d['cpu']==[cpu]
                # A killed orphan may briefly remain as an unreaped zombie on Linux.
                pid=d['descendant']
                assert no_running(pid)
                print('PASS watchdog kills root and descendant independently of polling; affinity:',d['cpu'])
            elif kind=='memory':
                assert proc.p.returncode!=0 or d.get('memory_error'),d
                print('PASS excessive allocation refused; backend:', 'Windows Job' if not portable else 'Linux RLIMIT_AS')
            elif kind=='error':
                assert status=='exited' and proc.p.returncode==17
                print('PASS intentional nonzero worker exit retained as error code')
            else:
                assert status=='exited' and proc.p.returncode==0 and d['cpu']==[cpu]
                print('PASS normal completion, CPU pinned')
    return 0
if __name__=='__main__':raise SystemExit(main())
