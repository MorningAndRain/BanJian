# -*- coding: utf-8 -*-
"""生成案例 A 两块板的设计输入：参考板 rev A 与改版 rev B。

布局：9 个元件排成一行（y=400），每个引脚用「焊盘过孔 → 底层竖线 → 走线层横干线」
逃逸到本网络的横干线，横干线互相平行、不交叉。
"""
import json
import os

# 引脚相对偏移，来自 build.js 报错实测（rot=0）
OFFSETS = {
    2: [(-20, 0), (20, 0)],
    3: [(-20, -15), (20, 0), (-20, 15)],
    5: [(-50, -10), (50, -10), (-50, 0), (50, 0), (-50, 10)],
}

POWER_KIND = {"VIN": "up", "3V3": "up", "GND": "down"}

# 每个网络的横干线 y 坐标：电源在上（VIN 例外，走下方），地在下方
LANES = {"3V3": 300, "BYP": 330, "VIN": 470, "GND": 520, "MCU_EN": 565, "LED_A": 595}

TRACK_W = 10
VIA = {"diameter": 24, "drill": 12}
JOG = 40          # 逃逸被同列焊盘挡住时的横向让位距离
BOARD = {"width": 1600, "height": 700, "layers": 2}

# id, symbol, footprint, value, pins{num: net}, sch pos, pcb pos
PARTS = [
    ("J1", ("HDR_2P", "J", 30, ["1:VIN", "2:GND"]), "HDR_2P",
     "VIN_GND", {"1": "VIN", "2": "GND"}, (200, 300), (120, 400)),
    ("C1", "CAP", "C0603", "10uF", {"1": "VIN", "2": "GND"}, (400, 300), (280, 400)),
    ("U1", ("LDO_SOT23_5", "U", 30, ["1:VIN", "2:GND", "3:EN", "4:BYP", "5:VOUT"]), "SOT23_5",
     "3V3/300mA", {"1": "VIN", "2": "GND", "3": "VIN", "4": "BYP", "5": "3V3"}, (700, 300), (450, 400)),
    ("C2", "CAP", "C0603", "1uF", {"1": "3V3", "2": "GND"}, (1000, 300), (640, 400)),
    ("C3", "CAP", "C0603", "100nF", {"1": "BYP", "2": "GND"}, (1000, 500), (810, 400)),
    ("U2", ("MCU_SOT23_3", "U", 30, ["1:VDD", "2:EN", "3:GND"]), "SOT23_3",
     "MCU_3V3", {"1": "3V3", "2": "MCU_EN", "3": "GND"}, (1400, 300), (980, 400)),
    ("R1", "RES", "R0603", "10k", {"1": "3V3", "2": "MCU_EN"}, (1200, 500), (1150, 400)),
    ("R2", "RES", "R0603", "1k", {"1": "3V3", "2": "LED_A"}, (1200, 700), (1320, 400)),
    ("D1", "LED", "LED0603", "RED", {"1": "LED_A", "2": "GND"}, (1400, 700), (1480, 400)),
]

FOOTPRINTS = {
    "HDR_2P": {"designator": "J", "pads": [[1, -50, 0, 60, 60], [2, 50, 0, 60, 60]], "outline": [-90, -40, 90, 40]},
    "C0603": {"designator": "C", "pads": [[1, -30, 0, 30, 30], [2, 30, 0, 30, 30]], "outline": [-45, -22, 45, 22]},
    "R0603": {"designator": "R", "pads": [[1, -30, 0, 30, 30], [2, 30, 0, 30, 30]], "outline": [-45, -22, 45, 22]},
    "SOT23_5": {"designator": "U",
                "pads": [[1, -45.4, 37.4, 45.6, 19.3], [2, 45.4, 37.4, 45.6, 19.3],
                         [3, -45.4, 0, 45.6, 19.3], [4, 45.4, 0, 45.6, 19.3],
                         [5, -45.4, -37.4, 45.6, 19.3]],
                "outline": [-83, -62, 83, 62]},
    # 1 脚在下、3 脚在上，让 3V3 向上逃逸、GND 向下逃逸时都不穿过同列另一个焊盘
    "SOT23_3": {"designator": "U",
                "pads": [[1, -30, -20, 30, 18], [2, 30, 0, 30, 18], [3, -30, 20, 30, 18]],
                "outline": [-55, -40, 55, 40]},
    "LED0603": {"designator": "D", "pads": [[1, -30, 0, 30, 30], [2, 30, 0, 30, 30]], "outline": [-45, -25, 45, 25]},
}


def part_json(item, overrides):
    pid, symbol, footprint, value, pins, sch, pcb = item
    nets = dict(pins)
    nets.update(overrides.get(pid, {}))
    if isinstance(symbol, tuple):
        name, des, pitch, plist = symbol
        symbol = {"name": name, "designator": des, "pitch": pitch, "pins": plist}
    return {
        "id": pid,
        "symbol": symbol,
        "footprint": dict(FOOTPRINTS[footprint], name=footprint),
        "value": value,
        "pins": nets,
        "_sch": sch,
        "_pcb": pcb,
    }


