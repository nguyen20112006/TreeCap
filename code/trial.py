"""One board/cap decision, or deterministic formula regeneration. Called in a child process."""
from grid import *
from flow import make,Resource
import tree,hashlib,gzip,os,tempfile,subprocess
from pysat.solvers import Solver
SOURCE_ROOT=Path(__file__).resolve().parent
def stamp():return time.perf_counter()
def save(path,data):
    path.write_text(json.dumps(data,sort_keys=True,separators=(',',':')),encoding='utf8')
def evaluate(b,method,cap,key,regen=False,deadline=None):
    setup(b)  # reject unrepresentable input before selecting an algorithm
    stages=[];start=stamp();meta=P/'logs'/(key+'.progress')
    board_sha=hashlib.sha256(json.dumps(b,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    def record(branch,cnf,decode=None,details=None):
        details=details or {};build=stamp()-start
        if deadline is None and sum(map(len,cnf.clauses))>2000000:raise Resource('literal guard')
        stem=P/'certs'/(key+'.'+branch)
        row=dict(branch=branch,variables=cnf.nv,clauses=len(cnf.clauses),build_elapsed=build)
        stages.append(row);save(meta,stages)
        with Solver(name='g4',bootstrap_with=cnf,with_proof=not regen) as sv:
            t=stamp();sat=sv.solve();row['solve_s']=stamp()-t
            if sat:
                r=decode(set(sv.get_model())) if decode else None
                row['status']='route' if r else 'RELAXED'
                if r:row['vias']=r['vias']
                return dict(status=row['status'],route=r)
            t=stamp()
            # Archive deterministic DIMACS digest plus compact proof. The independent
            # replay process rebuilds the formula from pins and complete tier cutoffs.
            with tempfile.TemporaryDirectory(dir=P/'scratch') as tmp:
                tmp=Path(tmp);f=tmp/'input.cnf';cnf.to_file(str(f))
                sha=hashlib.file_digest(f.open('rb'),'sha256').hexdigest()
                if regen:
                    info=json.loads(Path(str(stem)+'.json').read_bytes())
                    if 'board_sha256' in info:
                        assert info['board_sha256']==board_sha,(stem,'input binding')
                    elif common.obstacle_records(b):
                        raise ValueError('blocked-board proof lacks input binding')
                    assert info['cnf_sha256']==sha,(stem,'regeneration')
                    pf=gzip.decompress(Path(str(stem)+'.drat.gz').read_bytes())
                    assert hashlib.sha256(pf).hexdigest()==info['proof_sha256']
                    q=tmp/'trace.drat';q.write_bytes(pf)
                    import nothread;proc=nothread.run_bytes([str(SOURCE_ROOT/'engine/drat-trim.exe'),str(f),str(q)],120 if deadline is None else max(1,deadline-stamp()))
                    log=proc.stdout+proc.stderr
                    Path(str(stem)+'.check').write_bytes(log)
                    assert b's VERIFIED' in log and (proc.returncode==0 or (proc.returncode==1 and [] in cnf.clauses and b'trivial UNSAT' in log)),(stem,log[-300:])
                else:
                    pf=sv.get_proof() or []
                    if not pf or pf[-1]!='0':pf.append('0')
                    pf=('\n'.join(pf)+'\n').encode()
                    Path(str(stem)+'.drat.gz').write_bytes(gzip.compress(pf))
                    save(Path(str(stem)+'.json'),dict(cnf_sha256=sha,proof_sha256=hashlib.sha256(pf).hexdigest(),proof_bytes=len(pf),board_sha256=board_sha,**details))
            row.update(status='excluded',certificate=stem.name,check_or_save_s=stamp()-t)
            return dict(status='excluded',branch=branch,infeasible=details.get('infeasible',False))
    if method=='plain':
        c,decode=make(b,cap,guard=deadline is None);out=record('flow',c,decode)
    elif b['kind']=='channel' and b['h']==19:out=tree.channel19(b,cap,record)
    else:
        cut=None;file=P/'certs'/(key+'.master.json')
        if regen and file.exists():cut={int(k):v for k,v in json.loads(file.read_bytes())['cutoffs'].items()}
        out=tree.unit(b,cap,record,cut,lazy_limit=None if deadline is None else deadline-stamp())
    route=out.pop('route',None)
    if route:
        assert cap is None or route['vias']<=cap
        check(b,route['sides'],route['edges'])
        save(P/'routes'/(key+'.json'),route);out.update(upper=route['vias'],witness=key+'.json')
    return dict(**out,stages=stages,seconds=stamp()-start)
def serve(conn):
    import ctypes
    if not ctypes.windll.kernel32.SetProcessAffinityMask(ctypes.c_void_p(-1),ctypes.c_size_t(64)):raise OSError('affinity')
    conn.send('ready')
    while True:
        args=conn.recv()
        if args is None:break
        try:res=evaluate(*args)
        except (Resource,TimeoutError) as e:res=dict(status='limit',reason=str(e))
        except Exception as e:
            import traceback
            res=dict(status='error',reason=traceback.format_exc())
        conn.send(res)

