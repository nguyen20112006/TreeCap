"""Tìm số via ít nhất của một bo: python -X utf8 chay.py bo_mau.json [tree|plain] [giây tối đa]
tree = TreeCap, plain = mô hình SAT trực tiếp. Mỗi lần thử một ngân sách, tăng dần từ cận dưới."""
import json, os, sys, time
from pathlib import Path
import trial, grid
b = json.loads(Path(sys.argv[1]).read_text(encoding='utf8')); m = sys.argv[2] if len(sys.argv) > 2 else 'tree'; limit = float(sys.argv[3]) if len(sys.argv) > 3 else 60; t = time.time()
(trial.P / 'engine/instances' / (b['id'] + '.json')).write_text(json.dumps(dict(b, name=b['id'])), encoding='utf8') 
try: cap = grid.lower(b)
except ValueError as e:
    print('KHÔNG BIỂU DIỄN ĐƯỢC:', e, flush=True)
    sys.exit(2)
print(b['id'], 'cận dưới theo đầu nối', cap, flush=True); sure = True
while time.time() - t < limit and cap <= b['w']*b['h']:
    try: r = trial.evaluate(b, m, cap, f"{b['id']}.{cap}.{m}")
    except (trial.Resource, TimeoutError) as e: print('ngân sách', cap, 'DỪNG', e); break
    print('ngân sách', cap, {'excluded': 'không đi được, có chứng minh', 'route': 'đi được'}.get(r['status'], r['status']), round(time.time() - t, 2), 'giây', flush=True)
    if r['status'] == 'route': print('SỐ VIA ÍT NHẤT' if sure else 'TÌM ĐƯỢC', r['upper'], '+ via cố định lên lớp 2:', b.get('via_co_dinh', 0)); break
    if r.get('infeasible') or (r['status']=='excluded' and cap==b['w']*b['h']): print('BO KHÔNG THỂ ĐI DÂY'); break
    sure &= r['status'] == 'excluded'; cap += 1
else: print('HẾT GIỜ')
sys.stdout.flush(); os._exit(0)