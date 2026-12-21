"""Search for a physical route consisting of trunks and single pinned forks."""
import csv
import json
from pathlib import Path
import sys
import time

from channel import *
from port_bound import port_formula
from pysat.solvers import Solver

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "certificates/supplement"))
import verify_bundle as bundle


def extract(board, detail, model):
    loci, ranks, active, touch, less = detail["geometry"]
    width = len(board["top"])
    sides = [board["top"], board["bottom"], [0]*19, [0]*19]
    edges = set()
    def vertex(x,y,v):
        return 2*(y*width+x)+v
    for net, positions in loci.items():
        vertical = defaultdict(set)
        for part in (0, 1):
            xs = [x for x in positions if touch[net,x][part] in model]
            if not xs:
                continue
            y = sum(bit in model for bit in ranks[net,part])
            for x in xs:
                if x == width:
                    assert sides[3][y] in (0, net)
                    sides[3][y] = net
                else:
                    vertical[x].add(y)
                    edges.add((net,vertex(x,y,0),vertex(x,y,1)))
            for x in range(min(xs),min(max(xs),width-1)):
                edges.add((net,vertex(x,y,0),vertex(x+1,y,0)))
        for x,ys in vertical.items():
            if board["top"][x] == net: ys.add(0)
            if board["bottom"][x] == net: ys.add(18)
            for y in range(min(ys),max(ys)):
                edges.add((net,vertex(x,y,1),vertex(x,y+1,1)))
    return dict(sides=sides, edges=sorted(edges))


def run(case,cap,mode,budget):
    board = bundle.verify_inputs()[case]
    start = time.perf_counter()
    details = {}
    rows = [board["top"], board["bottom"]]
    p,cnf,cost,base = port_formula(rows, [], board["right"], True, True, details)
    cnf.extend(CardEnc.atmost(cost,cap-base,vpool=p,encoding=EncType.seqcounter))
    nets = sorted(n for n in details if isinstance(n,int))
    cnf.extend([[-details[n][1]] for n in nets])
    # One positive excess pays for a single pinned fork.
    for n in nets:
        flags = [details["geometry"][3][n,x] for x in details["geometry"][0][n]]
        both = []
        for a,b in flags:
            f=p.id()
            cnf.extend([[-f,a],[-f,b],[-a,-b,f]])
            both.append(f)
        cnf.extend(CardEnc.atmost(both,1,vpool=p,encoding=EncType.seqcounter))
    rows_index = list(csv.DictReader((ROOT/"channel-endpoints.csv").open()))
    dep = next(r for r in rows_index if r["case"]==case and r["model"]=="grid")
    seed=json.loads((bundle.ROOT/"witnesses"/dep["witness"]).read_bytes())
    width=len(board["top"])
    contacts=defaultdict(set)
    for n,u,v in seed["edges"]:
        if u^v==1:contacts[n,u//2%width].add(u//(2*width))
    for y,n in enumerate(seed["sides"][3]):
        if n:contacts[n,width].add(y)
    core={n for (n,x),ys in contacts.items() if len(ys)>1}
    hints=[]
    loc,ranks,active,touch,_=details["geometry"]
    for n,xs in loc.items():
        ys=sorted(set.union(*(contacts[n,x] for x in xs)))
        first=min(contacts[n,xs[0]])
        ys=[first]+[y for y in ys if y!=first]
        for part,y in enumerate(ys[:2]):
            hints.extend(z if i<y else -z for i,z in enumerate(ranks[n,part]))
            for x in xs:
                z=touch[n,x][part];hints.append(z if y in contacts[n,x] else -z)
    log=ROOT/f"logs/{case}.{cap}.{mode}.jsonl"
    sets = [core,core|{1,3,5,6,19,31,46,52,55,63},set(nets)] if mode=="local" else [set(nets)]
    with Solver(name="cadical195",bootstrap_with=cnf) as solver:
        solver.set_phases(hints)
        for allowed in sets:
            begin=time.perf_counter()
            assumptions=[-details[n][0] for n in nets if n not in allowed]
            answer=None
            while answer is None and time.perf_counter()-begin<budget:
                solver.conf_budget(2000)
                answer=solver.solve_limited(assumptions=assumptions)
            rec=dict(case=case,cap=cap,base=base,allowed=sorted(allowed),seconds=time.perf_counter()-begin,
                     total_seconds=time.perf_counter()-start,answer=str(answer),stats=solver.accum_stats())
            if answer:
                route=extract(board,details,set(solver.get_model()))
                geom=bundle.check(route["sides"],route["edges"],"grid")
                assert geom["height"]==19 and geom["vias"]<=cap
                dest=bundle.ROOT/"witnesses"/f"{case}.{geom['vias']}.r102.json"
                dest.write_text(json.dumps(route,separators=(",",":")))
                bundle.verify_route({case:board},dest.name,case,bundle.hashlib.sha256(dest.read_bytes()).hexdigest(),"grid",geom)
                rec.update(witness=dest.name,geometry=geom)
            with log.open("a") as f: print(json.dumps(rec),file=f)
            print(case,cap,len(allowed),answer,rec["seconds"],flush=True)
            if answer:break

if __name__=="__main__":
    run(sys.argv[1],int(sys.argv[2]),sys.argv[3],float(sys.argv[4]))
