# -*- coding: utf-8 -*-
"""合法改版不该被误报：换封装、挪器件、加测试点之后，板鉴必须 0 报。

变体板的官方结果：validate 0 错误、lint 100 分、netcheck 一致（23 焊盘）、drc 0 error。
它用案例 A 的契约来检查——契约描述的是同一套电气设计，只是这版换了封装和位置。
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from banjian import contract, eprj, netlist, rules  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
CASE_A = os.path.join(FIXTURES, "case_a")
VARIANT = os.path.join(FIXTURES, "variant", "board")


class LegitVariantTest(unittest.TestCase):
    def setUp(self):
        self.contract = contract.load(os.path.join(CASE_A, "contract.json"))
        project = eprj.Project.open(VARIANT)
        self.board = netlist.project_netlist(project)[0]

    def test_no_findings_at_all(self):
        self.assertEqual([], rules.run(self.contract, self.board, None))

    def test_variant_differs_from_reference_structurally(self):
        # 变体确实不是参考板的翻版：多一个元件、多一个焊盘、多一个网络成员
        self.assertEqual(10, len(netlist.designators(_live(VARIANT))))
        self.assertEqual(10, len(set(pad.ref for pad in self.board.pads)))
        self.assertEqual(23, len(self.board.pads))
        nets = set(pad.net for pad in self.board.pads)
        self.assertEqual({"3V3", "BYP", "GND", "LED_A", "MCU_EN", "VIN"}, nets)
        self.assertIn("TP1", set(pad.ref for pad in self.board.pads))

    def test_contract_untouched(self):
        # 只有 9 个契约元件；多出来的 TP1 不在契约里，也不该被拿来报错
        self.assertEqual(9, len(self.contract["components"]))
        self.assertNotIn("TP1", self.contract["components"])


def _live(root):
    path = os.path.join(root, "pcb", "PCB1.epcb2")
    records = eprj.read_source(path)
    return eprj.live_records(netlist.pcb_document(records).records)


if __name__ == "__main__":
    unittest.main()
