"""Shared physical model, constructive warm start, and geometry validation."""
from pathlib import Path
from collections import defaultdict
import sys,time,random,heapq,json
P=Path(__file__).resolve().parent
sys.path[:0]=[str(P/'engine'),str(P/'engine/runtime')]
import geometry,common
def setup(b):
    h=b['h']
    s=[b['top'],b['bottom'],*([b['left'],b['right']] if b['kind']=='switchbox' else [[0]*h,[0]*h])]
    if [len(row) for row in s] != [b['w'],b['w'],h,h]:
        raise ValueError('board dimensions do not match side lists')
    walls=common.blocked_vertices(b)
    pins=common.terminals(s,common.interior_records(b))
    common.validate_pins(b,pins,walls)
    graph=common.neighbors(b['w'],h,walls)
    return s,graph,pins
def check(b,s,edges):
    assert s[:2]==[b['top'],b['bottom']]
    for idx,key in [(2,'left'),(3,'right')]:
        assert len(s[idx])==b['h']
        if b['kind']=='switchbox':assert s[idx]==b[key]
        else:assert sorted(x for x in s[idx] if x)==sorted(b[key])
    # Rebuild required interior pins independently in geometry, not from
    # a solver-provided list of pins or from the route itself.
    if b.get('trung',0):
        raise ValueError('unrepresentable: conflicting terminal locations (trung)')
    return geometry.check(s,edges,interior=common.interior_records(b),
                          o_chan=b.get('o_chan',[]),giu_cho=b.get('giu_cho',[]))
def route_input(b):
    """Bind witnesses to their required pins and both categories of permanent walls."""
    return {key:b[key] for key in ('interior','o_chan','giu_cho') if key in b}

def lower(b):
    s,g,p=setup(b);w=b['w']
    if b['kind']=='channel':
        return sum(len(xs) for n in set(b['top']+b['bottom'])-{0} if (len(xs:={i for i in range(w) if n in (s[0][i],s[1][i])})>1 or n in b['left']+b['right']))
    total=0
    for pins in p.values():
        v={u//2%w for u in pins if u%2};h={u//(2*w) for u in pins if not u%2}
        total+=len(v)+len(h)-1 if v and h else (len(v|h) if len(v|h)>1 else 0)
    return total
def prune(graph,n,edges,pins):
    # Zero-cost wires before contacts; delete nonterminal leaves.
    parent={}
    def root(u):
        while u in parent:
            u=parent[u]
        return u
    adj=defaultdict(set)
    for u,v in sorted(set((min(u,v),max(u,v)) for u,v in edges),key=lambda uv:((uv[0]^1)==uv[1],uv)):
        a,b=root(u),root(v)
        if a!=b:
            parent[a]=b;adj[u].add(v);adj[v].add(u)
    todo=[u for u in adj if len(adj[u])==1 and u not in pins]
    while todo:
        u=todo.pop()
        if not adj[u]:continue
        v=adj[u].pop();adj[v].remove(u)
        if len(adj[v])==1 and v not in pins:todo.append(v)
    return [(n,u,v) for u in adj for v in adj[u] if u<v]
def warm(b):
    s,g,p=setup(b);t=time.perf_counter();end=t+2
    interior=common.interior_records(b)
    rng=random.Random(110);best=None;tries=0
    for attempt in range(32):
        if time.perf_counter()>end:break
        tries+=1
        sides=[x[:] for x in s]
        if b['kind']=='channel':
            for side,labels in zip(sides[2:],[b['left'],b['right']]):
                if len(labels)>len(side):return None,tries,time.perf_counter()-t
                for y,n in zip(rng.sample(range(len(side)),len(labels)),labels):side[y]=n
        pins=common.terminals(sides,interior);owns={u:n for n,vs in pins.items() for u in vs}
        order=list(pins)
        if attempt:rng.shuffle(order)
        result=[]
        for n in order:
            vs=pins[n];active={min(vs)};edges=[]
            while not vs<=active:
                q=[(0,u) for u in active];heapq.heapify(q);dist={u:0 for u in active};prev={};goal=None
                while q:
                    d,u=heapq.heappop(q)
                    if u in vs-active:goal=u;break
                    if d!=dist[u]:continue
                    for v in g[u]:
                        nd=d+1+((u^1)==v)*len(g)
                        if owns.get(v,n)==n and nd<dist.get(v,10**20):
                            dist[v]=nd;prev[v]=u;heapq.heappush(q,(nd,v))
                if goal is None:break
                while goal not in active:
                    active.add(goal);v=prev[goal];edges.append((goal,v));goal=v
                if time.perf_counter()>end:break
            if not vs<=active:break
            owns.update({u:n for u in active})
            result+=prune(g,n,edges,vs)
        else:
            stat=check(b,sides,result)
            if best is None or stat['vias']<best['vias']:
                best=dict(sides=sides,edges=result,**stat)
                best.update(route_input(b))
            if best['vias']==lower(b):break
    return best,tries,time.perf_counter()-t

