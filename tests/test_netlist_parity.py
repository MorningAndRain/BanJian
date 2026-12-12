# -*- coding: utf-8 -*-
"""网表与官方 ``easyeda-eprj3-skill`` 的 ``netlist.js`` 对拍。

黄金文件由官方实现生成：``require('scripts/lib/netlist.js').projectNetlist(<工程目录>)``。
"""

import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from banjian import eprj, netlist

FIXTURE = os.path.join(HERE, "fixtures", "blink")
GOLDEN = os.path.join(HERE, "golden", "blink_pcb_netlist.json")


def normalise(board):
    """把网表压成与黄金文件同构的形态。"""
    return {
        "pcb": board.pcb,
        "pads": sorted("%s.%s=%s" % (p.ref, p.num, p.net) for p in board.pads),
        "nets": dict((name, sorted(p.key for p in pads)) for name, pads in board.nodes.items()),
    }


class NetMetadataTest(unittest.TestCase):
    def test_reads_differential_metadata(self):
        tmp = tempfile.mkdtemp(prefix="bj-meta-")
        self.addCleanup(shutil.rmtree, tmp, True)
        path = os.path.join(tmp, "board.epcb2")

        def line(head, body):
            return (json.dumps(head, separators=(",", ":")) + "||"
                    + json.dumps(body, separators=(",", ":")) + "|")

        lines = [
            line({"type": "DOCHEAD", "ticket": 1}, {"docType": "PCB"}),
            line({"type": "NET", "ticket": 1,
                  "id": json.dumps(["NET", "D_PLUS"], separators=(",", ":"))},
                 {"differentialName": "USB", "isPositiveNet": True}),
            line({"type": "NET", "ticket": 2,
                  "id": json.dumps(["NET", "D_MINUS"], separators=(",", ":"))},
                 {"differentialName": "USB", "isPositiveNet": False}),
        ]
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("\n".join(lines) + "\n")
        table = netlist.net_metadata(path)
        self.assertEqual(
            {"D_PLUS": {"differential": "USB", "positive": True},
             "D_MINUS": {"differential": "USB", "positive": False}},
            table)


class NetlistParityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project = eprj.Project.open(FIXTURE)
        with open(GOLDEN, encoding="utf-8") as handle:
            cls.golden = json.load(handle)
        cls.boards = netlist.project_netlist(cls.project)

    def test_board_count(self):
        self.assertEqual(len(self.boards), 1)

    def test_matches_official_netlist(self):
        got = normalise(self.boards[0])
        self.assertEqual(got["pcb"], self.golden["pcb"])
        self.assertEqual(got["pads"], self.golden["pads"])
        self.assertEqual(got["nets"], self.golden["nets"])

    def test_pad_count(self):
        self.assertEqual(len(self.boards[0].pads), 6)

    def test_designators_resolved(self):
        """PAD_NET 排在 Designator 之前，必须两遍扫描才能拿到位号。"""
        for pad in self.boards[0].pads:
            self.assertRegex(pad.ref, r"^[A-Z]+[0-9]+$", "位号未解析：%r" % pad.ref)

    def test_empty_net_excluded(self):
        self.assertNotIn("", self.boards[0].nodes)


if __name__ == "__main__":
    unittest.main()
