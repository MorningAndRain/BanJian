# -*- coding: utf-8 -*-
"""BOM 规则：契约里的物料值和改版板原理图对不上时要报出来。"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from banjian import netlist  # noqa: E402
from banjian.rules import bom  # noqa: E402


def _pad(ref, num, net):
    return netlist.Pad(ref, num, net, "comp-" + ref, "x.epcb2", 1)


def _board(*pads):
    nodes = {}
    for pad in pads:
        if pad.net:
            nodes.setdefault(pad.net, []).append(pad)
    return netlist.Netlist("PCB1", list(pads), nodes)


def _contract(value):
    return {
        "rails": {"3V3": {"voltage": 3.3, "ground": False}},
        "components": {"U3": {"value": value, "pins": {
            "1": {"net": "3V3", "name": "VDD"}}}},
        "interfaces": {},
        "geometry": {},
    }


class BomRulesTest(unittest.TestCase):
    def setUp(self):
        self.board = _board(_pad("U3", "1", "3V3"))

    def test_value_change_is_reported(self):
        schematic = {"U3": {"pins": {"1": "VDD"}, "attrs": {"Value": "TMP110"}}}
        found = bom.check(_contract("TMP112"), self.board, schematic)
        self.assertEqual(["BOM001"], [item["rule"] for item in found])
        self.assertIn("TMP112", found[0]["message"])
        self.assertIn("TMP110", found[0]["message"])

    def test_same_value_is_quiet(self):
        schematic = {"U3": {"pins": {"1": "VDD"}, "attrs": {"Value": "TMP112"}}}
        self.assertEqual([], bom.check(_contract("TMP112"), self.board, schematic))

    def test_missing_schematic_is_not_silent(self):
        found = bom.check(_contract("TMP112"), self.board, None)
        self.assertEqual(["BOM002"], [item["rule"] for item in found])
        self.assertIn("原理图", found[0]["message"])

    def test_empty_contract_values_skip_without_schematic(self):
        self.assertEqual([], bom.check(_contract(""), self.board, None))


if __name__ == "__main__":
    unittest.main()
