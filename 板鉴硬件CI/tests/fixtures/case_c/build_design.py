# -*- coding: utf-8 -*-
"""生成案例 C 两块板：案例 B 的电路再加一条 USB 差分对（J3 → J4 直连）。

两块板的原理图与网表一模一样，差别全在铜箔：
  * rev B 把 USB_DP 从 6mil 缩到 5mil —— 仍在 RULE 的 5mil 下限里，官方 DRC 不报；
  * rev B 让 USB_DN 绕一段 U 形，差分对长度差从 120mil 变成 320mil。
"""

import os
import sys

FIXTURES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FIXTURES)

import case_b.build_design as case_b  # noqa: E402
from gen_board import build, generate_nets, nets_of, write_designs  # noqa: E402

POWER_KIND = dict(case_b.POWER_KIND)
BOARD = {"width": 3700, "height": 1050, "layers": 2}

# 差分对的横干线放在最下面一排：USB_DP 在上、USB_DN 在下
LANES = dict(case_b.LANES)
LANES.update({"USB_DP": 800, "USB_DN": 860})

FOOTPRINTS = dict(case_b.FOOTPRINTS)

PARTS = list(case_b.PARTS) + [
    ("J3", ("HDR_2P", "J", 30, ["1:USB_DP", "2:USB_DN"]), "HDR_2P",
     "USB_IN", {"1": "USB_DP", "2": "USB_DN"}, (3200, 700), (300, 700)),
    ("J4", ("HDR_2P", "J", 30, ["1:USB_DP", "2:USB_DN"]), "HDR_2P",
     "USB_OUT", {"1": "USB_DP", "2": "USB_DN"}, (3500, 700), (1500, 700)),
]

TRACE_WIDTH = 10   # gen_board 的默认线宽
PAIR_WIDTH = 6     # 差分对的基线线宽
RULE_TRACK = 5     # 两块板都声明 5mil 下限：6mil 与 5mil 都合法


def tune(design, widths=None, detour=None):
    design["pcb"]["rules"] = {"trackWidth": RULE_TRACK}
    for track in design["pcb"]["tracks"]:
        if widths and track["net"] in widths:
            track["width"] = widths[track["net"]]
    if detour:
        _add_detour(design, *detour)
    return design


def _add_detour(design, net, amount, span=200):
    """把 net 最长的横干线换成 U 形：向下绕 amount/2 再回来，总长 +amount。"""
    tracks = design["pcb"]["tracks"]
    trunk = max((t for t in tracks if t["net"] == net and len(t["points"]) == 2
                 and abs(t["points"][0][1] - t["points"][1][1]) < 1e-9),
                key=lambda t: abs(t["points"][1][0] - t["points"][0][0]))
    (x1, y), (x2, _) = trunk["points"]
    dip = y + amount / 2.0
    trunk["points"] = [[x1, y], [x1 + span, y], [x1 + span, dip],
                       [x2 - span, dip], [x2 - span, y], [x2, y]]
    return trunk


def main():
    out = os.path.dirname(os.path.abspath(__file__))
    widths = {"USB_DP": PAIR_WIDTH, "USB_DN": PAIR_WIDTH}
    rev_a = tune(build("case-c-reference", PARTS, FOOTPRINTS, LANES, POWER_KIND, BOARD),
                 widths=widths)
    rev_b = tune(build("case-c-revb", PARTS, FOOTPRINTS, LANES, POWER_KIND, BOARD),
                 widths={"USB_DP": RULE_TRACK, "USB_DN": PAIR_WIDTH},
                 detour=("USB_DN", 200))
    write_designs(out, (("design-reference.json", rev_a), ("design-revb.json", rev_b)))
    for tag, design in (("rev A", rev_a), ("rev B", rev_b)):
        print(tag, "nets:", nets_of(generate_nets(design)))
        print(tag, "tracks:", len(design["pcb"]["tracks"]), "vias:", len(design["pcb"]["vias"]))


if __name__ == "__main__":
    main()
