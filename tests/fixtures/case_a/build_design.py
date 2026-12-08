# -*- coding: utf-8 -*-
"""生成案例 A 两块板的设计输入：参考板 rev A 与改版 rev B。"""
import json
import os

# 引脚相对偏移，来自 build.js 报错实测（rot=0）
OFFSETS = {
    2: [(-20, 0), (20, 0)],
    3: [(-20, -15), (20, 0), (-20, 15)],
    5: [(-50, -10), (50, -10), (-50, 0), (50, 0), (-50, 10)],
}

POWER_KIND = {"VIN": "up", "3V3": "up", "GND": "down"}

# id, symbol, footprint, value, pins{num: net}, sch pos, pcb pos
PARTS = [
    ("J1", ("HDR_2P", "J", 30, ["1:VIN", "2:GND"]), "HDR_2P",
     "VIN_GND", {"1": "VIN", "2": "GND"}, (200, 300), (120, 400)),
    ("C1", "CAP", "C0603", "10uF", {"1": "VIN", "2": "GND"}, (400, 300), (240, 400)),
    ("U1", ("LDO_SOT23_5", "U", 30, ["1:VIN", "2:GND", "3:EN", "4:BYP", "5:VOUT"]), "SOT23_5",
     "3V3/300mA", {"1": "VIN", "2": "GND", "3": "VIN", "4": "BYP", "5": "3V3"}, (700, 300), (400, 400)),
    ("C2", "CAP", "C0603", "1uF", {"1": "3V3", "2": "GND"}, (1000, 300), (560, 400)),
    ("C3", "CAP", "C0603", "100nF", {"1": "BYP", "2": "GND"}, (1000, 500), (560, 300)),
    ("U2", ("MCU_SOT23_3", "U", 30, ["1:VDD", "2:EN", "3:GND"]), "SOT23_3",
     "MCU_3V3", {"1": "3V3", "2": "MCU_EN", "3": "GND"}, (1400, 300), (760, 400)),
    ("R1", "RES", "R0603", "10k", {"1": "3V3", "2": "MCU_EN"}, (1200, 500), (680, 300)),
    ("R2", "RES", "R0603", "1k", {"1": "3V3", "2": "LED_A"}, (1200, 700), (680, 500)),
    ("D1", "LED", "LED0603", "RED", {"1": "LED_A", "2": "GND"}, (1400, 700), (760, 500)),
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
    "SOT23_3": {"designator": "U",
                "pads": [[1, -30, 20, 30, 18], [2, 30, 0, 30, 18], [3, -30, -20, 30, 18]],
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


def build_design(name, overrides, dropped=()):
    parts = [part_json(p, overrides) for p in PARTS if p[0] not in dropped]
    sch_place, pcb_place, wires, flags = {}, {}, [], []
    for p in parts:
        px, py = p["_sch"]
        sch_place[p["id"]] = [px, py, 0]
        pcb_place[p["id"]] = list(p["_pcb"]) + [0]
        count = len(p["pins"])
        offsets = OFFSETS[count]
        for num, off in enumerate(offsets, start=1):
            if str(num) not in p["pins"]:
                continue
            net = p["pins"][str(num)]
            x, y = px + off[0], py + off[1]
            if off[0] < 0:
                end = [x - 50, y]
            else:
                end = [x + 50, y]
            wires.append({"net": net, "points": [[x, y], end]})
            flags.append({"net": net, "at": end, "kind": POWER_KIND.get(net, "up")})
    design = {
        "name": name,
        "board": {"width": 1200, "height": 700, "layers": 2},
        "powers": dict(POWER_KIND),
        "parts": [{k: v for k, v in p.items() if not k.startswith("_")} for p in parts],
        "sch": {"place": sch_place, "wires": wires, "flags": flags},
        "pcb": {"place": pcb_place, "tracks": []},
    }
    return design


def main():
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "design")
    if not os.path.isdir(out):
        os.makedirs(out)
    rev_a = build_design("case-a-reference", {})
    rev_b = build_design("case-a-revb", {
        "U2": {"1": "VIN", "2": "GND"},
        "R1": {"2": "GND"},
        "C2": {"1": "VIN"},
    })
    for fname, design in (("case-a-reference.json", rev_a), ("case-a-revb.json", rev_b)):
        path = os.path.join(out, fname)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(design, fh, ensure_ascii=False, indent=2)
        print("wrote", path)
    print("rev A nets:", nets_of(generate_nets(rev_a)))
    print("rev B nets:", nets_of(generate_nets(rev_b)))


def nets_of(nets):
    lines = []
    for net in sorted(nets):
        lines.append("%s=%s" % (net, ",".join(sorted(nets[net]))))
    return "; ".join(lines)


def generate_nets(design):
    nets = {}
    for p in design["parts"]:
        for num, net in p["pins"].items():
            nets.setdefault(net, []).append("%s.%s" % (p["id"], num))
    return nets


if __name__ == "__main__":
    main()
