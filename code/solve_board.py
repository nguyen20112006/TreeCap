"""Find the minimum number of vias for one region:
    python -X utf8 solve_board.py sample_board.json [tree|plain] [max seconds]
tree = TreeCap, plain = direct SAT model. Each trial tests one via budget, rising from the lower bound."""
import json, os, sys, time
from pathlib import Path
import trial, grid
b = json.loads(Path(sys.argv[1]).read_text(encoding='utf8')); m = sys.argv[2] if len(sys.argv) > 2 else 'tree'; limit = float(sys.argv[3]) if len(sys.argv) > 3 else 60; t = time.time()
(trial.P / 'engine/instances' / (b['id'] + '.json')).write_text(json.dumps(dict(b, name=b['id'])), encoding='utf8')
try: cap = grid.lower(b)
except ValueError as e:
    print('NOT REPRESENTABLE:', e, flush=True)
    sys.exit(2)
print(b['id'], 'lower bound from pins', cap, flush=True); sure = True
while time.time() - t < limit and cap <= b['w']*b['h']:
    try: r = trial.evaluate(b, m, cap, f"{b['id']}.{cap}.{m}")
    except (trial.Resource, TimeoutError) as e: print('budget', cap, 'STOPPED', e); break
    print('budget', cap, {'excluded': 'not routable, with proof', 'route': 'routable'}.get(r['status'], r['status']), round(time.time() - t, 2), 's', flush=True)
    if r['status'] == 'route': print('MINIMUM VIAS' if sure else 'FOUND', r['upper'], '+ fixed vias up to layer 2:', b.get('via_co_dinh', 0)); break
    if r.get('infeasible') or (r['status']=='excluded' and cap==b['w']*b['h']): print('REGION CANNOT BE ROUTED'); break
    sure &= r['status'] == 'excluded'; cap += 1
else: print('TIME LIMIT')
sys.stdout.flush(); os._exit(0)
