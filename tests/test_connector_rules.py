# -*- coding: utf-8 -*-
"""连接器 pin→net 规则：J1 的第 N 脚换了网络要报出来。"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from banjian import contract, eprj, netlist  # noqa: E402
from banjian.rules import connector  # noqa: E402

TESTS = os.path.dirname(os.path.abspath(__file__))
CASE_A = os.path.join(TESTS, "fixtures", "case_a")


def _pad(ref, num, net):
    return netlist.Pad(ref, num, net, "comp-" + ref, "x.epcb2", 1)


def _board(*pads):
    nodes = {}
    for pad in pads:
        if pad.net:
            nodes.setdefault(pad.net, []).append(pad)
    return netlist.Netlist("PCB1", list(pads), nodes)


def _contract(connectors, components=None, interfaces=None):
    return {
        "rails": {},
        "components": components or {"J1": {"value": "", "pins": {
            "1": {"net": "A", "name": "1"},
            "2": {"net": "B", "name": "2"},
        }}},
        "interfaces": interfaces or {},
        "connectors": connectors,
        "geometry": {},
    }


class ConnectorExtractTest(unittest.TestCase):
    def test_extract_records_connector_pin_nets(self):
        data = contract.extract(eprj.Project.open(os.path.join(CASE_A, "reference")))
        self.assertEqual({"J1": {"1": "VIN", "2": "GND"}}, data["connectors"])


class ConnectorRulesTest(unittest.TestCase):
    def test_pin_net_change_is_reported(self):
        board = _board(_pad("J1", "1", "A"), _pad("J1", "2", "C"))
        found = connector.check(_contract({"J1": {"1": "A", "2": "B"}}), board)
        self.assertEqual(["CONN001"], [item["rule"] for item in found])
        self.assertEqual("2", found[0]["pin"])
        self.assertIn("B", found[0]["message"])
        self.assertIn("C", found[0]["message"])

    def test_same_nets_are_quiet(self):
        board = _board(_pad("J1", "1", "A"), _pad("J1", "2", "B"))
        self.assertEqual([], connector.check(
            _contract({"J1": {"1": "A", "2": "B"}}), board))

    def test_interface_member_is_left_to_if_rules(self):
        board = _board(_pad("J1", "1", "C"), _pad("J1", "2", "B"))
        interfaces = {"I2C": {"members": {"J1": {"1": "SDA"}}}}
        found = connector.check(
            _contract({"J1": {"1": "A", "2": "B"}}, interfaces=interfaces), board)
        self.assertEqual([], found)

    def test_power_named_pin_is_left_to_pwr_rules(self):
        board = _board(_pad("J1", "1", "C"))
        components = {"J1": {"value": "", "pins": {
            "1": {"net": "A", "name": "VDD"}}}}
        found = connector.check(
            _contract({"J1": {"1": "A"}}, components=components), board)
        self.assertEqual([], found)


if __name__ == "__main__":
    unittest.main()
