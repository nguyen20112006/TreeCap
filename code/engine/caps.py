# TreeCap research artifact
# Reserved-layer routing benchmarks
"""Pin-attachment footprints, unary excess costs, and single-net obstruction lemmas."""
from common import *
from pysat.formula import CNF,IDPool
from pysat.solvers import Solver
from pysat.card import CardEnc,EncType
from itertools import combinations
from collections import defaultdict
import subprocess, ctypes as ct, time

BOXES=[('Luk-frame',23,16,46),('Detour-frame',23,15,50),('More-difficult',22,15,53),
       ('Luk-dense',15,19,38),('NPGS48',19,19,59)]

class Domain:
    def __init__(self,w,h,pins,foreign):
        self.w,self.h,self.pins,self.wall=w,h,sorted(pins),set(foreign)
        self.size=w*h*2
        self.lib=ct.CDLL(str(ROOT/'build'/('price.dll' if os.name=='nt' else 'price.so')))
        self.terms=(ct.c_int*len(pins))(*self.pins)
        # The old cap=20 saturates at 21, which can understate an exact
        # floor when walls force large detours. Increase up to all via sites.
        bound=min(20,w*h)
        self.floor=self.price(set(),bound)[0]
        while self.floor>bound and bound<w*h:
            bound=min(w*h,max(bound+1,2*bound))
            self.floor=self.price(set(),bound)[0]
        if self.floor>w*h:
            raise ValueError('single-net domain disconnected')

    def price(self,blocked,cap,witness=False):
        buf=bytearray(self.size)
        for u in self.wall|blocked:buf[u]=1
        out=bytearray(self.size)
        buf_type=ct.c_ubyte*self.size
        val=self.lib.price(self.w,self.h,len(self.pins),self.terms,buf_type.from_buffer(buf),
                           cap,buf_type.from_buffer(out) if witness else None)
        return val,{u for u,bit in enumerate(out) if bit}

    def patterns(self,limit,timeout=35):
        command=[self.w,self.h,limit,len(self.pins),len(self.wall),*self.pins,*sorted(self.wall)]
        proc=subprocess.run([ROOT/'build'/('trees.exe' if os.name=='nt' else 'trees_linux')],input=' '.join(map(str,command))+'\n',
                            capture_output=True,text=True,check=True,timeout=timeout)
        lines=proc.stdout.splitlines()
        assert len(lines)==int(lines[0])+1
        return [list(map(int,l.split())) for l in lines[1:]]

def make(case,w,h,cap,cutoffs=None):
    board_data=data(case)
    interior=interior_records(board_data)
    # Both listed trees and the price oracle receive the full fixed pin set.
    # frame also rejects resizing clips with fixed interior coordinates.
    ts=terminals(frame(case,w,h,board=board_data),interior)
    walls=blocked_vertices(board_data,w,h)
    validate_pins(board_data,ts,walls)
    forced,bad=forced_vertices(neighbors(w,h,walls),ts)
    cnf=CNF(); p=IDPool(); cost={};opts={}; high={}; owner={}
    if bad:
        cnf.append([])
        return {},cnf,p,cost,opts,high,owner,0
    dom={n:Domain(w,h,pins,walls|{u for u,k in forced.items() if k!=n}) for n,pins in sorted(ts.items())}
    slack=cap-sum(d.floor for d in dom.values())
    if slack<0:
        cnf.append([])
        return dom,cnf,p,cost,opts,high,owner,slack
    for n,d in dom.items():
        delta=1 if case=='NPGS48' else min(slack,2)
        rows=[]
        cut=d.floor-1
        for attempt in ([cutoffs[n]] if cutoffs is not None else range(d.floor+delta,d.floor-2,-1)):
            if attempt<d.floor:
                cut=d.floor-1;break
            try:
                rows=d.patterns(attempt,600 if cutoffs is not None else 35);cut=attempt;break
            except subprocess.TimeoutExpired:
                if cutoffs is not None:raise
                continue
        fs=[]
        for j in range(1,slack+1):
            cost[n,j]=p.id()
            if j>1:cnf.append([-cost[n,j],cost[n,j-1]])
        for c,*cells in rows:
            f=p.id(); fs.append(f);opts[f]=(n,c,cells)
            if c>d.floor:cnf.append([-f,cost[n,c-d.floor]])
            for u in cells:
                if u in forced: continue
                if (n,u) not in owner:owner[n,u]=p.id()
                cnf.append([-f,owner[n,u]])
        high[n]=p.id();fs.append(high[n])
        if cut>=d.floor+slack:cnf.append([-high[n]])
        elif cut>=d.floor:cnf.append([-high[n],cost[n,cut+1-d.floor]])
        cnf.append(fs)
    by=defaultdict(list)
    for (n,u),v in owner.items():by[u].append(v)
    for vs in by.values():
        cnf.extend(CardEnc.atmost(vs,1,vpool=p,encoding=EncType.seqcounter))
    if cost:cnf.extend(CardEnc.atmost(list(cost.values()),slack,vpool=p,encoding=EncType.seqcounter))
    return dom,cnf,p,cost,opts,high,owner,slack

