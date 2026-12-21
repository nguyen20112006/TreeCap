"""Drivers for frozen R97/R102 algorithms. Only input binding, budgets and witness capture differ."""
from grid import *
from flow import Resource
import types,inspect,subprocess,ctypes
from pysat.formula import CNF,IDPool
from pysat.card import CardEnc,EncType
from pysat.solvers import Solver
from itertools import combinations
# Unused in caps.py; load the unchanged algorithm without importing the optional CP solver.
caps=types.ModuleType('caps')
exec(compile((P/'engine/caps.py').read_text().replace('from ortools.sat.python import cp_model',''),str(P/'engine/caps.py'),'exec'),caps.__dict__)
import nothread
caps.subprocess=types.SimpleNamespace(run=nothread.run,TimeoutExpired=subprocess.TimeoutExpired)  # no reader threads
from port_bound import port_formula
import channel
dec=types.ModuleType('decision')
src=(P/'engine/decision.py').read_text().split('def trial(')[0]
exec(src.replace('from forks import ROOT, bundle, port_formula','from port_bound import port_formula'),dec.__dict__)
def contradiction(floors,cap):
    # Projection of geometry onto mandatory contact units, or onto an impossible reservation.
    c=CNF();pool=IDPool();bits=[pool.id() for _ in range(sum(floors))]
    c.extend([[x] for x in bits])
    if cap<0 or not bits:c.append([])
    else:c.extend(CardEnc.atmost(bits,cap,vpool=pool,encoding=EncType.seqcounter))
    return c
def unit(b,cap,run,precut=None,lazy_limit=None):
    s,g,p=setup(b);w,h=b['w'],b['h']
    if any((1<<len(ts))*len(g)>3000000 for ts in p.values()):raise Resource('Steiner subset table guard')
    # Preserve the exact reservation/floor calculations. The standalone make()
    # expects a nonnegative slack; the paper returns earlier on a negative one.
    owners,bad=common.forced_vertices(g,p)
    if bad:
        c=CNF();c.append([]);return run('reservation-disconnect',c,None,{'infeasible':True})
    walls=common.blocked_vertices(b)
    # Formula generation reloads the instance. Require the same fixed geometry.
    manifest=common.data(b['id'])
    if (common.frame(b['id'],w,h,board=manifest)!=s or
            common.terminals(s,common.interior_records(manifest))!=p or
            common.blocked_vertices(manifest,w,h)!=walls or manifest.get('trung',0)):
        raise ValueError('instance manifest does not match decision input')
    floors={n:caps.Domain(w,h,ts,walls|{u for u,k in owners.items() if k!=n}).floor for n,ts in p.items()}
    if cap<sum(floors.values()):return run('floors',contradiction(floors.values(),cap),None)
    original=caps.Domain.patterns
    used={n:floors[n]-1 for n in floors}
    def timed(self,cut,timeout=35):
        rows=original(self,cut,timeout=30 if precut is not None else 0.35)
        used[next(n for n,ts in p.items() if ts==set(self.pins))]=cut
        return rows
    caps.Domain.patterns=timed
    code=(P/'engine/caps.py').read_text().split('def run(case,w,h,cap,limit=3600):')[1].split('    elapsed=')[0]
    code=code.replace('make(case,w,h,cap)','make(case,w,h,cap,cutoffs=precut)').replace("status='SAT';break","status='SAT';break")
    env={**caps.__dict__,'precut':precut}
    exec('def instrument(case,w,h,cap,limit):'+code+'    return locals()\n',env)
    try:v=env['instrument'](b['id'],w,h,cap,(5 if precut is None else 120) if lazy_limit is None else max(0.001,lazy_limit))
    finally:caps.Domain.patterns=original
    if v['status']=='LIMIT':raise TimeoutError('lazy master')
    def decode(pos):
        # The captured result is from the final lazy master, before its separate proof solve.
        cells=defaultdict(set)
        for u,(n,_) in v['occupied'].items():cells[n].add(u)
        for u,n in v['claimed'].items():cells[n].add(u)
        es=[]
        for n,ts in p.items():
            vs=cells[n]
            es+=prune(g,n,[(u,z) for u in vs for z in g[u] if z in vs],ts)
        r=check(b,s,es);assert r['vias']<=cap
        return dict(sides=s,edges=es,**r,**route_input(b))
    return run('master',v['cnf'],decode,{'cutoffs':used,'lemmas':v['lemmas'],'patterns':len(v['opts'])})
