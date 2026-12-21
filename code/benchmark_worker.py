"""Run exactly one board/method. Launched behind the resource guard's gate."""
import argparse,hashlib,json,os,subprocess,sys,time,traceback
from pathlib import Path
from process_guard import worker_gate

ROOT=Path(__file__).resolve().parent

def atomic_json(path,value):
    path=Path(path);tmp=path.with_suffix(path.suffix+'.tmp')
    with tmp.open('w',encoding='utf8') as f:
        json.dump(value,f,ensure_ascii=False,allow_nan=False,sort_keys=True,indent=2);f.flush();os.fsync(f.fileno())
    os.replace(tmp,path)

def append_jsonl(path,row):
    with Path(path).open('a',encoding='utf8') as f:
        f.write(json.dumps(row,ensure_ascii=False,allow_nan=False,sort_keys=True)+'\n');f.flush();os.fsync(f.fileno())

def sat_solve(b,method,a,start):
    import grid
    run_dir=a.directory
    # Original ID remains in input.json. A unique solver case avoids concurrent
    # manifest writes or collision with pre-existing proof/route artifacts.
    case='exp_'+hashlib.sha256(str(run_dir.resolve()).encode()).hexdigest()[:32]
    b=dict(b,id=case)
    manifest=dict(b,name=case)
    atomic_json(run_dir/'solver_input.json',b)
    atomic_json(run_dir/'manifest.json',manifest)
    inst=ROOT/'engine'/'instances'/(case+'.json')
    if inst.exists():raise RuntimeError('unique solver instance already exists')
    atomic_json(inst,manifest)
    try:
        for sub in ('logs','routes','certs','scratch'):(run_dir/sub).mkdir(exist_ok=True)
        if a.portable:
            from tests.linux_sat_adapter import install
            install(ROOT)
            import tree,flow
            from pysat.solvers import Solver
            def evaluate(cap,key,regen=False):
                def run(branch,cnf,decode=None,details=None):
                    with Solver(name='g4',bootstrap_with=cnf) as solver:
                        sat=solver.solve()
                        if sat:
                            route=decode(set(solver.get_model())) if decode else None
                            if route is None:return dict(status='RELAXED',branch=branch)
                            grid.check(b,route['sides'],route['edges'])
                            if route['vias']>cap:raise RuntimeError('route exceeds cap')
                            atomic_json(run_dir/'routes'/(key+'.json'),route)
                            return dict(status='route',upper=route['vias'],witness=key+'.json',branch=branch)
                        return dict(status='excluded',branch=branch,infeasible=(details or {}).get('infeasible',False))
                if method=='plain':
                    c,d=flow.make(b,cap);return run('flow',c,d)
                return tree.unit(b,cap,run,lazy_limit=max(0.001,a.seconds-(time.perf_counter()-start)))
            Resource=flow.Resource
        else:
            import trial
            trial.P=run_dir
            Resource=trial.Resource
            def evaluate(cap,key,regen=False):
                return trial.evaluate(b,method,cap,key,regen=regen,deadline=start+a.seconds)
        floor=grid.lower(b);last=floor
        cap=floor
        partial=dict(via=None,lower_bound=last,fixed_via=b.get('via_co_dinh',0),
                     proof_status='pin_floor',stage='initialized')
        atomic_json(run_dir/'partial.json',partial)
        while cap<=b['w']*b['h']:
            if time.perf_counter()-start>=a.seconds:
                return dict(**partial,status='timeout',outcome='unresolved',reason='worker deadline')
            key=f'cap_{cap:04d}.{method}'
            try:
                r=evaluate(cap,key);append_jsonl(run_dir/'cap_log.jsonl',dict(cap=cap,phase='decision',**r))
                # For production, exclude a cap only after CNF regeneration and
                # DRAT replay. Replay time and all native subprocesses are in the job.
                if r['status']=='excluded' and not a.portable:
                    check=evaluate(cap,key,regen=True)
                    append_jsonl(run_dir/'cap_log.jsonl',dict(cap=cap,phase='replay',**check))
                    if check['status']!='excluded' or bool(check.get('infeasible'))!=bool(r.get('infeasible')):
                        raise RuntimeError('certificate replay disagrees with decision')
            except Resource as e:
                return dict(**partial,status='resource_limit',outcome='unresolved',reason=str(e))
            except (TimeoutError,subprocess.TimeoutExpired) as e:
                return dict(**partial,status='resource_limit',outcome='unresolved',reason='internal limit: '+str(e))
            if r['status']=='excluded':
                last=cap+1
                partial.update(lower_bound=last,proof_status='portable_no_drat' if a.portable else 'DRAT_replayed',stage=f'excluded_{cap}')
                atomic_json(run_dir/'partial.json',partial)
                if r.get('infeasible') or cap==b['w']*b['h']:
                    return dict(**partial,status='finished',outcome='infeasible')
                cap+=1;continue
            if r['status']=='route':
                via=r['upper'];path=run_dir/'routes'/r['witness']
                route=json.loads(path.read_text(encoding='utf8'))
                grid.check(b,route['sides'],route['edges'])
                if via<last or via!=route['vias']:raise RuntimeError('route contradicts lower bound')
                partial.update(via=via,stage='checked_route',witness=str(path.relative_to(run_dir)))
                atomic_json(run_dir/'partial.json',partial)
                return dict(**partial,status='finished' if via==last else 'resource_limit',
                            outcome='optimal' if via==last else 'feasible',total_via=via+partial['fixed_via'])
            return dict(**partial,status='resource_limit',outcome='unresolved',reason=f"cap {cap}: {r['status']}")
        return dict(**partial,status='error',outcome='unresolved',reason='invalid cap interval')
    finally:
        inst.unlink(missing_ok=True)

