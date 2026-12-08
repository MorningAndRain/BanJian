# -*- coding: utf-8 -*-
"""生成案例 A 两块板的设计输入：参考板 rev A 与改版 rev B。

布局：9 个元件排成一行（y=400），每个焊盘打过孔下到底层、竖走到本网络横干线，
再由顶层的横干线把同网络焊盘串起来（布线细节见 ../gen_board.py）。
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from gen_board import build, generate_nets, nets_of, write_designs  # noqa: E402

POWER_KIND = {"VIN": "up", "3V3": "up", "GND": "down"}

# 每个网络的横干线 y 坐标
LANES = {"3V3": 300, "BYP": 330, "VIN": 470, "GND": 520, "MCU_EN": 565, "LED_A": 595}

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

# rev B 注入的三处语义改动：U2 的电源脚挪到 5V 轨、使能脚接地、3V3 轨上的去耦挪走
REV_B = {
    "U2": {"1": "VIN", "2": "GND"},
    "R1": {"2": "GND"},
    "C2": {"1": "VIN"},
}


def main():
    out = os.path.dirname(os.path.abspath(__file__))
    rev_a = build("case-a-reference", PARTS, FOOTPRINTS, LANES, POWER_KIND, BOARD)
    rev_b = build("case-a-revb", PARTS, FOOTPRINTS, LANES, POWER_KIND, BOARD, REV_B)
    write_designs(out, (("design-reference.json", rev_a), ("design-revb.json", rev_b)))
    for tag, design in (("rev A", rev_a), ("rev B", rev_b)):
        print(tag, "nets:", nets_of(generate_nets(design)))
        print(tag, "tracks:", len(design["pcb"]["tracks"]), "vias:", len(design["pcb"]["vias"]))


if __name__ == "__main__":
    main()