def channel19(b,cap,run):
    from collections import defaultdict
    rows=[b['top'],b['bottom']];w=b['w'];h=19
    def loci(n):
        xs=[x for x in range(w) if n in (rows[0][x],rows[1][x])]
        return ([-1] if n in b['left'] else [])+xs+([w] if n in b['right'] else [])
    ns=sorted(set(sum(rows,[])+b['left']+b['right'])-{0});ls={n:loci(n) for n in ns}
    for x in range(w):
        # Physical left or right exit at this column alone need not use a horizontal wire.
        cross=[n for n,xs in ls.items() if len(xs)>1 and min(xs)<=x<=max(xs)]
        if len(cross)>h:
            return run('overfull-column',contradiction([len(cross)],h),None,{'x':x,'nets':cross,'height':h,'infeasible':True})
    base=lower(b)
    if cap<base:return run('ports-floor',contradiction([base],cap),None)
    dec.bundle=types.SimpleNamespace(verify_inputs=lambda:{'DDE174':b})
    side=bool(b['left'] or b['right'])
    def build(branch):
        if not side:return dec.build(branch,[],cap)[:2]
        detail={}
        p,c,cost,base2=port_formula(rows,b['left'],b['right'],False,False,detail)
        assert base==base2
        c.extend(CardEnc.atmost(cost,cap-base,vpool=p,encoding=EncType.seqcounter))
        return c,detail
    def decode(d,pos):
        loc,ranks,active,touch,less=d['geometry']
        sides=[*rows,[0]*h,[0]*h];es=set()
        for n,xs in loc.items():
            vert=defaultdict(set)
            if n in d:
                if d[n][1] in pos:return
                for j in (0,1):
                    pts=[x for x in xs if touch[n,x][j] in pos]
                    if not pts:continue
                    y=sum(f in pos for f in ranks[n,j])
                    for x in pts:
                        xx=max(0,min(w-1,x));u=2*(y*w+xx)
                        if x!=xx:
                            if sides[2+(x==w)][y] not in (0,n):return
                            sides[2+(x==w)][y]=n
                        else:vert[x].add(y);es.add((n,u,u+1))
                    for x in range(max(min(pts),0),min(max(pts),w-1)):
                        u=2*(y*w+x);es.add((n,u,u+2))
            for x in xs:
                if 0<=x<w:
                    if rows[0][x]==n:vert[x].add(0)
                    if rows[1][x]==n:vert[x].add(h-1)
            for x,ys in vert.items():
                for y in range(min(ys),max(ys)):
                    u=2*(y*w+x)+1;es.add((n,u,u+2*w))
        try:r=check(b,sides,sorted(es))
        except AssertionError:return
        if r['vias']<=cap:return dict(sides=sides,edges=sorted(es),**r)
    c,d=build('unpartitioned')
    out=run('unpartitioned',c,lambda pos:decode(d,pos))
    if out['status']!='RELAXED' or side:return out
    # A route probe with all omissions disabled. Its UNSAT never raises a bound.
    probe=c.copy()
    for n in d:
        if isinstance(n,int):probe.append([-d[n][1]])
    with Solver(name='g4',bootstrap_with=probe) as solver:
        if solver.solve():
            r=decode(d,set(solver.get_model()))
            if r is not None:return dict(status='route',route=r)
    picked=[n for n in dec.FOCUS if n in d]
    answers=[]
    for name in ['trunks-forks','outside',*map(str,picked)]:
        c,d=build(name);a=run(name,c,None)
        answers.append(a)
        if a['status']!='excluded':return dict(status='RELAXED')
    return dict(status='excluded',cover=[x['branch'] for x in answers])

