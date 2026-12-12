# -*- coding: utf-8 -*-
"""案例 B（I2C 接口）的回归测试：参考板干净，改版板命中线序/上拉漂移。"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from banjian import contract, eprj, netlist, rules  # noqa: E402
from banjian.rules import interface  # noqa: E402

TESTS = os.path.dirname(os.path.abspath(__file__))
CASE_B = os.path.join(TESTS, "fixtures", "case_b")
CASE_A = os.path.join(TESTS, "fixtures", "case_a")


def _json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _board(root, name):
    project = eprj.Project.open(os.path.join(root, name))
    return netlist.project_netlist(project)[0]


class InterfaceExtractTest(unittest.TestCase):
    def test_extract_reproduces_golden_contract(self):
        project = eprj.Project.open(os.path.join(CASE_B, "reference"))
        self.assertEqual(contract.extract(project), _json(os.path.join(CASE_B, "contract.json")))

    def test_i2c_shape(self):
        bus = _json(os.path.join(CASE_B, "contract.json"))["interfaces"]["I2C"]
        self.assertEqual(bus["type"], "i2c")
        self.assertEqual(bus["lines"], {"SCL": "I2C_SCL", "SDA": "I2C_SDA"})
        self.assertEqual(bus["members"]["U3"], {"3": "SCL", "4": "SDA"})
        self.assertEqual(bus["pullups"], {"SCL": ["R3"], "SDA": ["R4"]})

    def test_board_without_bus(self):
        self.assertEqual(_json(os.path.join(CASE_A, "contract.json"))["interfaces"], {})


class PullupRailTest(unittest.TestCase):
    def test_pullup_rail_move_is_reported(self):
        contract_data = {
            "rails": {
                "3V3": {"voltage": 3.3, "ground": False},
                "5V": {"voltage": 5.0, "ground": False},
                "GND": {"voltage": None, "ground": True},
            },
            "components": {
                "U3": {"value": "", "pins": {
                    "1": {"net": "I2C_SDA", "name": "SDA"}}},
                "R4": {"value": "", "pins": {
                    "1": {"net": "I2C_SDA", "name": "1"},
                    "2": {"net": "3V3", "name": "2"}}},
            },
            "interfaces": {"I2C": {
                "type": "i2c",
                "lines": {"SDA": "I2C_SDA"},
                "members": {"U3": {"1": "SDA"}},
                "pullups": {"SDA": ["R4"]},
            }},
            "geometry": {},
        }
        pads = [
            netlist.Pad("U3", "1", "I2C_SDA", "c-U3", "x.epcb2", 1),
            netlist.Pad("R4", "1", "I2C_SDA", "c-R4", "x.epcb2", 2),
            netlist.Pad("R4", "2", "5V", "c-R4", "x.epcb2", 3),
        ]
        board = netlist.Netlist(
            "PCB1", pads, {"I2C_SDA": [pads[0], pads[1]], "5V": [pads[2]]})
        found = interface.check(contract_data, board)
        self.assertEqual(["IF003"], [item["rule"] for item in found])
        self.assertIn("3V3", found[0]["message"])
        self.assertIn("5V", found[0]["message"])


class InterfaceRulesTest(unittest.TestCase):
    def setUp(self):
        self.contract = contract.load(os.path.join(CASE_B, "contract.json"))

    def test_reference_board_is_clean(self):
        self.assertEqual(rules.run(self.contract, _board(CASE_B, "reference")), [])

    def test_revision_hits_interface_rules(self):
        findings = rules.run(self.contract, _board(CASE_B, "revb"))
        self.assertEqual([f["rule"] for f in findings], ["IF001", "IF001", "IF001", "IF002"])
        self.assertIn("U3 的 SCL 接在第 4 脚", findings[0]["message"])
        self.assertIn("U4 不再接在 I2C 的 SCL 线上", findings[1]["message"])
        self.assertIn("现在接 GND", findings[1]["message"])
        self.assertIn("U3 的 SDA 接在第 3 脚", findings[2]["message"])
        self.assertEqual(findings[3]["message"], "R4 的上拉从 SDA 挪到了 SCL")
        for finding in findings:
            self.assertTrue(finding["file"].endswith("PCB1.epcb2"))
            self.assertGreater(finding["line"], 0)

    def test_power_rules_stay_quiet(self):
        self.assertEqual([f["rule"] for f in rules.run(
            self.contract, _board(CASE_B, "revb"), only=("power",))], [])


if __name__ == "__main__":
    unittest.main()
