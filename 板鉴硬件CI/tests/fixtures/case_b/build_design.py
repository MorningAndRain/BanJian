# -*- coding: utf-8 -*-
"""生成案例 B 两块板的设计输入：一块 I2C 总线参考板 rev A 与接反线序的 rev B。

电路：3V3 由排针送入，MCU（U1）挂一条 I2C 总线，总线上有传感器（U3）和
EEPROM（U4），SCL/SDA 各由一颗 4.7k 上拉到 3V3；IRQ 引出到排针并上拉。
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from gen_board import build, generate_nets, nets_of, write_designs  # noqa: E402

POWER_KIND = {"3V3": "up", "GND": "down"}

# 每条网络的横干线 y：电源与中断在上，两根总线在下（parts 在 y=400）
LANES = {"3V3": 300, "IRQ": 350, "I2C_SCL": 470, "I2C_SDA": 530, "GND": 620}

BOARD = {"width": 3400, "height": 700, "layers": 2}

# 5 脚符号的引脚偏移随最长的引脚名变化（实测：名字 3 字符 → ±45，4 字符 → ±50）
SOT23_5_TIGHT = [(-45, -10), (45, -10), (-45, 0), (45, 0), (-45, 10)]
SOT23_5_WIDE = [(-50, -10), (50, -10), (-50, 0), (50, 0), (-50, 10)]

# id, symbol, footprint, value, pins{num: net}, sch pos, pcb pos
PARTS = [
    ("J1", ("HDR_2P", "J", 30, ["1:3V3", "2:GND"]), "HDR_2P",
     "PWR_IN", {"1": "3V3", "2": "GND"}, (200, 400), (120, 400)),
    ("J2", ("HDR_2P", "J", 30, ["1:IRQ", "2:GND"]), "HDR_2P",
     "IRQ_OUT", {"1": "IRQ", "2": "GND"}, (500, 400), (440, 400)),
    ("C1", "CAP", "C0603", "100nF", {"1": "3V3", "2": "GND"}, (800, 400), (760, 400)),
    ("C2", "CAP", "C0603", "10uF", {"1": "3V3", "2": "GND"}, (1100, 400), (1080, 400)),
    ("R3", "RES", "R0603", "4.7k", {"1": "3V3", "2": "I2C_SCL"}, (1400, 400), (1400, 400)),
    ("R4", "RES", "R0603", "4.7k", {"1": "3V3", "2": "I2C_SDA"}, (1700, 400), (1720, 400)),
    ("R5", "RES", "R0603", "10k", {"1": "3V3", "2": "IRQ"}, (2000, 400), (2040, 400)),
    ("U4", ("EEPROM_I2C", "U", 30, ["1:VDD", "2:WP", "3:SCL", "4:SDA", "5:GND"], SOT23_5_TIGHT), "SOT23_5",
     "24C02", {"1": "3V3", "2": "GND", "3": "I2C_SCL", "4": "I2C_SDA", "5": "GND"}, (2300, 400), (2360, 400)),
    ("U3", ("SENSOR_I2C", "U", 30, ["1:VDD", "2:ADDR", "3:SCL", "4:SDA", "5:GND"], SOT23_5_WIDE), "SOT23_5",
     "TMP112", {"1": "3V3", "2": "GND", "3": "I2C_SCL", "4": "I2C_SDA", "5": "GND"}, (2600, 400), (2680, 400)),
    ("U1", ("MCU_I2C", "U", 30, ["1:VDD", "2:GND", "3:SCL", "4:SDA", "5:IRQ"], SOT23_5_TIGHT), "SOT23_5",
     "MCU_3V3", {"1": "3V3", "2": "GND", "3": "I2C_SCL", "4": "I2C_SDA", "5": "IRQ"}, (2900, 400), (3000, 400)),
]

FOOTPRINTS = {
    "HDR_2P": {"designator": "J", "pads": [[1, -50, 0, 60, 60], [2, 50, 0, 60, 60]], "outline": [-90, -40, 90, 40]},
    "C0603": {"designator": "C", "pads": [[1, -30, 0, 30, 30], [2, 30, 0, 30, 30]], "outline": [-45, -22, 45, 22]},
    "R0603": {"designator": "R", "pads": [[1, -30, 0, 30, 30], [2, 30, 0, 30, 30]], "outline": [-45, -22, 45, 22]},
    "SOT23_5": {"designator": "U",
                "pads": [[1, -120, 0, 45.6, 19.3], [2, -60, 0, 45.6, 19.3],
                         [3, 0, 0, 45.6, 19.3], [4, 60, 0, 45.6, 19.3],
                         [5, 120, 0, 45.6, 19.3]],
                "outline": [-150, -40, 150, 40]},
}

# rev B 注入的三处接口缺陷：
#   U3 的 SDA/SCL 接反（线序错位）；SDA 的上拉 R4 挪到 SCL 上；EEPROM 的 SCL 短到地
REV_B = {
    "U3": {"3": "I2C_SDA", "4": "I2C_SCL"},
    "R4": {"2": "I2C_SCL"},
    "U4": {"3": "GND"},
}


def main():
    out = os.path.dirname(os.path.abspath(__file__))
    rev_a = build("case-b-reference", PARTS, FOOTPRINTS, LANES, POWER_KIND, BOARD)
    rev_b = build("case-b-revb", PARTS, FOOTPRINTS, LANES, POWER_KIND, BOARD, REV_B)
    write_designs(out, (("design-reference.json", rev_a), ("design-revb.json", rev_b)))
    for tag, design in (("rev A", rev_a), ("rev B", rev_b)):
        print(tag, "nets:", nets_of(generate_nets(design)))
        print(tag, "tracks:", len(design["pcb"]["tracks"]), "vias:", len(design["pcb"]["vias"]))


if __name__ == "__main__":
    main()