def main():
    p=argparse.ArgumentParser();p.add_argument('--directory',type=Path,required=True)
    p.add_argument('--method',choices=['ilp','tree','plain'],required=True)
    p.add_argument('--cpu',type=int,required=True);p.add_argument('--memory',type=int,required=True)
    p.add_argument('--seconds',type=float,required=True);p.add_argument('--portable',action='store_true')
    a=p.parse_args();a.directory=a.directory.resolve()
    start=time.perf_counter()
    try:
        worker_gate(a.cpu,a.memory)
        b=json.loads((a.directory/'input.json').read_text(encoding='utf8'))
        # Record actual affinity before optimizer import.
        from process_guard import allowed_cpus
        atomic_json(a.directory/'worker_info.json',dict(cpu=allowed_cpus(),pid=os.getpid(),portable=a.portable,
                    python=sys.version,method=a.method))
        if a.method=='ilp':
            import ilp
            r=ilp.solve(b,a.seconds-(time.perf_counter()-start),'scipy' if a.portable else 'ortools')
            solver_status=r.pop('status');route=r.pop('route',None);via=r.get('via')
            if route:
                atomic_json(a.directory/'route.json',route);r['witness']='route.json'
            r.update(solver_status=solver_status,fixed_via=b.get('via_co_dinh',0),
                     total_via=None if via is None else via+b.get('via_co_dinh',0))
            if solver_status in ('optimal','infeasible'):
                r.update(status='finished',outcome=solver_status)
            elif solver_status in ('feasible','not_solved'):
                r.update(status='timeout',outcome='feasible' if route else 'unresolved',reason='ILP stopped without optimality proof')
            else:r.update(status='error',outcome='unresolved',reason='ILP solver status: '+solver_status)
        else:r=sat_solve(b,a.method,a,start)
        r['worker_seconds']=time.perf_counter()-start
        atomic_json(a.directory/'worker_result.json',r)
        return 0
    except Exception:
        atomic_json(a.directory/'worker_result.json',dict(status='error',outcome='unresolved',reason=traceback.format_exc(),
                    worker_seconds=time.perf_counter()-start))
        return 1
if __name__=='__main__':
    rc=main();sys.stdout.flush();sys.stderr.flush()
    if os.name=='nt':
        # The native libraries crash while Windows unloads them (exit 0xC0000409), also after os._exit.
        # Every result is already on disk, so end the process without unloading.
        import ctypes
        k=ctypes.WinDLL('kernel32');k.GetCurrentProcess.restype=ctypes.c_void_p;k.TerminateProcess.argtypes=[ctypes.c_void_p,ctypes.c_uint]
        k.TerminateProcess(k.GetCurrentProcess(),rc)
    os._exit(rc)
