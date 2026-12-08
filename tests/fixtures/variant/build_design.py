# -*- coding: utf-8 -*-
"""生成「合法变体」板：换封装（U1 由 SOT23-5 换成 SOT223-5）、挪器件、加一个测试点。

这块板与案例 A 的参考板**电气上完全等价**：9 个元件一个不少、引脚网络一个没变，
只是封装和位置变了，并且多了一个只挂在 3V3 上的测试点 TP1。
用来证明板鉴对「合法的改版动作」零误报。
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from gen_board import build, generate_nets, nets_of, write_designs  # noqa: E402

POWER_KIND = {"VIN": "up", "3V3": "up", "GND": "down"}

LANES = {"3V3": 290, "BYP": 320, "VIN": 460, "GND": 530, "MCU_EN": 575, "LED_A": 610}

BOARD = {"width": 1800, "height": 700, "layers": 2}

# 与案例 A 参考板同一套元件与网络，只改 sch/pcb 位置；U1 换封装；末尾加 TP1
PARTS = [
    ("J1", ("HDR_2P", "J", 30, ["1:VIN", "2:GND"]), "HDR_2P",
     "VIN_GND", {"1": "VIN", "2": "GND"}, (300, 300), (120, 400)),
    ("C1", "CAP", "C0603", "10uF", {"1": "VIN", "2": "GND"}, (500, 300), (280, 400)),
    ("U1", ("LDO_SOT223_5", "U", 30, ["1:VIN", "2:GND", "3:EN", "4:BYP", "5:VOUT"]), "SOT223_5",
     "3V3/300mA", {"1": "VIN", "2": "GND", "3": "VIN", "4": "BYP", "5": "3V3"}, (800, 300), (470, 400)),
    ("C2", "CAP", "C0603", "1uF", {"1": "3V3", "2": "GND"}, (1100, 300), (700, 400)),
    ("C3", "CAP", "C0603", "100nF", {"1": "BYP", "2": "GND"}, (1100, 500), (880, 400)),
    ("U2", ("MCU_SOT23_3", "U", 30, ["1:VDD", "2:EN", "3:GND"]), "SOT23_3",
     "MCU_3V3", {"1": "3V3", "2": "MCU_EN", "3": "GND"}, (1500, 300), (1060, 400)),
    ("R1", "RES", "R0603", "10k", {"1": "3V3", "2": "MCU_EN"}, (1300, 500), (1240, 400)),
    ("R2", "RES", "R0603", "1k", {"1": "3V3", "2": "LED_A"}, (1300, 700), (1400, 400)),
    ("D1", "LED", "LED0603", "RED", {"1": "LED_A", "2": "GND"}, (1500, 700), (1560, 400)),
    # 测试点：一个焊盘，只挂在 3V3 上
    ("TP1", ("TP_1PAD", "TP", 30, ["1:3V3"], [(-20, 0)]), "TP_1PAD",
     "TP", {"1": "3V3"}, (1800, 600), (1700, 400)),
]

FOOTPRINTS = {
    "HDR_2P": {"designator": "J", "pads": [[1, -50, 0, 60, 60], [2, 50, 0, 60, 60]], "outline": [-90, -40, 90, 40]},
    "C0603": {"designator": "C", "pads": [[1, -30, 0, 30, 30], [2, 30, 0, 30, 30]], "outline": [-45, -22, 45, 22]},
    "R0603": {"designator": "R", "pads": [[1, -30, 0, 30, 30], [2, 30, 0, 30, 30]], "outline": [-45, -22, 45, 22]},
    # SOT223-5：五脚排成一行（案例 A 用的是两列交错的 SOT23-5）
    "SOT223_5": {"designator": "U",
                 "pads": [[1, -100, 0, 40, 22], [2, -50, 0, 40, 22], [3, 0, 0, 40, 22],
                          [4, 50, 0, 40, 22], [5, 100, 0, 40, 22]],
                 "outline": [-130, -50, 130, 50]},
    "SOT23_3": {"designator": "U",
                "pads": [[1, -30, -20, 30, 18], [2, 30, 0, 30, 18], [3, -30, 20, 30, 18]],
                "outline": [-55, -40, 55, 40]},
    "LED0603": {"designator": "D", "pads": [[1, -30, 0, 30, 30], [2, 30, 0, 30, 30]], "outline": [-45, -25, 45, 25]},
    "TP_1PAD": {"designator": "TP", "pads": [[1, 0, 0, 60, 60]], "outline": [-40, -40, 40, 40]},
}


def main():
    out = os.path.dirname(os.path.abspath(__file__))
    design = build("variant-legit", PARTS, FOOTPRINTS, LANES, POWER_KIND, BOARD)
    write_designs(out, (("design-variant.json", design),))
    print("nets:", nets_of(generate_nets(design)))
    print("tracks:", len(design["pcb"]["tracks"]), "vias:", len(design["pcb"]["vias"]))


if __name__ == "__main__":
    main()
