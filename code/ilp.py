"""Exact minimum-via MILP, on the fixed switchbox graph from grid.setup.

Official backend: OR-Tools MPSolver HIGHS. SciPy HiGHS is only a portable
verification backend (same variable/row definitions, not timing-comparable).
"""
import math
import time
from collections import defaultdict
import grid

class Disconnected(Exception):
    pass

class OrtoolsModel:
    def __init__(self):
        from ortools.linear_solver import pywraplp
        self.api=pywraplp
        self.s=pywraplp.Solver.CreateSolver("HIGHS")
        if self.s is None:raise RuntimeError('OR-Tools HIGHS backend unavailable')
        if not self.s.SetNumThreads(1):raise RuntimeError('HIGHS refused single-thread setting')
        self.obj=self.s.Objective()
        self.obj.SetMinimization()
        self.variables=[]
    def var(self, binary=False, cost=0, fixed=False):
        lb=1.0 if fixed else 0.0
        v=(self.s.IntVar if binary else self.s.NumVar)(lb,1.0,'')
        i=len(self.variables);self.variables.append(v)
        if cost:self.obj.SetCoefficient(v,float(cost))
        return i
    def row(self, coefficients, lo=-math.inf, hi=math.inf):
        c=self.s.RowConstraint(-self.s.infinity() if lo==-math.inf else lo,self.s.infinity() if hi==math.inf else hi,'')
        for i,a in coefficients:c.SetCoefficient(self.variables[i],float(a))
    def solve(self,limit):
        self.s.SetTimeLimit(max(1,int(limit*1000)))
        api=self.api.Solver
        r=self.s.Solve()
        status={api.OPTIMAL:'optimal',api.FEASIBLE:'feasible',api.INFEASIBLE:'infeasible',
                api.NOT_SOLVED:'not_solved',api.ABNORMAL:'abnormal',api.UNBOUNDED:'unbounded',
                api.MODEL_INVALID:'model_invalid'}.get(r,f'unknown_{r}')
        vals=None;value=None;bound=None
        if status in ('optimal','feasible'):
            vals=[v.solution_value() for v in self.variables];value=self.obj.Value()
        if status in ('optimal','feasible'):
            v=self.obj.BestBound()
            if math.isfinite(v):bound=v
        return dict(status=status,values=vals,objective=value,best_bound=bound,
                    backend=self.s.SolverVersion(),variables=self.s.NumVariables(),constraints=self.s.NumConstraints())

class ScipyModel:
    """Test-only compiler to the same MILP rows."""
    def __init__(self):
        self.lb=[];self.cost=[];self.integrality=[];self.rr=[];self.cc=[];self.data=[];self.lo=[];self.hi=[]
    def var(self,binary=False,cost=0,fixed=False):
        i=len(self.lb);self.lb.append(int(fixed));self.cost.append(cost);self.integrality.append(int(binary));return i
    def row(self,coefficients,lo=-math.inf,hi=math.inf):
        r=len(self.lo);self.lo.append(lo);self.hi.append(hi)
        for i,a in coefficients:self.rr.append(r);self.cc.append(i);self.data.append(a)
    def solve(self,limit):
        import numpy as np
        from scipy.optimize import milp, Bounds, LinearConstraint
        from scipy.sparse import coo_array
        import warnings
        n=len(self.lb);m=len(self.lo)
        A=coo_array((np.asarray(self.data,dtype=float),(np.asarray(self.rr,dtype=np.int32),np.asarray(self.cc,dtype=np.int32))),shape=(m,n)).tocsc()
        with warnings.catch_warnings():
            warnings.filterwarnings('ignore',message='Unrecognized options detected')
            r=milp(np.asarray(self.cost,dtype=float),integrality=np.asarray(self.integrality),
                bounds=Bounds(self.lb,np.ones(n)),constraints=LinearConstraint(A,self.lo,self.hi),
                options=dict(time_limit=max(0.001,limit),mip_rel_gap=0.0,threads=1))
        status={0:'optimal',1:'feasible' if r.x is not None else 'not_solved',2:'infeasible',3:'unbounded',4:'abnormal'}[r.status]
        bound=getattr(r,'mip_dual_bound',None)
        return dict(status=status,values=r.x,objective=r.fun,best_bound=float(bound) if bound is not None and math.isfinite(bound) else None,
                    backend='SciPy HiGHS (portable testing only)',variables=n,constraints=m,solver_message=str(r.message))

def component(graph,root,allowed):
    visited={root};todo=[root]
    while todo:
        for v in graph[todo.pop()]:
            if v in allowed and v not in visited:
                visited.add(v);todo.append(v)
    return visited

