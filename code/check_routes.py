#!/usr/bin/env python3
"""Check two-layer routes (Python 3, standard library only).

Usage:
    python check_routes.py routes_folder
    python check_routes.py routes_folder/SW1.json

Input format (JSON object; the key names are Vietnamese abbreviations):
    "rong", "cao"  board width and height
    "dau_noi"      pins, each [net, layer, column, row]
    "doan"         segments, each [net, [layer, column, row], [layer, column, row]]
Layer "N" is horizontal and layer "D" is vertical.

Every vertex is (layer, column, row). A legal edge is one step long on its
layer, or a via between the two layers at the same position. Each distinct
layer-change edge counts as one via; repeated segments do not add vias.
A valid result certifies feasibility and the via count, not optimality.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

Point = tuple[str, int, int]
Net = int | str
Edge = tuple[Point, Point]


@dataclass
class Result:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    via_count: int = 0
    via_by_net: dict[Net, int] = field(default_factory=dict)
    legal_edges: int = 0
    pin_count: int = 0
    net_count: int = 0

    @property
    def ok(self) -> bool:
        return not self.errors


def is_int(value: Any) -> bool:
    return type(value) is int


def valid_net(value: Any) -> bool:
    return is_int(value) or (isinstance(value, str) and bool(value.strip()))


def point_text(p: Point) -> str:
    return f"({p[0]}, column {p[1]}, row {p[2]})"


def parse_point(value: Any, width: int, height: int) -> Point:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(f"a point must be [layer, column, row]: {value!r}")
    layer, x, y = value
    if layer not in ("N", "D"):
        raise ValueError(f"invalid layer: {layer!r}")
    if not is_int(x) or not is_int(y):
        raise ValueError(f"coordinates must be integers: {value!r}")
    if not (0 <= x < width and 0 <= y < height):
        raise ValueError(f"point outside the {width}x{height} board: {value!r}")
    return layer, x, y


def edge_type(a: Point, b: Point) -> str:
    la, xa, ya = a
    lb, xb, yb = b
    if la != lb:
        if (xa, ya) == (xb, yb):
            return "via"
        raise ValueError("layer change between different positions (misplaced via)")
    if a == b:
        raise ValueError("segment of length 0")
    if la == "N" and ya == yb and abs(xa - xb) == 1:
        return "wire"
    if la == "D" and xa == xb and abs(ya - yb) == 1:
        return "wire"
    direction = "horizontally" if la == "N" else "vertically"
    raise ValueError(f"layer {la} must move {direction} by exactly one cell")


def reachable(graph: dict[Point, set[Point]], start: Point) -> set[Point]:
    """Breadth-first search; also handles an isolated terminal with no edges."""
    seen = {start}
    queue = deque([start])
    while queue:
        u = queue.popleft()
        for v in graph.get(u, ()):
            if v not in seen:
                seen.add(v)
                queue.append(v)
    return seen


def check_board(board: Any) -> Result:
    result = Result()
    if not isinstance(board, dict):
        result.errors.append("the JSON must be an object.")
        return result
    width, height = board.get("rong"), board.get("cao")
    if not (is_int(width) and is_int(height) and width > 0 and height > 0):
        result.errors.append("rong and cao (width and height) must be positive integers.")
        return result
    pins_raw, edges_raw = board.get("dau_noi"), board.get("doan")
    if not isinstance(pins_raw, list) or not isinstance(edges_raw, list):
        result.errors.append("dau_noi (pins) and doan (segments) must be lists.")
        return result

    pins: dict[Net, set[Point]] = defaultdict(set)
    adjacency: dict[Net, dict[Point, set[Point]]] = defaultdict(
        lambda: defaultdict(set)
    )
    owners: dict[Point, tuple[Net, str]] = {}
    conflicts: set[tuple[Point, frozenset[Net]]] = set()
    selected: dict[Net, set[Edge]] = defaultdict(set)
    vias: dict[Net, set[Edge]] = defaultdict(set)

    def claim(net: Net, vertex: Point, origin: str) -> None:
        # Record the first owner; report each other net that conflicts with it once.
        former = owners.get(vertex)
        if former is None:
            owners[vertex] = (net, origin)
        elif former[0] != net:
            key = (vertex, frozenset((former[0], net)))
            if key not in conflicts:
                conflicts.add(key)
                result.errors.append(
                    f"[NET SHORT] {point_text(vertex)}: net {former[0]} "
                    f"({former[1]}) and net {net} ({origin})."
                )

    # 1. Pins claim their vertices before any wire does.
    for index, record in enumerate(pins_raw, start=1):
        location = f"pin #{index}"
        if not isinstance(record, list) or len(record) != 4:
            result.errors.append(f"[PIN] {location} is malformed: {record!r}.")
            continue
        net = record[0]
        if not valid_net(net):
            result.errors.append(f"[PIN] {location} has an invalid net id: {net!r}.")
            continue
        try:
            vertex = parse_point(record[1:], width, height)
        except ValueError as exc:
            result.errors.append(f"[PIN] {location}, net {net}: {exc}.")
            continue
        if vertex in pins[net]:
            result.warnings.append(f"{location}, net {net}: repeated pin {point_text(vertex)}.")
        pins[net].add(vertex)
        claim(net, vertex, location)
        adjacency[net][vertex]  # create the vertex even for an isolated pin

    result.pin_count = sum(map(len, pins.values()))
    result.net_count = len(pins)

    # 2. Check the geometry of each segment; only legal edges enter the graph.
    for index, record in enumerate(edges_raw, start=1):
        location = f"segment #{index}"
        if not isinstance(record, list) or len(record) != 3:
            result.errors.append(f"[SEGMENT] {location} is malformed: {record!r}.")
            continue
        net, raw_a, raw_b = record
        if not valid_net(net) or net not in pins:
            result.errors.append(f"[SEGMENT] {location}: net {net!r} has no valid pin.")
            continue
        try:
            a = parse_point(raw_a, width, height)
            b = parse_point(raw_b, width, height)
            kind = edge_type(a, b)
        except ValueError as exc:
            result.errors.append(
                f"[SEGMENT] {location}, net {net}, {raw_a!r} -> {raw_b!r}: {exc}."
            )
            continue
        edge = tuple(sorted((a, b)))  # independent of the direction written
        if edge in selected[net]:
            result.warnings.append(f"{location}, net {net}: repeated edge {a!r} -> {b!r}.")
            continue
        selected[net].add(edge)
        claim(net, a, location)
        claim(net, b, location)
        adjacency[net][a].add(b)
        adjacency[net][b].add(a)
        if kind == "via":
            vias[net].add(edge)

    # 3. Each net must connect all its terminals using its own edges.
    for net, terminals in pins.items():
        start = min(terminals)
        seen = reachable(adjacency[net], start)
        missing = sorted(terminals - seen)
        if missing:
            locations = ", ".join(point_text(v) for v in missing)
            result.errors.append(
                f"[OPEN] net {net}: from pin {point_text(start)} "
                f"{len(missing)}/{len(terminals)} pins are unreachable: {locations}."
            )
        else:
            # Extra wire detached from the component holding all pins is an error.
            detached = set(adjacency[net]) - seen
            if detached:
                result.errors.append(
                    f"[DETACHED WIRE] net {net}: {len(detached)} wire vertices are detached from the pins."
                )

    result.legal_edges = sum(map(len, selected.values()))
    result.via_by_net = {net: len(vias[net]) for net in pins}
    result.via_count = sum(result.via_by_net.values())
    return result


def check_file(path: Path) -> Result:
    try:
        with path.open("r", encoding="utf-8-sig") as stream:
            board = json.load(stream)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        result = Result()
        result.errors.append(f"[FILE] cannot read JSON: {exc}")
        return result
    return check_board(board)


def main() -> int:
    parser = argparse.ArgumentParser(description="Check two-layer TreeCap routes.")
    parser.add_argument("paths", nargs="+", type=Path, help="JSON files or folders of JSON files")
    parser.add_argument("--per-net", action="store_true", help="show the via count of each net")
    args = parser.parse_args()

    files: list[Path] = []
    for path in args.paths:
        if path.is_dir():
            found = sorted(path.glob("*.json"), key=lambda file: file.name.casefold())
            if not found:
                parser.error(f"no JSON files in folder {path}")
            files.extend(found)
        else:
            files.append(path)
    files = list(dict.fromkeys(files))
    print("TWO-LAYER ROUTE CHECK (N horizontal, D vertical)")
    print("Columns and rows count from 0; segment and pin numbers count from 1.")
    valid = 0
    for path in files:
        result = check_file(path)
        valid += int(result.ok)
        status = "VALID" if result.ok else "INVALID"
        print(f"\n{path.name}: {status}")
        print(
            f"  {result.net_count} nets; {result.pin_count} distinct pins; "
            f"{result.legal_edges} distinct legal edges."
        )
        suffix = "" if result.ok else " (legal edges only; the route is not certified)"
        print(f"  Vias: {result.via_count}{suffix}")
        if args.per_net:
            detail = ", ".join(f"net {n}: {v}" for n, v in result.via_by_net.items())
            print(f"  Per net: {detail}")
        for error in result.errors:
            print(f"  Error: {error}")
        for warning in result.warnings:
            print(f"  Warning: {warning}")
    print(f"\nSummary: {valid}/{len(files)} files valid; {len(files)-valid} files with errors.")
    return 0 if valid == len(files) else 1


if __name__ == "__main__":
    sys.exit(main())
