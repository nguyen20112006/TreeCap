"""Main experiment scheduler. Defaults to training pilot. Real run requires
an explicit post-review flag and the Windows production backend.
"""
import argparse,hashlib,json,os,platform,random,re,sys,time
from contextlib import contextmanager
from pathlib import Path
from process_guard import GuardedProcess,allowed_cpus,MIB
from benchmark_worker import atomic_json,append_jsonl

ROOT=Path(__file__).resolve().parent
METHODS=('tree','plain','ilp')
STATUSES=('finished','timeout','error','resource_limit')
SEED=20261221
CPUS=(0,2,4,6)
def sha_bytes(data):return hashlib.sha256(data).hexdigest()
def board_sha(b):return sha_bytes(json.dumps(b,sort_keys=True,separators=(',',':')).encode())
def load(path):return json.loads(path.read_text(encoding='utf8'))
def digest_files():
    names=['run_experiment.py','benchmark_worker.py','process_guard.py','ilp.py','grid.py','flow.py','tree.py','trial.py',
           'nothread.py','engine/common.py','engine/geometry.py','engine/caps.py','engine/price.cpp','engine/trees.cpp']
    if os.name=='nt':names+=['engine/build/price.dll','engine/build/trees.exe','engine/drat-trim.exe',
        'engine/runtime/pycard.cp312-win_amd64.pyd','engine/runtime/pysolvers.cp312-win_amd64.pyd']
    else:names+=['tests/linux_sat_adapter.py','engine/build/price.so','engine/build/trees_linux']
    return {n:sha_bytes((ROOT/n).read_bytes()) for n in names}

def preflight(portable):
    if portable:
        if os.name=='nt':raise RuntimeError('portable pilot is only for Linux')
        import scipy,psutil
        return dict(scipy=scipy.__version__,memory='Linux per-process RLIMIT_AS + aggregate RSS poll (pilot only)')
    if os.name!='nt':raise RuntimeError('official runner requires Windows and its native runtime')
    # Fail before creating a benchmark result directory if a backend is missing.
    import grid
    from ortools.linear_solver import pywraplp
    import ortools
    from pysat.solvers import Solver
    s=pywraplp.Solver.CreateSolver("HIGHS")
    if s is None or not s.SetNumThreads(1):raise RuntimeError('HIGHS unavailable or thread control rejected')
    with Solver(name='g4',bootstrap_with=[[1]],with_proof=True) as solver:
        if not solver.solve():raise RuntimeError('Glucose self-check failed')
    for n in ('engine/build/price.dll','engine/build/trees.exe','engine/drat-trim.exe'):
        if not (ROOT/n).is_file():raise RuntimeError('native file missing: '+n)
    return dict(ortools=ortools.__version__,highs=s.SolverVersion(),memory='Windows job-wide committed bytes')