def run(case,w,h,cap,limit=3600):
    start=time.perf_counter();key=f'{case}.{w}x{h}.{cap}.trees'
    dom,cnf,p,cost,opts,high,owner,slack=make(case,w,h,cap)
    nbase=len(cnf.clauses);built=time.perf_counter()-start
    lemmas=[];contested=set();status='LIMIT'
    def add(cl):
        cnf.append(cl);solver.add_clause(cl)
    with Solver(name='g4',bootstrap_with=cnf) as solver:
        while time.perf_counter()-start<limit:
            if not solver.solve():
                status='UNSAT';break
            pos=set(solver.get_model()); chosen={}
            for f in opts:
                if f in pos:chosen[opts[f][0]]=f
            occupied={u:(n,f) for n,f in chosen.items() for u in opts[f][2]}
            claimed={}; progress=False
            for n,d in dom.items():
                if n in chosen:continue
                budget=d.floor+sum(cost[n,i] in pos for i in range(1,slack+1))
                obstacles={u for u,(k,f) in occupied.items() if k!=n and u not in d.wall}
                unavailable={u for k,u in contested if k==n and owner[n,u] not in pos}
                blocked=obstacles|unavailable
                val,route=d.price(blocked,budget,True)
                if val>budget:
                    # Shrink witness set geometrically, then forbid that obstruction at this budget.
                    for batch in (32,8,2,1):
                        arr=sorted(blocked)
                        for i in range(0,len(arr),batch):
                            trial=blocked-set(arr[i:i+batch])
                            if d.price(trial,budget)[0]>budget:blocked=trial
                    cl=[]
                    if budget<d.floor+slack:cl.append(cost[n,budget-d.floor+1])
                    reasons=[]
                    for u in sorted(blocked):
                        if u in unavailable:
                            cl.append(owner[n,u]);reasons.append([u,n,owner[n,u]])
                        else:
                            k,f=occupied[u]
                            # A positive owner variable excludes this vertex for every other net.
                            if (k,u) in owner:
                                cl.append(-owner[k,u]);reasons.append([u,k,-owner[k,u]])
                            else:raise AssertionError('unexpected forced blocker')
                    cl=list(dict.fromkeys(cl))
                    # A contested net can use u only if its owner flag is set. Explicit patterns
                    # also obey this implication at such cells, so the lemma is unconditional.
                    add(cl);lemmas.append(dict(net=n,budget=budget,reasons=reasons,clause=cl))
                    progress=True;break
                for u in route:
                    if u in claimed:
                        k=claimed[u]
                        for other in (k,n):
                            if (other,u) not in owner:owner[other,u]=p.id()
                            contested.add((other,u))
                        add([-owner[n,u],-owner[k,u]])
                        progress=True;break
                    claimed[u]=n
                if progress:break
            if not progress:
                status='SAT';break
    elapsed=time.perf_counter()-start
    if status=='UNSAT':
        prefix=ROOT/'proofs'/key
        cnf.to_file(str(prefix)+'.cnf')
        with Solver(name='g4',bootstrap_with=cnf,with_proof=True) as prover:
            assert prover.solve() is False
            proof=prover.get_proof() or []
            if not proof or proof[-1]!='0':proof.append('0')
            Path(str(prefix)+'.drat').write_text('\n'.join(proof)+'\n',encoding='ascii')
        dump(Path(str(prefix)+'.lemmas.json'),lemmas)
    rec=dict(case=case,width=w,height=h,cap=cap,method='trees',status=status,seconds=elapsed,
             limit=limit,build=built,solver='Glucose4',clauses=len(cnf.clauses),base_clauses=nbase,
             variables=cnf.nv,lemmas=len(lemmas),patterns=len(opts),floors={n:d.floor for n,d in dom.items()})
    dump(ROOT/'raw'/(key+'.json'),rec);print(key,status,elapsed,flush=True)

if __name__=='__main__':
    for idx in map(int,sys.argv[1:]):run(*BOXES[idx])

