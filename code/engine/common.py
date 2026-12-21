# TreeCap research artifact
# Shared layer and coordinate conventions.
"""Input conventions, reproducible bundle paths and board indexing."""
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
for name in ('build', 'proofs', 'routes', 'raw'):
    (ROOT / name).mkdir(exist_ok=True)

def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def dump(path, obj):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True), encoding='utf-8')

def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def data(case):
    name={'Luk-frame':'SW1','Detour-frame':'Detour'}.get(case,case)
    board=read(ROOT/'instances'/(name+'.json'))
    return {**board, 'sides':[board[key] for key in ('top','bottom','left','right')]}

def interior_records(board):
    """Optional fixed-access pins [net, "H"|"V", x, y]; only switchboxes."""
    records = board.get('interior', [])
    if not isinstance(records, (list, tuple)):
        raise ValueError('interior must be a list of pin records')
    if records and board.get('kind') != 'switchbox':
        raise ValueError('interior pins currently supported only for switchbox')
    return records

def obstacle_records(board):
    """Permanent unavailable layer vertices; singleton nets have no routing demand."""
    records = []
    for key in ('o_chan', 'giu_cho'):
        rows = board.get(key, [])
        if not isinstance(rows, (list, tuple)):
            raise ValueError(f'{key} must be a list')
        records.extend(rows)
    if records and board.get('kind') != 'switchbox':
        raise ValueError('fixed obstacles currently supported only for switchbox')
    return records

def blocked_vertices(board, w=None, h=None):
    w = board['w'] if w is None else w
    h = board['h'] if h is None else h
    layers = {'H': 0, 'N': 0, 'V': 1, 'D': 1}
    walls = set()
    for record in obstacle_records(board):
        if not isinstance(record, (list, tuple)) or len(record) != 3:
            raise ValueError(f'invalid blocked vertex: {record!r}')
        layer, x, y = record
        if (not isinstance(layer, str) or layer not in layers or
                type(x) is not int or type(y) is not int or
                not (0 <= x < w and 0 <= y < h)):
            raise ValueError(f'invalid blocked vertex: {record!r}')
        walls.add(2*(y*w+x)+layers[layer])
    return walls

def validate_pins(board, pins, walls):
    if board.get('trung', 0):
        raise ValueError('unrepresentable: conflicting terminal locations (trung)')
    overlap = {u for vs in pins.values() for u in vs} & set(walls)
    if overlap:
        raise ValueError(f'unrepresentable: terminals at reserved vertices {sorted(overlap)}')

def frame(case, w, h, board=None):
    if board is None:
        board = data(case)
    sides = board['sides']
    # Coordinates/access are bound to the physical clip, not resizable.
    if interior_records(board) or obstacle_records(board):
        if ([len(row) for row in sides] != [w, w, h, h] or
                board.get('w', w) != w or board.get('h', h) != h):
            raise ValueError('cannot resize a frame with fixed interior pins or obstacles')
    out = []
    for row, size in zip(sides, [w, w, h, h], strict=True):
        assert not any(row[size:])
        out.append((row + [0] * size)[:size])
    return out

def terminals(sides, interior=()):
    top, bottom, left, right = sides
    w, h = len(top), len(left)
    if w <= 0 or h <= 0 or len(bottom) != w or len(right) != h:
        raise ValueError('inconsistent board side dimensions')
    if not isinstance(interior, (list, tuple)):
        raise ValueError('interior must be a list of pin records')
    pins, owners = {}, {}

    def add(n, u):
        # Identical records for the same net are set duplicates, not new pins.
        if u in owners and owners[u] != n:
            raise ValueError(f'conflicting terminal owners at vertex {u}')
        owners[u] = n
        pins.setdefault(n, set()).add(u)

    for seq, start, step in [(top, 1, 2), (bottom, 2*w*(h-1)+1, 2),
                             (left, 0, 2*w), (right, 2*(w-1), 2*w)]:
        for i, n in enumerate(seq):
            if n:
                add(n, start + i*step)
    # Native layer names H/V; N/D are aliases from the standalone checker.
    layer_ids = {'H': 0, 'N': 0, 'V': 1, 'D': 1}
    for record in interior:
        if not isinstance(record, (list, tuple)) or len(record) != 4:
            raise ValueError(f'invalid interior pin record: {record!r}')
        n, layer, x, y = record
        if type(n) is not int or n <= 0:
            raise ValueError(f'interior net must be a positive integer: {n!r}')
        if not isinstance(layer, str) or layer not in layer_ids:
            raise ValueError(f'invalid interior pin layer: {layer!r}')
        if (type(x) is not int or type(y) is not int or
                not (0 <= x < w and 0 <= y < h)):
            raise ValueError(f'interior pin outside frame: {record!r}')
        add(n, 2*(y*w+x)+layer_ids[layer])
    if interior and any(type(n) is not int or n <= 0 for n in pins):
        raise ValueError('boards with interior pins require positive integer net labels')
    return pins

def neighbors(w, h, blocked=()):
    blocked = set(blocked)
    graph = []
    for u in range(2*w*h):
        cell, layer = divmod(u, 2)
        y, x = divmod(cell, w)
        pos, size, stride = (y, h, 2*w) if layer else (x, w, 2)
        graph.append([u^1] + ([u-stride] if pos else []) +
                     ([u+stride] if pos+1<size else []))
    return [[] if u in blocked else [v for v in vs if v not in blocked]
            for u, vs in enumerate(graph)]

def forced_vertices(graph, pins):
    """Fixed point of single-vertex separators of terminal sets.
    Root DFS at a terminal. For each DFS child containing a terminal,
    low[child] >= discovery[parent] forces the parent (unless already owned).
    No dependency on NetworkX; disconnected terminals signal infeasibility.
    """
    owner = {u: n for n, terms in pins.items() for u in terms}
    changed = True
    while changed:
        changed = False
        for n, ts in pins.items():
            root = min(ts)
            tin = {root: 0}; low = {root: 0}; count = {root: 1}
            parent = {root: None}
            forced = set()
            stack = [(root, iter(graph[root]))]
            while stack:
                u, edges = stack[-1]
                v = next(edges, None)
                if v is None:
                    stack.pop()
                    par = parent[u]
                    if par is not None:
                        low[par] = min(low[par], low[u])
                        count[par] += count[u]
                        if count[u] and low[u] >= tin[par] and par not in owner:
                            forced.add(par)
                    continue
                if owner.get(v, n) != n or v == parent[u]:
                    continue
                if v in tin:
                    low[u] = min(low[u], tin[v])
                else:
                    parent[v] = u
                    tin[v] = low[v] = len(tin)
                    count[v] = int(v in ts)
                    stack.append((v, iter(graph[v])))
            if not ts <= tin.keys():
                return owner, True
            for u in sorted(forced):
                owner[u] = n
                changed = True
    return owner, False

def pinned_cpu():
    import ctypes
    k = ctypes.windll.kernel32
    mask = ctypes.c_size_t()
    system = ctypes.c_size_t()
    handle = ctypes.c_void_p(-1)
    if not k.GetProcessAffinityMask(handle,ctypes.byref(mask),ctypes.byref(system)):
        raise OSError('affinity')
    chosen = mask.value & -mask.value
    if not k.SetProcessAffinityMask(handle,ctypes.c_size_t(chosen)):
        raise OSError('set affinity')
    return chosen

