"""Direct Boolean unit flow from a root to each sink, sharing ownership and via bits."""
from grid import *
from pysat.formula import CNF,IDPool
from pysat.card import CardEnc,EncType
from itertools import combinations
class Resource(Exception):pass
def make(b,cap,guard=True):
    s,g,term=setup(b);w,h=b['w'],b['h'];real=len(g)
    walls=common.blocked_vertices(b)
    g=[v[:] for v in g]
    nets={n:set(v) for n,v in term.items()};special={}
    if b['kind']=='channel':
        for side,key in enumerate(['left','right']):
            for n in b[key]:
                u=len(g); candidates=[2*(y*w+side*(w-1)) for y in range(h)]
                g.append(candidates);special[u]=n,side
                for v in candidates:g[v].append(u)
                nets.setdefault(n,set()).add(u)
    demands=sum(len(v)-1 for v in nets.values())
    if guard and demands*sum(map(len,g))>150000:raise Resource('commodity-arc guard')
    p=IDPool();c=CNF()
    def amo(xs):
        if len(xs)>1:c.extend(CardEnc.atmost(xs,1,vpool=p,encoding=EncType.seqcounter))
    own={(n,u):p.id() for n in nets for u in range(real)}
    for u in range(real):amo([own[n,u] for n in nets])
    for n,ts in term.items():c.extend([[own[n,u]] for u in ts])
    # No blocked layer vertex may be owned, and setup has removed all its arcs.
    # Keep original indexing so existing edge IDs and via cardinality stay stable.
    for u in sorted(walls):
        c.extend([[-own[n,u]] for n in nets])
    vias=[p.id() for _ in range(w*h)]
    if cap is not None and cap<len(vias):
        if cap<0:c.append([])
        else:c.extend(CardEnc.atmost(vias,cap,vpool=p,encoding=EncType.seqcounter))
    selected={}
    for u,(n,_) in special.items():
        opts=[]
        for v in g[u]:
            f=selected[u,v]=p.id();opts.append(f);c.append([-f,own[n,v]])
        c.append(opts);amo(opts)
    flows=[]
    for n,ts in sorted(nets.items()):
        root=min(ts)
        allowed=[u for u in range(len(g)) if u<real or special[u][0]==n]
        for sink in sorted(ts-{root}):
            inn=defaultdict(list);out=defaultdict(list);arcs={}
            for u in allowed:
                if u==sink:continue
                for v in g[u]:
                    if v==root or (v>=real and special[v][0]!=n):continue
                    f=arcs[u,v]=p.id();out[u].append(f);inn[v].append(f)
                    for z in (u,v):
                        if z<real:c.append([-f,own[n,z]])
                    if max(u,v)>=real:c.append([-f,selected[max(u,v),min(u,v)]])
                    elif (u^1)==v:c.append([-f,vias[u//2]])
            for u in allowed:
                a,d=inn[u],out[u]
                amo(a);amo(d)
                if u==root:c.append(d)
                elif u==sink:c.append(a)
                else:
                    c.extend([[-f]+d for f in a])
                    c.extend([[-f]+a for f in d])
            flows.append((n,arcs))
    if guard and sum(map(len,c.clauses))>2000000:raise Resource('literal guard')
    def decode(pos):
        sides=[x[:] for x in s]
        for (u,v),f in selected.items():
            if f in pos:
                n,side=special[u];sides[side+2][v//(2*w)]=n
        e=defaultdict(set)
        for n,arcs in flows:
            e[n].update((u,v) for (u,v),f in arcs.items() if f in pos and max(u,v)<real)
        # SAT can add disconnected circulations. Keep only the root component.
        edges=[]
        for n,vs in common.terminals(sides,common.interior_records(b)).items():
            adj=defaultdict(set)
            for u,v in e[n]:adj[u].add(v);adj[v].add(u)
            todo=[min(vs)];seen=set(todo)
            while todo:
                for v in adj[todo.pop()]-seen:seen.add(v);todo.append(v)
            edges+=prune(g,n,[(u,v) for u,v in e[n] if u in seen],vs)
        return dict(sides=sides,edges=edges,**check(b,sides,edges),**route_input(b))
    return c,decode
