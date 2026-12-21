# TreeCap research artifact
# Reserved-layer routing benchmarks
"""Independent unit-edge geometry verifier. Coordinates start at the top left; H=even, V=odd."""
import json
from collections import defaultdict
from pathlib import Path

def board(sides,interior=()):
    a,b,l,r=sides
    w,h=len(a),len(l)
    if w <= 0 or h <= 0 or len(b)!=w or len(r)!=h:
        raise ValueError('inconsistent board side dimensions')
    if not isinstance(interior,(list,tuple)):
        raise ValueError('interior must be a list of pin records')
    pins=defaultdict(set)
    owners={}
    # Independent vertex reconstruction; do not call common.terminals.
    def add(n,v):
        if v in owners and owners[v]!=n:
            raise ValueError(f'conflicting terminal owners at vertex {v}')
        owners[v]=n
        pins[n].add(v)
    for row,ids in [(a,[2*x+1 for x in range(w)]),(b,[2*((h-1)*w+x)+1 for x in range(w)]),
                    (l,[2*y*w for y in range(h)]),(r,[2*((y+1)*w-1) for y in range(h)])]:
        for n,v in zip(row,ids,strict=True):
            if n:add(n,v)
    for record in interior:
        if not isinstance(record,(list,tuple)) or len(record)!=4:
            raise ValueError(f'invalid interior pin record: {record!r}')
        n,layer,x,y=record
        if type(n) is not int or n<=0:
            raise ValueError(f'interior net must be a positive integer: {n!r}')
        if layer not in ('H','V','N','D'):
            raise ValueError(f'invalid interior pin layer: {layer!r}')
        if (type(x) is not int or type(y) is not int or
                not 0<=x<w or not 0<=y<h):
            raise ValueError(f'interior pin outside frame: {record!r}')
        # H/N even; V/D odd. Use a separate coordinate expression.
        v=2*w*y+2*x+int(layer in ('V','D'))
        add(n,v)
    if interior and any(type(n) is not int or n<=0 for n in pins):
        raise ValueError('boards with interior pins require positive integer net labels')
    return w,h,pins

def _walls(w,h,o_chan,giu_cho):
    blocked=set()
    for records in (o_chan,giu_cho):
        if not isinstance(records,(list,tuple)):
            raise ValueError('blocked records must be a list')
        for record in records:
            if not isinstance(record,(list,tuple)) or len(record)!=3:
                raise ValueError(f'invalid blocked vertex: {record!r}')
            layer,x,y=record
            if (layer not in ('H','V','N','D') or type(x) is not int or type(y) is not int
                    or not 0<=x<w or not 0<=y<h):
                raise ValueError(f'invalid blocked vertex: {record!r}')
            blocked.add(2*w*y+2*x+int(layer in ('V','D')))
    return blocked

def check(sides,edges,model="grid",interior=(),o_chan=(),giu_cho=()):
    if (interior or o_chan or giu_cho) and model != "grid":
        raise ValueError('interior pins currently supported only for the grid model')
    w,h,pins=board(sides,interior)
    walls=_walls(w,h,o_chan,giu_cho)
    if any(v in walls for vs in pins.values() for v in vs):
        raise ValueError('unrepresentable: terminal at blocked/reserved vertex')
    owned={}
    adjacency=defaultdict(lambda:defaultdict(set))
    rows=defaultdict(set)
    cuts=defaultdict(set)
    length=vias=0
    for n,vs in pins.items():
        for v in vs: owned[v]=n
    for n,u,v in edges:
        assert n in pins and 0<=u<2*w*h and 0<=v<2*w*h and u!=v
        for z in (u,v):
            if z in walls:
                raise AssertionError(("blocked vertex",z,n))
            assert owned.setdefault(z,n)==n,("short",z,n)
        x,y=(u//2)%w,(u//2)//w
        xx,yy=(v//2)%w,(v//2)//w
        if u%2!=v%2:
            assert (x,y)==(xx,yy); vias+=1
        elif u%2:
            assert x==xx and abs(y-yy)==1;length+=1
        else:
            assert y==yy and abs(x-xx)==1;length+=1
            cuts[n,min(x,xx)].add(y);rows[n].add(y)
        g=adjacency[n]
        assert v not in g[u]
        g[u].add(v);g[v].add(u)
    for n,vs in pins.items():
        g=adjacency[n];todo=[min(vs)];seen=set(todo)
        while todo:
            for v in g[todo.pop()]:
                if v not in seen:seen.add(v);todo.append(v)
        assert vs|set(g)==seen,("disconnected",n)
    if model in ("fixed","restricted"):
        for side in sides[2:]:
            labels=[n for n in side if n];assert len(labels)==len(set(labels))
            for y,n in enumerate(side):
                if n:rows[n].add(y)
        for n,vs in pins.items():
            xs=[v//2%w for v in vs]
            for x in range(w-1):
                assert len(cuts[n,x])==int(min(xs)<=x<max(xs))
        if model=="fixed":assert all(len(s)<=1 for s in rows.values())
    return dict(vias=vias,length=length,nets=len(pins),width=w,height=h)

def save(name,sides,edges,model="grid",interior=(),o_chan=(),giu_cho=()):
    edges=sorted([n,min(u,v),max(u,v)] for n,u,v in edges)
    result=check(sides,edges,model,interior=interior,o_chan=o_chan,giu_cho=giu_cho)
    record=dict(sides=sides,edges=edges,model=model,**result)
    if interior:
        record['interior']=[list(pin) for pin in interior]
    if o_chan:record["o_chan"]=[list(v) for v in o_chan]
    if giu_cho:record["giu_cho"]=[list(v) for v in giu_cho]
    Path('routes',name+'.json').write_text(json.dumps(record,separators=(',',':')))
    return result

def read(name):
    return json.loads(Path("inputs",name+".json").read_text())
