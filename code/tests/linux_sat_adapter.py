"""Test-only replacement for unavailable Windows pycard/pysolvers extensions.
Uses real bundled CNF/IDPool and libz3 via its SMT-LIB API, plus a simple
sequential counter. Not the original Glucose solver; no DRAT certificate.
Never import this module in production or benchmark timing runs.
"""
import ctypes as ct, re, sys, types
from pathlib import Path

def install(project):
    # Bypass the Windows-only package initializer, retain pure-Python CNF/IDPool.
    pkg=types.ModuleType('pysat')
    pkg.__path__=[str(Path(project)/'engine/runtime/pysat')]
    sys.modules['pysat']=pkg
    from pysat.formula import CNF
    card=types.ModuleType('pysat.card')
    class EncType: seqcounter=1
    class CardEnc:
        @staticmethod
        def atmost(lits,bound=1,vpool=None,encoding=None):
            xs=list(lits);c=CNF()
            if bound<0:c.append([]);return c
            if bound>=len(xs):return c
            if bound==0:c.extend([[-x] for x in xs]);return c
            prev=[]
            for i,x in enumerate(xs):
                curr=[vpool.id() for _ in range(min(i+1,bound))]
                c.append([-x,curr[0]])
                for j,a in enumerate(prev):
                    c.append([-a,curr[j]])
                    if j+1<len(curr):c.append([-x,-a,curr[j+1]])
                    else:c.append([-x,-a])
                prev=curr
            return c
    card.CardEnc=CardEnc;card.EncType=EncType;sys.modules['pysat.card']=card
    solver_module=types.ModuleType('pysat.solvers')
    lib=ct.CDLL('libz3.so.4')
    for name,typ,args in [('Z3_mk_config',ct.c_void_p,[]),('Z3_mk_context',ct.c_void_p,[ct.c_void_p]),
                         ('Z3_eval_smtlib2_string',ct.c_char_p,[ct.c_void_p,ct.c_char_p]),
                         ('Z3_del_context',None,[ct.c_void_p]),('Z3_del_config',None,[ct.c_void_p])]:
        f=getattr(lib,name);f.restype=typ;f.argtypes=args
    def lit(x):return f'v{x}' if x>0 else f'(not v{-x})'
    class Solver:
        def __init__(self,name='g4',bootstrap_with=None,with_proof=False):
            if with_proof:raise RuntimeError('test adapter does not produce DRAT proofs')
            self.clauses=list(bootstrap_with.clauses if hasattr(bootstrap_with,'clauses') else bootstrap_with or [])
            self.model=None
        def __enter__(self):return self
        def __exit__(self,*exc):pass
        def add_clause(self,c):self.clauses.append(c)
        def solve(self):
            nv=max((abs(x) for row in self.clauses for x in row),default=0)
            cfg=lib.Z3_mk_config();ctx=lib.Z3_mk_context(cfg)
            try:
                data=['(set-option :timeout 30000)']
                data.extend(f'(declare-const v{i} Bool)' for i in range(1,nv+1))
                data.extend('(assert '+ ('false' if not c else lit(c[0]) if len(c)==1 else '(or '+' '.join(map(lit,c))+')')+')' for c in self.clauses)
                data.append('(check-sat)')
                res=lib.Z3_eval_smtlib2_string(ctx,'\n'.join(data).encode()).decode().strip()
                if res=='unsat':self.model=None;return False
                if res!='sat':raise TimeoutError('Z3 test adapter: '+res)
                if nv:
                    ans=lib.Z3_eval_smtlib2_string(ctx,('(get-value ('+' '.join(f'v{i}' for i in range(1,nv+1))+'))').encode()).decode()
                    pairs=re.findall(r'\(v(\d+) (true|false)\)',ans)
                    assert len(pairs)==nv,(len(pairs),nv)
                    self.model=[int(i)*(1 if val=='true' else -1) for i,val in pairs]
                else:self.model=[]
                return True
            finally:lib.Z3_del_context(ctx);lib.Z3_del_config(cfg)
        def get_model(self):return self.model
    solver_module.Solver=Solver;sys.modules['pysat.solvers']=solver_module
