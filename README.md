# TreeCap: certified minimum-via routing for two-layer switchboxes and channels

Code and data for the article *TreeCap: Certified Minimum-Via Routing for Two-Layer Switchboxes and Channels* by Hoàng Chí Nguyên (FPT University, Hanoi, Vietnam; Asia University, Taichung, Taiwan), submitted to *Integration, the VLSI Journal*.

TreeCap decides whether a two-layer routing region can be routed within a given via budget. A positive answer comes with a route that a geometric checker accepts; a negative answer comes with a DRAT proof that `drat-trim` replays, or with an arithmetic bound. This repository holds the version with interior pins, blocked cells and exact single-net prices, and the real-chip study of Section 8 of the article.

## Contents

| Path | What it is |
|---|---|
| `code/tree.py`, `code/trial.py`, `code/grid.py` | TreeCap and the direct SAT model on the two-layer grid |
| `code/ilp.py`, `code/flow.py` | Integer program (OR-Tools 9.15 with HiGHS) |
| `code/engine/instances.zip` | Test and practice instances; unzip into `code/engine/instances/` before running |
| `code/engine/` | Tree enumeration (`trees.cpp`), exact single-net prices (`price.cpp`) and the cap decision |
| `code/check_routes.py` | Independent route checker (directions, blocked vertices, disjointness, connectivity, via count) |
| `code/run_experiment.py`, `code/benchmark_worker.py`, `code/process_guard.py` | Experiment runner: one pinned CPU, 2 GiB and 300 s per run, Windows Job Objects |
| `code/select_sample.py` | Draws the locked sample (seed 20261221) from the region table |
| `code/boards_112.json` | The 112 locked regions; one is unrepresentable, 111 are solved |
| `code/repeat_boards_20.txt` | The 20 regions drawn for the repeated runs |
| `code/tests/` | Unit tests and small generated boards |
| `results/locked_sample_112.csv` | Locked sample list, SHA-256 `4207e1cd3522285ba0ad70ea76f50beda94c341d84f1b4b51f857e51ad0b7a78` |
| `results/flat_results.csv` | One row per run (513 runs): status, outcome, vias, bounds, times, memory, proof status |
| `figures/draw_figures.py` | Draws Figures 3 and 8 of the article as TikZ from `flat_results.csv` and checks the numbers quoted in the text |

File names and program messages were translated into English after the experiments; the code and data files are otherwise unchanged (`code/boards_112.json`, `code/boards_40.json` and the result files have the same SHA-256 as in the runs). Some keys inside the data files are short Vietnamese words and are kept so that the hashes still match:

| Key | Meaning |
|---|---|
| `o_chan` | blocked cells |
| `giu_cho` | cells reserved for a one-pin net |
| `via_co_dinh` | fixed vias up to metal 2, added to the reported count |
| `bo`, `dap_an` | region and expected answer (ILP qualification set) |
| `rong`, `cao`, `dau_noi`, `doan` | width, height, pins and segments (route checker input) |

The region table of 1,362 regions that `select_sample.py` reads is available from the author on request.

## Requirements

* Python 3.12
* `python-sat` 1.9 (Glucose and CaDiCaL), `ortools` 9.15
* A C++17 compiler to build `code/engine/price.cpp` as a shared library (`engine/build/price.dll` or `price.so`) and `code/engine/trees.cpp` as an executable (`engine/build/trees.exe` or `trees_linux`)
* `drat-trim` from https://github.com/marijnheule/drat-trim, placed at `code/engine/drat-trim.exe`

The official runner requires Windows, because it limits memory and CPU with Job Objects.

## Usage

Find the minimum number of vias for one region:

```
python -X utf8 code/solve_board.py code/sample_board.json tree 60
```

`tree` runs TreeCap and `plain` the direct SAT model; the last argument is the time limit in seconds.

Run the tests for blocked and reserved cells (small synthetic regions and the sample region):

```
python -X utf8 code/tests/test_blocked_cells.py
```

Check routes:

```
python -X utf8 code/check_routes.py <route.json or directory>
```

Redraw the figures and check the numbers in the text:

```
python figures/draw_figures.py results/flat_results.csv figures
```

## Data sources

The regions are cut from routed layouts in the Nangate45 library: `gcd` from the OpenROAD test data, `aes_cipher_top`, `ibex_core` and `jpeg_encoder` from the IEEE CEDA DATC RDF calibrations (commit e6dbf305), and `openmsp430_1`, `present` and `tdea` from the ISPD 2022 security-closure layouts (Centre-for-Hardware-Security/security_closure, commit 1ace7089). Those layouts are not redistributed here.

The raw per-run logs, routes and proofs of the real-chip study (about 460 MB) are not in this repository and are available from the author on request.

## Use of AI tools

The base method, its solver and the original proofs were developed with the assistance of Claude (Anthropic) and Codex (OpenAI). The details are given in the article.

## Licence

MIT, see `LICENSE`. Third-party tools (python-sat, OR-Tools, HiGHS, drat-trim) keep their own licences and are not included.
