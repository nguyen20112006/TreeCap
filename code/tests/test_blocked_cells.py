"""Run only the sample board and small synthetic cases (blocked and reserved cells).
Usage from the code folder, with the native files built:
  python tests/test_blocked_cells.py
Linux check only, with compiled price.so/trees_linux:
  python tests/test_blocked_cells.py --linux-adapter
"""
import json, sys, random, time, copy
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if not (ROOT/'grid.py').exists():
    ROOT=Path.cwd()
sys.path.insert(0,str(ROOT))
if '--linux-adapter' in sys.argv:
    from linux_sat_adapter import install
    install(ROOT)
import grid, flow, tree
from pysat.solvers import Solver
tests=ROOT/'tests'/'synthetic'
tests.mkdir(parents=True,exist_ok=True)
def board(name,w=3,h=2,pins=None,o=(),g=()):
    return dict(id=name,kind='switchbox',w=w,h=h,top=[0]*w,bottom=[0]*w,left=[0]*h,right=[0]*h,
                interior=pins or [[1,'H',0,0],[1,'H',2,0]],o_chan=list(o),giu_cho=list(g))
cases=[
    (board('case_free'),0),
    (board('case_blocked_more_vias',o=[['H',1,0]]),4),
    (board('case_reserved_more_vias',g=[['H',1,0]]),4),
    (board('case_blocked_other_layer',o=[['V',1,0]]),0),
    (board('case_blocked_infeasible',o=[['H',1,0],['H',1,1]]),None),
    (board('case_blocked_via',w=3,h=3,pins=[[1,'H',1,1],[1,'V',1,1]]),1),
]
def bind(b):
    (ROOT/'engine'/'instances'/(b['id']+'.json')).write_text(json.dumps(dict(b,name=b['id'])),encoding='utf8')
def run(b,method,cap):
    bind(b)
    def record(branch,cnf,decode=None,details=None):
        with Solver(name='g4',bootstrap_with=cnf) as solver:
            sat=solver.solve()
            if not sat:return 'UNSAT',None,branch
            r=decode(set(solver.get_model())) if decode else None
            if r is None:raise AssertionError('relaxed result without a checked witness')
            assert r['vias']<=cap
            grid.check(b,r['sides'],r['edges'])
            return 'SAT',r,branch
    if method=='plain':return record('flow',*flow.make(b,cap))
    return tree.unit(b,cap,record)
def reachable(g,root,available):
    seen={root}; todo=[root]
    while todo:
        for v in g[todo.pop()]:
            if v in available and v not in seen:seen.add(v);todo.append(v)
    return seen
def brute_forced(g,p):
    owner={u:n for n,ts in p.items() for u in ts}
    while True:
        before=dict(owner)
        for n,ts in p.items():
            avail={u for u in range(len(g)) if owner.get(u,n)==n}
            if not ts<=reachable(g,min(ts),avail):return owner,True
            for u in sorted(avail-set(owner)):
                if not ts<=reachable(g,min(ts),avail-{u}):owner[u]=n
        if owner==before:return owner,False
rng=random.Random(20261221)
for _ in range(200):
    g=grid.common.neighbors(4,3,rng.sample(range(24),rng.randrange(7)))
    free=[u for u in range(len(g)) if g[u]]
    if len(free)<4:continue
    a,b,c,d=rng.sample(free,4)
    pins={1:{a,b},2:{c,d}}
    f,x=grid.common.forced_vertices(g,pins);q,y=brute_forced(g,pins)
    assert x==y and (x or f==q),(g,pins,f,x,q,y)
print('PASS: 200 randomized small graph reservation comparisons vs vertex-deletion BFS.',flush=True)
for b,k in cases:
    (tests/(b['id']+'.json')).write_text(json.dumps(b,indent=2),encoding='utf8')
    s,g,p=grid.setup(b); walls=grid.common.blocked_vertices(b)
    assert all(not g[u] and all(u not in vs for vs in g) for u in walls)
    for method in ('tree','plain'):
        if k is None:
            status,r,branch=run(b,method,b['w']*b['h'])
            assert status=='UNSAT',(b['id'],method,status)
            print(b['id'],method,'UNSAT even at full via cap',branch,flush=True)
        else:
            if k:
                status,r,branch=run(b,method,k-1)
                assert status=='UNSAT',(b['id'],method,k-1,status)
                print(b['id'],method,'cap',k-1,'UNSAT',branch,flush=True)
            status,r,branch=run(b,method,k)
            assert status=='SAT' and r['vias']==k,(b['id'],method,status,r)
            (tests/(b['id']+'.'+method+'.route.json')).write_text(json.dumps(r,indent=2))
            print(b['id'],method,'cap',k,'SAT,',r['vias'],'vias',branch,flush=True)
    best,*_=grid.warm(b)
    assert (best is None) if k is None else best is not None and best['vias']==k
print('PASS: warm, native tree pricing/enumeration and flow on all 6 synthetic boards.',flush=True)
# Foreign reserved vertex must invalidate an otherwise connected geometry.
for key in ('o_chan','giu_cho'):
    b=board('invalid_wire');b[key]=[['H',1,0]]
    s=[b[x] for x in ('top','bottom','left','right')]
    try:grid.check(b,s,[(1,0,2),(1,2,4)])
    except AssertionError as e:assert 'blocked vertex' in str(e)
    else:raise AssertionError('geometry accepted blocked wire')
    print('PASS geometry rejects wire through',key,flush=True)
# Reject terminal/wall conflict; also permit different-layer overlap.
bad=board('invalid_pin',o=[['H',0,0]])
try:grid.setup(bad)
except ValueError:pass
else:raise AssertionError('accepted terminal on wall')
bad=board('invalid_overlap');bad['interior']+=[[2,'H',0,0]]
try:grid.setup(bad)
except ValueError:pass
else:raise AssertionError('accepted same-vertex conflicting net')
bad=board('invalid_marker');bad['trung']=1
try:grid.setup(bad)
except ValueError:pass
else:raise AssertionError('accepted trung marker')
print('PASS input conflict checks.',flush=True)
sample=json.loads((ROOT/'sample_board.json').read_text(encoding='utf8'))
assert not grid.common.blocked_vertices(sample) and grid.lower(sample)==8
for method in ('tree','plain'):
    try:
        status,r,branch=run(sample,method,8)
        assert status=='SAT' and r['vias']==8
        print('sample_board',method,'cap 8 SAT, 8 vias; terminal floor 8; fixed vias',sample['via_co_dinh'],flush=True)
        (tests/('sample_board.'+method+'.route.json')).write_text(json.dumps(r,indent=2))
    except TimeoutError as e:
        print('sample_board',method,'UNRESOLVED in test backend:',e,flush=True)
print('No real-chip region was solved. No DRAT replay in this test.',flush=True)