def build(board,model):
    if board['kind']!='switchbox':
        raise ValueError('ILP baseline implemented for fixed switchboxes, not selectable channel exits')
    sides,g,pins=grid.setup(board)
    walls=grid.common.blocked_vertices(board)
    terminal_owner={u:n for n,ts in pins.items() for u in ts}
    claims=defaultdict(list); activation={}; objective=[]
    for n,ts in sorted(pins.items()):
        root=min(ts)
        allowed={u for u in range(len(g)) if u not in walls and terminal_owner.get(u,n)==n}
        allowed=component(g,root,allowed)
        if not ts<=allowed:raise Disconnected(f'net {n}: terminals disconnected after removing foreign pins and walls')
        # A singleton has no demand, but its terminal must still be reserved.
        if len(ts)==1:allowed=set(ts)
        vs=sorted(allowed)
        own={u:model.var(binary=True,fixed=u in ts) for u in vs}
        for u,y in own.items():claims[u].append(y)
        E=[(u,v) for u in vs for v in g[u] if u<v and v in allowed]
        activation[n]={}
        for u,v in E:
            via=(u^1)==v
            # Wire activations can be continuous; only via activations and
            # ownership must be binary. A used wire lies between owned vertices.
            x=model.var(binary=via,cost=int(via))
            activation[n][u,v]=x
            if via:objective.append(x)
            model.row([(x,1),(own[u],-1)],hi=0)
            model.row([(x,1),(own[v],-1)],hi=0)
        # One continuous unit flow per sink, sharing x and y among sinks.
        # Each commodity has its own capacities: sharing an edge is free.
        for sink in sorted(ts-{root}):
            balance=defaultdict(list)
            for u,v in E:
                uv=model.var() if u!=sink and v!=root else None
                vu=model.var() if v!=sink and u!=root else None
                row=[(activation[n][u,v],-1)]
                if uv is not None:
                    row.append((uv,1));balance[u].append((uv,1));balance[v].append((uv,-1))
                if vu is not None:
                    row.append((vu,1));balance[v].append((vu,1));balance[u].append((vu,-1))
                if len(row)>1:model.row(row,hi=0)
            for u in vs:
                d=int(u==root)-int(u==sink)
                model.row(balance[u],lo=d,hi=d)
    for variables in claims.values():
        if len(variables)>1:model.row([(y,1) for y in variables],hi=1)
    # Same valid pin-orientation lower bound as the other methods.
    floor=grid.lower(board)
    if floor:model.row([(x,1) for x in objective],lo=floor)
    return sides,g,pins,activation

def solve(board,seconds=300,backend='ortools'):
    start=time.monotonic()
    if backend not in ('ortools','scipy'):raise ValueError('unknown backend')
    Model=OrtoolsModel if backend=='ortools' else ScipyModel
    m=Model()
    try:sides,g,pins,activation=build(board,m)
    except Disconnected as e:
        return dict(status='infeasible',reason=str(e),backend=backend,via=None,route=None,
                    best_bound=None,seconds=time.monotonic()-start,proof_status='graph_disconnect')
    build_s=time.monotonic()-start
    if not pins:
        route=dict(sides=sides,edges=[],**grid.check(board,sides,[]),**grid.route_input(board))
        return dict(status='optimal',via=0,route=route,best_bound=0,backend=backend,build_s=build_s,seconds=time.monotonic()-start,proof_status='empty_instance')
    if seconds<=build_s:return dict(status='not_solved',reason='build budget exhausted',build_s=build_s,backend=backend,via=None,route=None,best_bound=None,seconds=build_s)
    res=m.solve(seconds-build_s)
    vals=res.pop('values');status=res['status'];route=None;via=None
    if status in ('optimal','feasible'):
        if vals is None:raise RuntimeError('solver returned no solution vector')
        edges=[]
        for n,ts in sorted(pins.items()):
            E=[(u,v) for (u,v),x in activation[n].items() if vals[x]>1e-7]
            adj=defaultdict(list)
            for u,v in E:adj[u].append(v);adj[v].append(u)
            reached=component(adj,min(ts),set(adj)|ts)
            if not ts<=reached:raise RuntimeError('MILP decode disconnected (numerical tolerance)')
            edges.extend(grid.prune(g,n,[(u,v) for u,v in E if u in reached],ts))
        route=dict(sides=sides,edges=sorted(edges),**grid.check(board,sides,edges),**grid.route_input(board))
        via=route['vias']
        if res['objective'] is None or via>res['objective']+1e-5:
            raise RuntimeError('checked route exceeds MILP objective')
        if status=='optimal' and abs(via-res['objective'])>1e-5:
            raise RuntimeError('checked route disagrees with optimal MILP objective')
    return dict(**res,via=via,route=route,build_s=build_s,seconds=time.monotonic()-start,
                proof_status='solver_status_only' if status in ('optimal','infeasible') else 'not_proved')
