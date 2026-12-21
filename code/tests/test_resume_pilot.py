"""Integration test, runs ONLY four training boards. Linux portable variant."""
import json,os,signal,subprocess,sys,time,tempfile,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def cmd(out,seconds='45',count='4'):
    return [sys.executable,'-u',str(ROOT/'run_experiment.py'),'--mode','pilot','--portable',
            '--pilot-count',count,'--seconds',seconds,'--out',str(out)]
def main():
    if os.name=='nt':raise SystemExit('Use Windows native pilot manually; this automated interruption test is Linux-only.')
    out=Path(sys.argv[1]) if len(sys.argv)>1 else Path(tempfile.mkdtemp(prefix='treecap-resume-'))
    out.mkdir(parents=True,exist_ok=True)
    p=subprocess.Popen(cmd(out),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    try:
        end=time.monotonic()+20
        saved={}
        while time.monotonic()<end and p.poll() is None:
            files=list((out/'jobs').glob('*/result.json'))
            if files and len(files)<12:
                p.send_signal(signal.SIGINT);break
            time.sleep(.02)
        log,_=p.communicate(timeout=20)
    finally:
        if p.poll() is None:p.kill();p.wait()
    print(log,end='')
    assert p.returncode==130,p.returncode
    saved={f:hashlib.sha256(f.read_bytes()).hexdigest() for f in (out/'jobs').glob('*/result.json')}
    assert 0<len(saved)<12,len(saved)
    interrupted=list((out/'jobs').glob('*/attempt_*/interrupted.json'))
    assert interrupted,'no interrupted attempt'
    print(f'PASS interruption after {len(saved)} terminal record(s); interrupted attempts={len(interrupted)}')
    subprocess.run(cmd(out),check=True)
    rows=[json.loads(line) for line in (out/'ket_qua_goc.jsonl').read_text().splitlines()]
    assert len(rows)==12 and len({r['id'] for r in rows})==12
    assert all(r['status']=='finished' and r['pilot_expected_match'] for r in rows),rows
    assert all(hashlib.sha256(f.read_bytes()).hexdigest()==v for f,v in saved.items())
    count=len((out/'launch_log.jsonl').read_text().splitlines())
    subprocess.run(cmd(out),check=True)
    assert len((out/'launch_log.jsonl').read_text().splitlines())==count
    print('PASS resume: 12 unique correct terminal records, previous results byte-identical; third launch starts 0 tasks')
    return 0
if __name__=='__main__':raise SystemExit(main())