def pad_table(parts):
    """(ref, num, x, y, w, h, net) —— 焊盘绝对坐标与尺寸，rot=0。"""
    pads = []
    for p in parts:
        px, py = p["_pcb"]
        for num, dx, dy, w, h in FOOTPRINTS[p["footprint"]["name"]]["pads"]:
            net = p["pins"].get(str(num))
            if not net:
                continue
            pads.append((p["id"], num, px + dx, py + dy, w, h, net))
    return pads


def _rect(x, y, half_w, half_h):
    return (x - half_w, y - half_h, x + half_w, y + half_h)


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


def _point_dist(x, y, rects):
    best = None
    for r in rects:
        dx = max(r[0] - x, 0, x - r[2])
        dy = max(r[1] - y, 0, y - r[3])
        d = (dx * dx + dy * dy) ** 0.5
        best = d if best is None else min(best, d)
    return best


def _jog_clearance(x, y, lane, dx, obstacles):
    """让位到 x+dx 后，竖线与两个过孔对其它网络焊盘的最小净空。"""
    vx = x + dx
    best = _seg_dist([[x, y], [vx, y]], obstacles) - TRACK_W / 2.0
    best = min(best, _seg_dist([[vx, y], [vx, lane]], obstacles) - TRACK_W / 2.0)
    for vy in (y, lane):
        best = min(best, _point_dist(vx, vy, obstacles) - VIA["diameter"] / 2.0)
    return best


def build_tracks(parts):
    pads = pad_table(parts)
    by_col, by_net, rects = {}, {}, {}
    for ref, num, x, y, w, h, net in pads:
        by_col.setdefault(x, []).append((net, y))
        by_net.setdefault(net, []).append((x, y))
        rects.setdefault(net, []).append(_rect(x, y, w / 2.0, h / 2.0))
    tracks, vias = [], []
    for net, points in by_net.items():
        lane = LANES[net]
        others = [r for onet, rs in rects.items() if onet != net for r in rs]
        xs = []
        for x, y in points:
            blocked = [oy for (onet, oy) in by_col[x]
                       if onet != net and min(y, lane) < oy < max(y, lane)]
            if blocked:
                best_dx, best_gap = None, -1e9
                for dx in (JOG, -JOG):
                    gap = _jog_clearance(x, y, lane, dx, others)
                    if gap > best_gap:
                        best_dx, best_gap = dx, gap
                tracks.append({"net": net, "layer": 1, "width": TRACK_W,
                               "points": [[x, y], [x + best_dx, y]]})
                x += best_dx
            vias.append(dict(VIA, net=net, at=[x, y]))
            tracks.append({"net": net, "layer": 2, "width": TRACK_W,
                           "points": [[x, y], [x, lane]]})
            vias.append(dict(VIA, net=net, at=[x, lane]))
            xs.append(x)
        if len(xs) > 1:
            tracks.append({"net": net, "layer": 1, "width": TRACK_W,
                           "points": [[min(xs), lane], [max(xs), lane]]})
    return tracks, vias


def build_design(name, overrides, dropped=()):
    parts = [part_json(p, overrides) for p in PARTS if p[0] not in dropped]
    sch_place, pcb_place, wires, flags = {}, {}, [], []
    for p in parts:
        px, py = p["_sch"]
        sch_place[p["id"]] = [px, py, 0]
        pcb_place[p["id"]] = list(p["_pcb"]) + [0]
        offsets = OFFSETS[len(p["pins"])]
        for num, off in enumerate(offsets, start=1):
            if str(num) not in p["pins"]:
                continue
            net = p["pins"][str(num)]
            x, y = px + off[0], py + off[1]
            end = [x - 50, y] if off[0] < 0 else [x + 50, y]
            wires.append({"net": net, "points": [[x, y], end]})
            flags.append({"net": net, "at": end, "kind": POWER_KIND.get(net, "up")})
    tracks, vias = build_tracks(parts)
    design = {
        "name": name,
        "board": dict(BOARD),
        "powers": dict(POWER_KIND),
        "parts": [{k: v for k, v in p.items() if not k.startswith("_")} for p in parts],
        "sch": {"place": sch_place, "wires": wires, "flags": flags},
        "pcb": {"place": pcb_place, "tracks": tracks, "vias": vias},
    }
    return design


def main():
    out = os.path.dirname(os.path.abspath(__file__))
    rev_a = build_design("case-a-reference", {})
    rev_b = build_design("case-a-revb", {
        "U2": {"1": "VIN", "2": "GND"},
        "R1": {"2": "GND"},
        "C2": {"1": "VIN"},
    })
    for fname, design in (("design-reference.json", rev_a), ("design-revb.json", rev_b)):
        path = os.path.join(out, fname)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(design, fh, ensure_ascii=False, indent=2)
        print("wrote", path)
    for tag, design in (("rev A", rev_a), ("rev B", rev_b)):
        print(tag, "nets:", nets_of(generate_nets(design)))
        print(tag, "tracks:", len(design["pcb"]["tracks"]), "vias:", len(design["pcb"]["vias"]))


def nets_of(nets):
    return "; ".join("%s=%s" % (net, ",".join(sorted(nets[net])))
                     for net in sorted(nets))


def generate_nets(design):
    nets = {}
    for p in design["parts"]:
        for num, net in p["pins"].items():
            nets.setdefault(net, []).append("%s.%s" % (p["id"], num))
    return nets


if __name__ == "__main__":
    main()
