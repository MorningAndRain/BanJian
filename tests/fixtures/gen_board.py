# -*- coding: utf-8 -*-
"""合成夹具的公共构件：把「元件表 + 网络归属」变成官方 build.js 能吃的 design JSON。

布线策略（两层板，不铺铜）：
每个焊盘先打过孔下到底层，竖直走到本网络的横干线 y，再在顶层拉一条贯通
本网络所有 x 的横干线。横干线互相平行、互不交叉；被同列别的网络焊盘挡住时，
按净空择优横向让位 ±JOG。
"""

import json
import os

# 引脚相对偏移，来自 build.js 报错实测（rot=0）
OFFSETS = {
    2: [(-20, 0), (20, 0)],
    3: [(-20, -15), (20, 0), (-20, 15)],
    5: [(-50, -10), (50, -10), (-50, 0), (50, 0), (-50, 10)],
}

TRACK_W = 10
VIA = {"diameter": 24, "drill": 12}
JOG = 40          # 逃逸被同列焊盘挡住时的横向让位距离


def part_json(item, overrides, footprints):
    """元器件一行 → design.parts 的一项；footprint 是 FOOTPRINTS 里的名字。"""
    pid, symbol, footprint, value, pins, sch, pcb = item
    nets = dict(pins)
    nets.update(overrides.get(pid, {}))
    offsets = None
    if isinstance(symbol, tuple):
        name, des, pitch, plist = symbol[:4]
        offsets = symbol[4] if len(symbol) > 4 else None
        symbol = {"name": name, "designator": des, "pitch": pitch, "pins": plist}
    return {
        "id": pid,
        "symbol": symbol,
        "footprint": dict(footprints[footprint], name=footprint),
        "value": value,
        "pins": nets,
        "_sch": sch,
        "_pcb": pcb,
        "_offsets": offsets,
    }


def pad_table(parts):
    """(ref, num, x, y, w, h, net) —— 焊盘绝对坐标与尺寸，rot=0。"""
    pads = []
    for p in parts:
        px, py = p["_pcb"]
        for num, dx, dy, w, h in p["footprint"]["pads"]:
            net = p["pins"].get(str(num))
            if not net:
                continue
            pads.append((p["id"], num, px + dx, py + dy, w, h, net))
    return pads


def _rect(x, y, half_w, half_h):
    return (x - half_w, y - half_h, x + half_w, y + half_h)


def _point_dist(x, y, rects):
    best = None
    for r in rects:
        dx = max(r[0] - x, 0, x - r[2])
        dy = max(r[1] - y, 0, y - r[3])
        d = (dx * dx + dy * dy) ** 0.5
        best = d if best is None else min(best, d)
    return best


def _seg_dist(seg, rects):
    """线段到一组矩形的最短距离（采样近似）。"""
    (x1, y1), (x2, y2) = seg
    best = None
    for i in range(41):
        x = x1 + (x2 - x1) * i / 40.0
        y = y1 + (y2 - y1) * i / 40.0
        d = _point_dist(x, y, rects)
        best = d if best is None else min(best, d)
    return best


def _overlap(a1, a2, b1, b2):
    return min(a2, b2) - max(a1, b1) > 0


CLEAR = 10        # 与 drc.js 的 clearance 默认值一致


def _via_square(x, y):
    r = VIA["diameter"] / 2.0
    return (x - r, y - r, x + r, y + r)


def _route_gap(x, y, lane, dx, obstacles):
    """这个让位量下，横移段 + 竖线段 + 两个过孔对障碍物的最小净空。"""
    nx = x + dx
    gap = _point_dist(x, y, obstacles) - TRACK_W / 2.0
    if dx:
        gap = min(gap, _seg_dist([[x, y], [nx, y]], obstacles) - TRACK_W / 2.0)
    gap = min(gap, _seg_dist([[nx, y], [nx, lane]], obstacles) - TRACK_W / 2.0)
    for vy in (y, lane):
        gap = min(gap, _point_dist(nx, vy, obstacles) - VIA["diameter"] / 2.0)
    return gap


