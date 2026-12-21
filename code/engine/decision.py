"""Full-grid necessary conditions for the 174-column, 19-track Deutsch board.

Partition the original cap-295 port relaxation by its high-cost flags.
The selected net gets a representation through two excess contacts.
Other nets can still be omitted. All calls are one-worker decisions.
"""
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import time

from channel import *
from forks import ROOT, bundle, port_formula
from pysat.solvers import Solver

FOCUS = (24, 30, 20, 8, 31, 6, 46, 45)


def tier_two(n, rows, p, cnf, details, cost):
    loci, ranks, active, touch, less = details["geometry"]
    xs = loci[n]
    lo, hi = xs[0], xs[-1]
    assert lo < hi < len(rows[0])
    extra, omitted = details[n]
    high = p.id()
    cost.append(high)
    cnf.append([-high, omitted])
    use = p.id()
    cnf.extend([[-use,omitted],[-use,-high],[-omitted,high,use]])

    def both(a,b):
        z=p.id()
        cnf.extend([[-z,a],[-z,b],[-a,-b,z]])
        return z

    # Each new component is an optional contiguous interval on a single row.
    span, attached = {}, {}
    live = [use,p.id(),p.id()]
    for j in (1,2):cnf.append([-live[j],live[j-1]])
    for j in range(3):
        key=(n,2+j)
        rank=ranks[key]=[p.id() for _ in range(18)]
        for a,b in zip(rank,rank[1:]):cnf.append([-b,a])
        seen=prev=None
        for x in range(lo,hi+1):
            bit=span[j,x]=p.id()
            cnf.append([-bit,live[j]])
            if prev is None:
                seen=bit
            else:
                cnf.append([-seen,prev,-bit])
                z=p.id()
                cnf.extend([[-seen,z],[-bit,z],[-z,seen,bit]])
                seen=z
            for k,other in active[x].items():
                cnf.append([-bit,-other,less(key,k),less(k,key)])
            active[x][key]=bit
            prev=bit
    for x in range(lo,hi+1):cnf.append([-use]+[span[j,x] for j in range(3)])

    forks=defaultdict(list)
    for x in xs:
        flags=attached[x]=[p.id() for j in range(3)]
        cnf.append([-use]+flags)
        for j,f in enumerate(flags):cnf.append([-f,span[j,x]])
        for i,j in combinations(range(3),2):forks[i,j].append(both(flags[i],flags[j]))
        touch[n,x].extend(flags)
    cnf.append([-use,attached[xs[0]][0]])
    for j in range(3):
        cnf.append([-live[2]]+[f for pair,fs in forks.items() if j in pair for f in fs])
    # Two H components meet a common V component. Intersect their row spans
    # at a column; clamping the meeting column to the global pin span preserves
    # intersection since each H component of a pruned two-H tree has a pin arm.
    meetings=[both(span[0,x],span[1,x]) for x in range(lo,hi+1)]
    cnf.append([-live[1],live[2]]+meetings)
    for x,(a,b) in enumerate(zip(*rows)):
        if a==b or n not in (a,b):continue
        for i,f in enumerate(touch.get((a,x),[])):
            for j,g in enumerate(touch.get((b,x),[])):
                if (a==n and i>=2) or (b==n and j>=2):
                    cnf.append([-f,-g,less((a,i),(b,j))])
    return high


def build(case, extra_nets, cap=295):
    board=bundle.verify_inputs()["DDE174"]
    rows=[board["top"],board["bottom"]]
    assert not board["left"] and not board["right"]
    details={}
    p,cnf,cost,base=port_formula(rows,[],[],True,True,details)
    nets=sorted(n for n in details if isinstance(n,int))
    locus,_,_,touch,_=details["geometry"]
    # At one excess there can be just one shared pinned column: two
    # distinct shared contacts would already spend at least two extras.
    for n in nets:
        duplicates=[]
        for x in locus[n]:
            a,b=touch[n,x]
            f=p.id()
            cnf.extend([[-f,a],[-f,b],[-a,-b,f]])
            duplicates.append(f)
        cnf.extend(CardEnc.atmost(duplicates,1,vpool=p,encoding=EncType.seqcounter))
    refine=sorted(set(extra_nets) | ({int(case)} if case.isdigit() else set()))
    high={n:tier_two(n,rows,p,cnf,details,cost) for n in refine}
    if case=="outside":
        cnf.append([details[n][1] for n in nets if n not in FOCUS])
    elif case=="trunks-forks":
        cnf.extend([[-details[n][1]] for n in nets])
    elif case.isdigit():
        cnf.append([details[int(case)][1]])
    elif case!="unpartitioned":
        raise ValueError(case)
    cnf.extend(CardEnc.atmost(cost,cap-base,vpool=p,encoding=EncType.seqcounter))
    return cnf, details, high


def trial(case, refine, cap, limit, prove):
    tag=f"DDE174.{cap}.{case}"+("."+("-".join(map(str,refine))) if refine else "")
    out=ROOT/"logs"
    start=time.perf_counter()
    cnf,details,high=build(case,refine,cap)
    built=time.perf_counter()
    with Solver(name="cadical195",bootstrap_with=cnf,with_proof=prove) as sv:
        ans=None
        while ans is None and time.perf_counter()-built < limit:
            sv.conf_budget(5000)
            ans=sv.solve_limited()
        rec=dict(case=case,cap=cap,refine=refine,variables=cnf.nv,clauses=len(cnf.clauses),
                 build_seconds=built-start,solve_seconds=time.perf_counter()-built,
                 status={None:"LIMIT",True:"RELAXED_SAT",False:"UNSAT_UNCHECKED"}[ans],
                 stats=sv.accum_stats(),proof_requested=prove)
        if ans:
            vals=set(sv.get_model())
            rec["excess"]={n:sum(v in vals for v in flags)+int(high.get(n) in vals)
                           for n,flags in details.items() if isinstance(n,int) and flags[0] in vals}
        if ans is False and prove:
            import pysolvers
            dest=ROOT/"proofs"/tag
            cnf.to_file(str(dest)+".cnf")
            pysolvers.flushpr(sv.solver.prfp)
            proof=sv.solver.prfile
            proof.seek(0)
            with open(str(dest)+".drat","wb") as f:shutil.copyfileobj(proof,f)
            rec["formula"]=dest.name+".cnf"
            rec["proof"]=dest.name+".drat"
    with (out/(tag+".runs.jsonl")).open("a") as f:print(json.dumps(rec),file=f)
    print(tag,rec["status"],round(rec["solve_seconds"],2),rec.get("excess",{}),flush=True)
    return rec

if __name__=="__main__":
    case=sys.argv[1]
    refinements=[int(x) for x in sys.argv[2].split(",") if x!="-"]
    trial(case,refinements,int(sys.argv[3]),float(sys.argv[4]),"--proof" in sys.argv)