def make_plan(mode,seconds,memory,cpus,seed,portable,count,versions):
    import grid
    excluded=[];expected={}
    if mode=='pilot':
        source=ROOT/'bo_tap_40.json'
        entries=load(source)
        # Include feasible and infeasible cases, independent of solver outcomes.
        ordered=sorted(entries,key=lambda r:r['bo']['id'])
        pool=ordered[:max(1,count-1)]+[ordered[-1]] if count>1 else ordered[:1]
        boards={r['bo']['id']:r['bo'] for r in pool}
        expected={r['bo']['id']:r['dap_an'] for r in pool};repeats=[]
        extra_sha=None
    else:
        source=ROOT/'bo_112_day_du.json';entries=load(source);boards={}
        if len(entries)!=112:raise RuntimeError('expected locked 112-board sample')
        for b in entries:
            try:grid.setup(b)
            except ValueError as e:excluded.append(dict(board_id=b['id'],status='unrepresentable',reason=str(e)))
            else:boards[b['id']]=b
        if len(boards)!=111 or len(excluded)!=1:raise RuntimeError('expected 111 representable and 1 unrepresentable board')
        p=ROOT/'Danh_sach_20_bo_lap.txt';extra_sha=sha_bytes(p.read_bytes())
        repeats=[line.strip() for line in p.read_text(encoding='utf-8-sig').splitlines() if line.strip() in boards]
        if len(repeats)!=20 or len(set(repeats))!=20:raise RuntimeError('locked repeat list mismatch')
    jobs=[]
    def add(id,method,r):
        if not re.fullmatch(r'[A-Za-z0-9_.-]+',id):raise ValueError('unsafe board id')
        jobs.append(dict(id=f'{id}__{method}__r{r:02d}',board_id=id,method=method,repeat=r,
                         board_sha256=board_sha(boards[id]),phase='main' if r==0 else 'repeat',expected=expected.get(id)))
    for id in sorted(boards):
        for m in METHODS:add(id,m,0)
    for id in sorted(repeats):
        for i in (1,2,3):
            for m in METHODS:add(id,m,i)
    # Randomize within the pre-registered phases, never start a repeat
    # before all main-phase tasks have terminal records.
    rng=random.Random(seed)
    main_jobs=[j for j in jobs if j['phase']=='main']; repeat_jobs=[j for j in jobs if j['phase']=='repeat']
    rng.shuffle(main_jobs);rng.shuffle(repeat_jobs)
    jobs=main_jobs+repeat_jobs
    if mode=='real' and len(jobs)!=513:raise RuntimeError('expected 513 tasks')
    plan=dict(mode=mode,seconds=seconds,memory_bytes=memory,cpus=list(cpus),seed=seed,portable=portable,
              methods=list(METHODS),source_sha256=sha_bytes(source.read_bytes()),repeat_list_sha256=extra_sha,
              code_sha256=digest_files(),python=sys.version,platform=platform.platform(),backend_versions=versions,
              excluded_inputs=excluded,jobs=jobs)
    return plan,boards

@contextmanager
def run_lock(out):
    f=(out/'runner.lock').open('a+b')
    try:
        if f.tell()==0:f.write(b'0');f.flush()
        f.seek(0)
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:f.close()

def read_results(out,plan):
    rows=[]
    for job in plan['jobs']:
        p=out/'jobs'/job['id']/'result.json'
        if p.is_file():
            r=load(p)
            if any(r.get(k)!=job.get(k) for k in ('id','board_id','method','repeat','board_sha256')):
                raise RuntimeError('existing result does not match plan: '+job['id'])
            if r.get('status') not in STATUSES:raise RuntimeError('invalid stored result status')
            rows.append(r)
    return rows

def atomic_lines(path,rows):
    tmp=path.with_suffix('.tmp')
    with tmp.open('w',encoding='utf8') as f:
        for r in rows:f.write(json.dumps(r,ensure_ascii=False,allow_nan=False,sort_keys=True)+'\n')
        f.flush();os.fsync(f.fileno())
    os.replace(tmp,path)

def export(out,plan):
    rows=read_results(out,plan)
    for name,status in [('ket_qua_goc',None),('xong','finished'),('het_gio','timeout'),('loi','error'),('gioi_han','resource_limit')]:
        atomic_lines(out/(name+'.jsonl'),[r for r in rows if status is None or r['status']==status])
    atomic_json(out/'summary.json',dict(total=len(plan['jobs']),completed=len(rows),
        pending=len(plan['jobs'])-len(rows),by_status={s:sum(r['status']==s for r in rows) for s in STATUSES},
        not_representable=len(plan['excluded_inputs'])))
    return rows

def save_result(root,job,attempt,cpu,elapsed,r,peak=None,rc=None):
    actual=r.get('via') if r.get('outcome')=='optimal' else 'khong di duoc' if r.get('outcome')=='infeasible' else None
    row=dict(**job,**r,cpu=cpu,wall_seconds=elapsed,peak_memory_bytes=peak,returncode=rc,
             attempt=str(attempt.relative_to(root)),pilot_expected_match=None if job['expected'] is None else actual==job['expected'])
    atomic_json(root/'result.json',row)
    return row

