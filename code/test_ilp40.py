"""Only tests the training fixture; no real boards. 40 independent expectations."""
import argparse,json,os,time,hashlib
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
def one(args):
    b,expected,backend,seconds=args
    import ilp
    try:
        r=ilp.solve(b,seconds,backend)
        actual=r['via'] if r['status']=='optimal' else 'khong di duoc' if r['status']=='infeasible' else r['status']
        return dict(id=b['id'],expected=expected,actual=actual,passed=actual==expected,**r)
    except Exception as e:
        import traceback
        return dict(id=b['id'],expected=expected,passed=False,status='error',reason=traceback.format_exc())
def main():
    p=argparse.ArgumentParser();p.add_argument('--backend',choices=['ortools','scipy'],default='ortools')
    p.add_argument('--seconds',type=float,default=300);p.add_argument('--workers',type=int,default=1)
    p.add_argument('--out',default='ket_qua_ilp40.jsonl');a=p.parse_args()
    for k in ['OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS']:os.environ[k]='1'
    fixture=json.loads(Path(__file__).with_name('bo_tap_40.json').read_text(encoding='utf8'))
    args=[(r['bo'],r['dap_an'],a.backend,a.seconds) for r in fixture]
    count=0;start=time.monotonic()
    with open(a.out,'w',encoding='utf8') as f, ProcessPoolExecutor(max_workers=a.workers) as pool:
        for r in pool.map(one,args):
            f.write(json.dumps(r,ensure_ascii=False,allow_nan=False)+'\n');f.flush();os.fsync(f.fileno())
            count+=r['passed'];print(r['id'],r['expected'],r.get('actual',r['status']),r['passed'],flush=True)
    result=Path(a.out)
    receipt=dict(backend=a.backend,passed=count,total=len(args),
        fixture_sha256=hashlib.sha256(Path(__file__).with_name('bo_tap_40.json').read_bytes()).hexdigest(),
        ilp_sha256=hashlib.sha256(Path(__file__).with_name('ilp.py').read_bytes()).hexdigest(),
        result_sha256=hashlib.sha256(result.read_bytes()).hexdigest())
    from benchmark_worker import atomic_json
    atomic_json(result.with_suffix('.qualification.json'),receipt)
    print(f'{count}/{len(args)} PASS, {time.monotonic()-start:.2f} s')
    return 0 if count==len(args) else 1
if __name__=='__main__':raise SystemExit(main())