def _pick_dx(net, x, y, lane, blocked, obstacles, verticals):
    """先试原地，再按阶梯左右让位；返回第一个净空达标的位移。"""
    best_dx, best_gap = 0, -1e9
    for dx in (0, JOG, -JOG, JOG + 30, -(JOG + 30), JOG + 60, -(JOG + 60), JOG + 90, -(JOG + 90)):
        if dx == 0 and blocked:
            continue
        nx = x + dx
        if any(vnet != net and _overlap(min(y, lane), max(y, lane), v1, v2)
               and abs(vx - nx) < TRACK_W + VIA["diameter"]
               for vnet, vx, v1, v2 in verticals):
            continue
        gap = _route_gap(x, y, lane, dx, obstacles)
        if gap >= CLEAR:
            return dx
        if gap > best_gap:
            best_dx, best_gap = dx, gap
    return best_dx


def build_tracks(parts, lanes):
    pads = pad_table(parts)
    by_col, by_net, rects = {}, {}, {}
    for ref, num, x, y, w, h, net in pads:
        by_col.setdefault(x, []).append((net, y))
        by_net.setdefault(net, []).append((x, y))
        rects.setdefault(net, []).append(_rect(x, y, w / 2.0, h / 2.0))
    tracks, vias, verticals = [], [], []
    for net, points in by_net.items():
        lane = lanes[net]
        others = [r for onet, rs in rects.items() if onet != net for r in rs]
        for onet, vx, vy in [(v["net"], v["at"][0], v["at"][1]) for v in vias if v["net"] != net]:
            others.append(_via_square(vx, vy))
        xs = []
        for x, y in points:
            blocked = [oy for (onet, oy) in by_col[x]
                       if onet != net and min(y, lane) < oy < max(y, lane)]
            dx = _pick_dx(net, x, y, lane, blocked, others, verticals)
            if dx:
                tracks.append({"net": net, "layer": 1, "width": TRACK_W,
                               "points": [[x, y], [x + dx, y]]})
                others.append(_via_square(x + dx, y))
                x += dx
            vias.append(dict(VIA, net=net, at=[x, y]))
            tracks.append({"net": net, "layer": 2, "width": TRACK_W,
                           "points": [[x, y], [x, lane]]})
            vias.append(dict(VIA, net=net, at=[x, lane]))
            others.append(_via_square(x, lane))
            verticals.append((net, x, min(y, lane), max(y, lane)))
            xs.append(x)
        if len(xs) > 1:
            tracks.append({"net": net, "layer": 1, "width": TRACK_W,
                           "points": [[min(xs), lane], [max(xs), lane]]})
    return tracks, vias


def build(name, parts, footprints, lanes, powers, board, overrides=None):
    overrides = overrides or {}
    made = [part_json(p, overrides, footprints) for p in parts]
    sch_place, pcb_place, wires, flags = {}, {}, [], []
    for p in made:
        px, py = p["_sch"]
        sch_place[p["id"]] = [px, py, 0]
        pcb_place[p["id"]] = list(p["_pcb"]) + [0]
        offsets = p.get("_offsets") or OFFSETS[len(p["pins"])]
        for num, off in enumerate(offsets, start=1):
            if str(num) not in p["pins"]:
                continue
            net = p["pins"][str(num)]
            x, y = px + off[0], py + off[1]
            end = [x - 50, y] if off[0] < 0 else [x + 50, y]
            wires.append({"net": net, "points": [[x, y], end]})
            flags.append({"net": net, "at": end, "kind": powers.get(net, "up")})
    tracks, vias = build_tracks(made, lanes)
    return {
        "name": name,
        "board": dict(board),
        "powers": dict(powers),
        "parts": [{k: v for k, v in p.items() if not k.startswith("_")} for p in made],
        "sch": {"place": sch_place, "wires": wires, "flags": flags},
        "pcb": {"place": pcb_place, "tracks": tracks, "vias": vias},
    }


def generate_nets(design):
    nets = {}
    for p in design["parts"]:
        for num, net in p["pins"].items():
            nets.setdefault(net, []).append("%s.%s" % (p["id"], num))
    return nets


def nets_of(nets):
    return "; ".join("%s=%s" % (net, ",".join(sorted(nets[net])))
                     for net in sorted(nets))


def write_designs(out_dir, pairs):
    for fname, design in pairs:
        path = os.path.join(out_dir, fname)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(design, fh, ensure_ascii=False, indent=2)
        print("wrote", path)
