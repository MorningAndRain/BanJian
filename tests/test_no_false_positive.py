# -*- coding: utf-8 -*-
"""合法改版不该被误报：换封装、挪器件、加测试点之后，板鉴必须 0 报。

变体板的官方结果：validate 0 错误、lint 100 分、netcheck 一致（23 焊盘）、drc 0 error。
它用案例 A 的契约来检查——契约描述的是同一套电气设计，只是这版换了封装和位置。
"""

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from banjian import contract, eprj, geometry, netlist, rules  # noqa: E402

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


class ExtraCopperTest(unittest.TestCase):
    """多出来的铜箔（不属于契约里的任何网络）不该被当成违规。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bj-fp-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = os.path.join(self.tmp, "board")
        shutil.copytree(os.path.join(CASE_A, "reference"), self.root)
        self.pcb = os.path.join(self.root, "pcb", "PCB1.epcb2")

    def test_spare_trace_is_ignored(self):
        self.assertEqual(1, _append_line(self.pcb, "DEBUG_SPARE"))
        board = netlist.project_netlist(eprj.Project.open(self.root))[0]
        copper = geometry.read_copper(self.pcb, self.root)
        stats = copper.stats()
        self.assertIn("DEBUG_SPARE", stats)
        found = rules.run(contract.load(os.path.join(CASE_A, "contract.json")),
                          board, None, geometry=stats)
        self.assertEqual([], found)


def _append_line(path, net):
    with io.open(path, encoding="utf-8") as handle:
        lines = handle.read().splitlines()
    sample = None
    for line in lines:
        head, sep, body = line.partition("||")
        try:
            header = json.loads(head)
        except ValueError:
            continue
        if header.get("type") == "LINE":
            sample = (header, sep, body)
            break
    if sample is None:
        return 0
    payload = json.loads(sample[2].rstrip("|"))
    payload.update({"netName": net, "startX": 100, "startY": 650,
                    "endX": 200, "endY": 650, "width": 10})
    header = dict(sample[0], id=uuid.uuid4().hex[:16])
    line = json.dumps(header, ensure_ascii=False, separators=(",", ":")) + sample[1] \
        + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "|"
    lines.append(line)
    with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")
    return 1


def _live(root):
    path = os.path.join(root, "pcb", "PCB1.epcb2")
    records = eprj.read_source(path)
    return eprj.live_records(netlist.pcb_document(records).records)


if __name__ == "__main__":
    unittest.main()
