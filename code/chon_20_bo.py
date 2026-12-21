"""Copy to project root, run with original bo_112_day_du.json; no solving."""
from pathlib import Path
import json, random, sys
import grid
boards=json.loads(Path(sys.argv[1] if len(sys.argv)>1 else 'bo_112_day_du.json').read_text(encoding='utf8'))
valid=[]; invalid=[]
for b in boards:
    try:grid.setup(b)
    except ValueError as e:invalid.append((b['id'],str(e)))
    else:valid.append(b['id'])
chosen=random.Random(20261221).sample(sorted(valid),20)
print(f'Input representable: {len(valid)}/{len(boards)}; invalid: {invalid}')
print('\n'.join(chosen))