def execute(plan,boards,out):
    done={r['id'] for r in export(out,plan)}
    pending=[j for j in plan['jobs'] if j['id'] not in done]
    running={};available=list(plan['cpus']);n=len(done)
    print(f'{n}/{len(plan["jobs"])} already recorded; pending {len(pending)}',flush=True)
    try:
        while pending or running:
            while pending and available:
                cpu=available.pop(0)
                # Never run two repeats/methods of the same board simultaneously.
                occupied={v[0]['board_id'] for v in running.values()}
                phase='main' if any(j['phase']=='main' for j in pending) or any(v[0]['phase']=='main' for v in running.values()) else 'repeat'
                index=next((i for i,j in enumerate(pending) if j['phase']==phase and j['board_id'] not in occupied),None)
                if index is None:available.insert(0,cpu);break
                job=pending.pop(index);root=out/'jobs'/job['id'];root.mkdir(parents=True,exist_ok=True)
                counter=1
                while (root/f'attempt_{counter:03d}').exists():counter+=1
                attempt=root/f'attempt_{counter:03d}';attempt.mkdir()
                atomic_json(attempt/'input.json',boards[job['board_id']])
                atomic_json(attempt/'job.json',dict(**job,cpu=cpu,seconds=plan['seconds'],memory_bytes=plan['memory_bytes']))
                cmd=[sys.executable,'-u',str(ROOT/'benchmark_worker.py'),'--directory',str(attempt.resolve()),
                     '--method',job['method'],'--cpu',str(cpu),'--memory',str(plan['memory_bytes']),'--seconds',str(plan['seconds'])]
                if plan['portable']:cmd+=['--portable']
                try:
                    proc=GuardedProcess(cmd,cpu,plan['memory_bytes'],plan['seconds'],attempt,plan['portable'])
                except Exception as e:
                    # Resource guard setup failed: do not accidentally continue without isolation.
                    atomic_json(attempt/'launch_error.json',{'reason':repr(e)})
                    raise RuntimeError(f'cannot safely launch {job["id"]}; stopped without marking unfinished job complete') from e
                running[cpu]=(job,root,attempt,proc)
                append_jsonl(out/'launch_log.jsonl',dict(id=job['id'],board_id=job['board_id'],cpu=cpu,
                   attempt=str(attempt.relative_to(out)),started_unix=time.time()))
            for cpu,(job,root,attempt,proc) in list(running.items()):
                signal=proc.poll()
                if signal is None:continue
                observed=proc.elapsed();rc=proc.p.poll()
                proc.finish()
                partial=load(attempt/'partial.json') if (attempt/'partial.json').exists() else {}
                if signal=='timeout':
                    r=dict(**partial,status='timeout',outcome='unresolved',reason='outer wall-clock deadline; process tree terminated')
                elif signal in ('memory_limit','monitor_error'):
                    r=dict(**partial,status='resource_limit' if signal=='memory_limit' else 'error',outcome='unresolved',reason=signal)
                elif (attempt/'worker_result.json').exists():
                    r=load(attempt/'worker_result.json')
                    if rc!=0 and r.get('status')!='error':
                        r=dict(**partial,status='error',outcome='unresolved',reason=f'worker exit {rc} after writing unexpected status')
                else:r=dict(**partial,status='error',outcome='unresolved',reason=f'worker exit {rc}, no complete result; inspect stderr (possible memory limit)')
                row=save_result(root,job,attempt,cpu,observed,r,proc.peak_bytes,rc)
                n+=1;del running[cpu];available.append(cpu);available.sort()
                export(out,plan)
                print(f'{n}/{len(plan["jobs"])} CPU{cpu} {job["id"]}: {row["status"]}/{row.get("outcome")} via={row.get("via")}',flush=True)
            if running:time.sleep(0.02)
    finally:
        # Ctrl+C is not an error/timeout result: interrupted tasks remain pending.
        for job,root,attempt,proc in running.values():
            try:
                proc.finish()
                atomic_json(attempt/'interrupted.json',{'reason':'runner stopped before terminal record'})
            except Exception as e:print('cleanup failure:',repr(e),file=sys.stderr)
        export(out,plan)

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--mode',choices=['pilot','real'],default='pilot')
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--confirm-review',action='store_true')
    p.add_argument('--portable',action='store_true',help='Linux pilot only; not official benchmarking')
    p.add_argument('--pilot-count',type=int,default=4)
    p.add_argument('--seconds',type=float,default=300)
    p.add_argument('--memory-mib',type=int,default=2048)
    p.add_argument('--seed',type=int,default=SEED)
    p.add_argument('--plan-only',action='store_true')
    p.add_argument('--qualification',type=Path,default=ROOT/'ket_qua_ilp40.qualification.json')
    a=p.parse_args()
    if not (1<=a.pilot_count<=40 and a.seconds>0 and a.memory_mib>0):p.error('invalid limit or pilot count')
    if a.mode=='real':
        if a.portable or os.name!='nt':p.error('real mode requires native Windows')
        if not a.plan_only and not a.confirm_review:p.error('real mode locked: require --confirm-review after human review')
        if (a.seconds,a.memory_mib,a.seed)!=(300,2048,SEED):p.error('real mode uses frozen limits/seed')
        if not a.plan_only:
            if not a.qualification.is_file():p.error('run test_ilp40.py with official OR-Tools first (qualification receipt missing)')
            q=load(a.qualification)
            if (q.get('backend'),q.get('passed'),q.get('total'),q.get('fixture_sha256'),q.get('ilp_sha256'))!=(
                  'ortools',40,40,sha_bytes((ROOT/'bo_tap_40.json').read_bytes()),sha_bytes((ROOT/'ilp.py').read_bytes())):
                p.error('qualification invalid: require current OR-Tools 40/40')
            suffix='.qualification.json'
            result_path=a.qualification.with_name(a.qualification.name[:-len(suffix)]+'.jsonl')
            if not result_path.is_file() or sha_bytes(result_path.read_bytes())!=q.get('result_sha256'):
                p.error('qualification raw JSONL missing or hash mismatch')
            rr=[json.loads(line) for line in result_path.read_text(encoding='utf8').splitlines()]
            expected={r['bo']['id']:r['dap_an'] for r in load(ROOT/'bo_tap_40.json')}
            if len(rr)!=40 or {r['id']:r.get('actual') for r in rr}!=expected or not all(r.get('passed') for r in rr):
                p.error('qualification results do not match all 40 expected answers')
    if not set(CPUS)<=set(allowed_cpus()):p.error(f'CPUs {CPUS} not available in {allowed_cpus()}')
    versions=preflight(a.portable)
    plan,boards=make_plan(a.mode,a.seconds,a.memory_mib*MIB,CPUS,a.seed,a.portable,a.pilot_count,versions)
    out=a.out.resolve();out.mkdir(parents=True,exist_ok=True)
    with run_lock(out):
        path=out/'plan.json'
        if path.exists():
            if load(path)!=plan:raise RuntimeError('plan/config/code differs; use a new output folder')
        else:atomic_json(path,plan)
        atomic_json(out/'excluded_inputs.json',plan['excluded_inputs'])
        if a.plan_only:
            print(f'Plan only: {len(plan["jobs"])} tasks, 0 solvers launched');return 0
        execute(plan,boards,out)
    return 0
if __name__=='__main__':
    try:raise SystemExit(main())
    except KeyboardInterrupt:print('Interrupted; rerun same command/output to resume.',flush=True);raise SystemExit(130)
