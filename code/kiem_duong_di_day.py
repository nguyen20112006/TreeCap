#!/usr/bin/env python3
"""Kiểm tra đường đi dây hai lớp N/D theo DOC_TRUOC.txt (Python 3, chỉ thư viện chuẩn).

Cách chạy:
    python kiem_duong_di_day.py Viec_3_duong_di_day
    python kiem_duong_di_day.py Viec_3_duong_di_day/SW1.json

Mỗi đỉnh là (lớp, cột, hàng). Mỗi cạnh hợp lệ dài đúng một bước,
hoặc là via giữa hai lớp tại cùng tọa độ. Via vật lý được đếm một lần
cho mỗi cạnh chuyển lớp phân biệt; đoạn lặp không làm tăng số via.
Kết quả hợp lệ chỉ chứng nhận tính khả thi và số via, không chứng minh tối ưu.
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
    return f"({p[0]}, cột {p[1]}, hàng {p[2]})"


def parse_point(value: Any, width: int, height: int) -> Point:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(f"điểm phải có dạng [lớp, cột, hàng]: {value!r}")
    layer, x, y = value
    if layer not in ("N", "D"):
        raise ValueError(f"lớp không hợp lệ: {layer!r}")
    if not is_int(x) or not is_int(y):
        raise ValueError(f"tọa độ phải là số nguyên: {value!r}")
    if not (0 <= x < width and 0 <= y < height):
        raise ValueError(f"điểm ngoài bo {width}×{height}: {value!r}")
    return layer, x, y


def edge_type(a: Point, b: Point) -> str:
    la, xa, ya = a
    lb, xb, yb = b
    if la != lb:
        if (xa, ya) == (xb, yb):
            return "via"
        raise ValueError("đổi lớp nhưng hai đầu không ở cùng tọa độ (via lệch)")
    if a == b:
        raise ValueError("đoạn có độ dài 0")
    if la == "N" and ya == yb and abs(xa - xb) == 1:
        return "wire"
    if la == "D" and xa == xb and abs(ya - yb) == 1:
        return "wire"
    direction = "ngang" if la == "N" else "dọc"
    raise ValueError(f"lớp {la} phải đi {direction} đúng một ô")


def reachable(graph: dict[Point, set[Point]], start: Point) -> set[Point]:
    """Duyệt BFS, kể cả trường hợp terminal cô lập không có cạnh."""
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
        result.errors.append("JSON phải là một object.")
        return result
    width, height = board.get("rong"), board.get("cao")
    if not (is_int(width) and is_int(height) and width > 0 and height > 0):
        result.errors.append("rong và cao phải là số nguyên dương.")
        return result
    pins_raw, edges_raw = board.get("dau_noi"), board.get("doan")
    if not isinstance(pins_raw, list) or not isinstance(edges_raw, list):
        result.errors.append("dau_noi và doan phải là danh sách.")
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
        # Ghi nhận chủ đầu tiên; báo mỗi net khác xung đột với chủ đó đúng một lần.
        former = owners.get(vertex)
        if former is None:
            owners[vertex] = (net, origin)
        elif former[0] != net:
            key = (vertex, frozenset((former[0], net)))
            if key not in conflicts:
                conflicts.add(key)
                result.errors.append(
                    f"[CHẠM NET] {point_text(vertex)}: net {former[0]} "
                    f"({former[1]}) và net {net} ({origin})."
                )

    # 1. Đầu nối được đăng ký quyền sở hữu trước cả dây.
    for index, record in enumerate(pins_raw, start=1):
        location = f"đầu nối #{index}"
        if not isinstance(record, list) or len(record) != 4:
            result.errors.append(f"[ĐẦU NỐI] {location} sai cấu trúc: {record!r}.")
            continue
        net = record[0]
        if not valid_net(net):
            result.errors.append(f"[ĐẦU NỐI] {location} mã net không hợp lệ: {net!r}.")
            continue
        try:
            vertex = parse_point(record[1:], width, height)
        except ValueError as exc:
            result.errors.append(f"[ĐẦU NỐI] {location}, net {net}: {exc}.")
            continue
        if vertex in pins[net]:
            result.warnings.append(f"{location}, net {net}: đầu nối lặp {point_text(vertex)}.")
        pins[net].add(vertex)
        claim(net, vertex, location)
        adjacency[net][vertex]  # tạo đỉnh kể cả pin cô lập

    result.pin_count = sum(map(len, pins.values()))
    result.net_count = len(pins)

    # 2. Kiểm hình học từng đoạn; chỉ đưa cạnh hợp lệ vào đồ thị liên thông.
    for index, record in enumerate(edges_raw, start=1):
        location = f"đoạn #{index}"
        if not isinstance(record, list) or len(record) != 3:
            result.errors.append(f"[ĐOẠN] {location} sai cấu trúc: {record!r}.")
            continue
        net, raw_a, raw_b = record
        if not valid_net(net) or net not in pins:
            result.errors.append(f"[ĐOẠN] {location}: net {net!r} không có đầu nối hợp lệ.")
            continue
        try:
            a = parse_point(raw_a, width, height)
            b = parse_point(raw_b, width, height)
            kind = edge_type(a, b)
        except ValueError as exc:
            result.errors.append(
                f"[ĐOẠN] {location}, net {net}, {raw_a!r} -> {raw_b!r}: {exc}."
            )
            continue
        edge = tuple(sorted((a, b)))  # không phụ thuộc chiều biểu diễn
        if edge in selected[net]:
            result.warnings.append(f"{location}, net {net}: cạnh lặp {a!r} -> {b!r}.")
            continue
        selected[net].add(edge)
        claim(net, a, location)
        claim(net, b, location)
        adjacency[net][a].add(b)
        adjacency[net][b].add(a)
        if kind == "via":
            vias[net].add(edge)

    # 3. Mỗi net phải nối được mọi terminal bằng chính các cạnh net đó.
    for net, terminals in pins.items():
        start = min(terminals)
        seen = reachable(adjacency[net], start)
        missing = sorted(terminals - seen)
        if missing:
            locations = ", ".join(point_text(v) for v in missing)
            result.errors.append(
                f"[CHƯA NỐI ĐỦ] net {net}: từ đầu nối {point_text(start)} "
                f"không đến được {len(missing)}/{len(terminals)} đầu nối: {locations}."
            )
        else:
            # Dây dư rời khỏi thành phần chứa toàn bộ đầu nối là lỗi.
            detached = set(adjacency[net]) - seen
            if detached:
                result.errors.append(
                    f"[DÂY RỜI] net {net}: có {len(detached)} đỉnh dây rời khỏi thành phần chứa đầu nối."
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
        result.errors.append(f"[TỆP] không đọc được JSON: {exc}")
        return result
    return check_board(board)


def main() -> int:
    parser = argparse.ArgumentParser(description="Kiểm tra đường đi dây TreeCap hai lớp.")
    parser.add_argument("paths", nargs="+", type=Path, help="Tệp JSON hoặc thư mục chứa JSON")
    parser.add_argument("--per-net", action="store_true", help="Hiện số via theo từng net")
    args = parser.parse_args()

    files: list[Path] = []
    for path in args.paths:
        if path.is_dir():
            found = sorted(path.glob("*.json"), key=lambda file: file.name.casefold())
            if not found:
                parser.error(f"Không có JSON trong thư mục {path}")
            files.extend(found)
        else:
            files.append(path)
    files = list(dict.fromkeys(files))
    print("KIỂM TRA ĐƯỜNG ĐI DÂY HAI LỚP N/D")
    print("Đơn vị tọa độ: cột và hàng từ 0; chỉ số đoạn/đầu nối từ 1.")
    valid = 0
    for path in files:
        result = check_file(path)
        valid += int(result.ok)
        status = "HỢP LỆ" if result.ok else "KHÔNG HỢP LỆ"
        print(f"\n{path.name}: {status}")
        print(
            f"  {result.net_count} net; {result.pin_count} đầu nối phân biệt; "
            f"{result.legal_edges} cạnh hình học hợp lệ phân biệt."
        )
        suffix = "" if result.ok else " (chỉ đếm cạnh hợp lệ, không chứng nhận route)"
        print(f"  Via: {result.via_count}{suffix}")
        if args.per_net:
            detail = ", ".join(f"net {n}: {v}" for n, v in result.via_by_net.items())
            print(f"  Theo net: {detail}")
        for error in result.errors:
            print(f"  Lỗi: {error}")
        for warning in result.warnings:
            print(f"  Cảnh báo: {warning}")
    print(f"\nTổng kết: {valid}/{len(files)} tệp hợp lệ; {len(files)-valid} tệp lỗi.")
    return 0 if valid == len(files) else 1


if __name__ == "__main__":
    sys.exit(main())
