# Draws the two TreeCap extension figures as TikZ from the raw flat results (no hand-entered numbers).  Claude, 21 Dec 2026.
# usage: python ve_hinh_tikz.py <flat csv> <figures dir>
import csv, math, sys
from pathlib import Path
src, out = Path(sys.argv[1]), Path(sys.argv[2])
rows = [r for r in csv.DictReader(open(src, encoding='utf8')) if r['phase'] == 'main']
NAME = {'tree': 'TreeCap', 'plain': 'Direct SAT', 'ilp': 'ILP'}
STYLE = {'tree': 'draw=tcgreen, line width=1.3pt', 'plain': 'draw=tcblue, line width=1.1pt, dashed', 'ilp': 'draw=tcorange, line width=1.1pt, dash dot'}
times = {m: sorted(float(r['wall_seconds']) for r in rows if r['method'] == m and r['status'] == 'finished' and r['outcome'] in ('optimal', 'infeasible')) for m in NAME}
for m in NAME: assert len({r['board_id'] for r in rows if r['method'] == m}) == 111, m
# numbers stated in the text must come out of the same data
assert [len(times[m]) for m in NAME] == [111, 90, 92], [len(times[m]) for m in NAME]
assert [sum(t <= 1 for t in times[m]) for m in NAME] == [79, 41, 1]
assert [sum(t <= 10 for t in times[m]) for m in NAME] == [106, 70, 50]
assert abs(max(times['tree']) - 17.218) < 0.0006
W, H, T0, T1, YMAX = 10.0, 5.0, 0.1, 300.0, 120
X = lambda t: W * (math.log10(max(t, T0)) - math.log10(T0)) / (math.log10(T1) - math.log10(T0))
Y = lambda n: H * n / YMAX
L = [r'\begin{tikzpicture}[font=\small]']
for n in range(0, YMAX + 1, 30):
    L.append(rf'\draw[black!12] (0,{Y(n):.3f})--({W},{Y(n):.3f}); \node[left] at (0,{Y(n):.3f}) {{{n}}};')
for t in (0.1, 1, 10, 100, 300):
    lab = {0.1: '0.1', 1: '1', 10: '10', 100: '100', 300: '300'}[t]
    L.append(rf'\draw[black!12] ({X(t):.3f},0)--({X(t):.3f},{H}); \draw ({X(t):.3f},0)--({X(t):.3f},-0.08) node[below] {{{lab}}};')
for d in (1, 10, 100):
    for k in range(2, 10):
        if d * k < T1: L.append(rf'\draw ({X(d * k / 10 if d == 1 else d * k / 10 * 1):.3f},0)--++(0,-0.04);'.replace(f'({X(d * k / 10 if d == 1 else d * k / 10 * 1):.3f}', f'({X(d * k / 10):.3f}'))
L.append(rf'\draw (0,0)--({W},0); \draw (0,0)--(0,{H});')
L.append(rf'\node at ({W / 2},-0.85) {{Time (s, log scale)}}; \node[rotate=90] at (-0.95,{H / 2}) {{Settled regions}};')
for m in NAME:
    pts, n = [f'(0,0)'], 0
    for t in times[m]:
        pts.append(f'({X(t):.3f},{Y(n):.3f})'); n += 1; pts.append(f'({X(t):.3f},{Y(n):.3f})')
    pts.append(f'({W},{Y(n):.3f})')
    L.append(rf'\draw[{STYLE[m]}] ' + '--'.join(pts) + ';')
for i, m in enumerate(NAME):
    x = 0.6 + 3.1 * i
    L.append(rf'\draw[{STYLE[m]}] ({x},{H + 0.45})--++(0.8,0); \node[anchor=west] at ({x + 0.9},{H + 0.45}) {{{NAME[m]}}};')
L.append(r'\end{tikzpicture}')
(out / 'realchip_cumulative.tex').write_text('\n'.join(L) + '\n', encoding='utf8')

# Figure: segment bound example.  Columns x = 0..2, rows y = 0 (top) and 1; pins A, B on the H layer of row 0, H blocked at (1,0).
P = lambda x, y: (2.2 * x, -1.6 * y)
S = [r'\begin{tikzpicture}[font=\small]']
for x in range(3):
    S.append(rf'\node[black!55] at ({P(x, 0)[0]},0.75) {{$x={x}$}};')
    for y in range(2): S.append(rf'\fill[black!25] {P(x, y)} circle (1.6pt);')
for y in range(2): S.append(rf'\node[black!55] at (-0.9,{P(0, y)[1]}) {{$y={y}$}};')
S.append(rf'\draw[tcorange, line width=2.2pt] {P(0, 1)}--{P(2, 1)};')
S.append(rf'\draw[tcblue, line width=2.2pt] {P(0, 0)}--{P(0, 1)} {P(2, 0)}--{P(2, 1)};')
bx, by = P(1, 0)
S.append(rf'\draw[tcred, line width=1pt] ({bx - .25},{by - .25}) rectangle ({bx + .25},{by + .25}) ({bx - .25},{by - .25})--({bx + .25},{by + .25}) ({bx - .25},{by + .25})--({bx + .25},{by - .25});')
for v in (P(0, 0), P(0, 1), P(2, 1), P(2, 0)): S.append(rf'\fill[tcred] {v} circle (3.2pt);')
for v, lab in ((P(0, 0), 'A'), (P(2, 0), 'B')): S.append(rf'\draw[tcorange, line width=1.2pt] {v} circle (7pt); \node[font=\bfseries] at ({v[0]},{v[1] + 0.42}) {{{lab}}};')
lx = 6.2
S.append(rf'\draw[tcorange, line width=2.2pt] ({lx},0.3)--++(0.7,0) node[right, black] {{wire on H}};')
S.append(rf'\draw[tcblue, line width=2.2pt] ({lx},-0.2)--++(0.7,0) node[right, black] {{wire on V}};')
S.append(rf'\fill[tcred] ({lx + 0.35},-0.7) circle (3.2pt); \node[right] at ({lx + 0.7},-0.7) {{via}};')
S.append(rf'\draw[tcorange, line width=1.2pt] ({lx + 0.35},-1.2) circle (7pt); \node[right] at ({lx + 0.7},-1.2) {{pins $A$, $B$ on H}};')
S.append(rf'\draw[tcred, line width=1pt] ({lx + .15},-1.9) rectangle ({lx + .55},-1.5) ({lx + .15},-1.9)--({lx + .55},-1.5) ({lx + .15},-1.5)--({lx + .55},-1.9); \node[right] at ({lx + 0.7},-1.7) {{blocked H vertex}};')
S.append(r'\end{tikzpicture}')
(out / 'segment_example.tex').write_text('\n'.join(S) + '\n', encoding='utf8')
print('ok', {m: len(times[m]) for m in NAME})
