# -*- coding: utf-8 -*-
"""案例 A（电源域）的回归测试：参考板干净，改版板命中 PWR001–PWR004。"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from banjian import contract, eprj, netlist, rules  # noqa: E402
from banjian.rules import power  # noqa: E402

CASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "case_a")


def _json(name):
    with open(os.path.join(CASE, name), "r", encoding="utf-8") as handle:
        return json.load(handle)


def _board(name):
    project = eprj.Project.open(os.path.join(CASE, name))
    return netlist.project_netlist(project)[0]


class ContractExtractTest(unittest.TestCase):
    def test_extract_reproduces_golden_contract(self):
        project = eprj.Project.open(os.path.join(CASE, "reference"))
        self.assertEqual(contract.extract(project), _json("contract.json"))

    def test_rails_and_pin_names(self):
        data = _json("contract.json")
        self.assertEqual(sorted(data["rails"]), ["3V3", "GND", "VIN"])
        self.assertTrue(data["rails"]["GND"]["ground"])
        self.assertAlmostEqual(data["rails"]["3V3"]["voltage"], 3.3)
        self.assertEqual(data["components"]["U2"]["pins"]["1"]["name"], "VDD")
        self.assertEqual(data["components"]["U1"]["pins"]["5"], {"net": "3V3", "name": "VOUT"})

    def test_guess_voltage(self):
        self.assertAlmostEqual(contract.guess_voltage("3V3"), 3.3)
        self.assertAlmostEqual(contract.guess_voltage("5V"), 5.0)
        self.assertAlmostEqual(contract.guess_voltage("1V8"), 1.8)
        self.assertIsNone(contract.guess_voltage("VIN"))


class DeratingTest(unittest.TestCase):
    def setUp(self):
        pad = netlist.Pad("U9", "1", "3V3", "comp-U9", "x.epcb2", 1)
        self.board = netlist.Netlist("PCB1", [pad], {"3V3": [pad]})
        self.contract = {
            "rails": {"3V3": {"voltage": 3.3, "ground": False}},
            "components": {"U9": {"value": "", "pins": {
                "1": {"net": "3V3", "name": "VDD"}}}},
            "interfaces": {},
            "geometry": {},
        }

    def test_without_derating_the_absolute_limit_is_used(self):
        catalog = {"parts": {"U9": {"maxV": 3.6}}}
        self.assertEqual([], power.check(self.contract, self.board, catalog))

    def test_per_part_derating_tightens_the_limit(self):
        catalog = {"parts": {"U9": {"maxV": 3.6, "derating": 0.8}}}
        found = power.check(self.contract, self.board, catalog)
        self.assertEqual(["PWR002"], [item["rule"] for item in found])
        self.assertIn("降额", found[0]["message"])

    def test_global_derating_tightens_the_limit(self):
        catalog = {"derating": 0.8, "parts": {"U9": {"maxV": 3.6}}}
        found = power.check(self.contract, self.board, catalog)
        self.assertEqual(["PWR002"], [item["rule"] for item in found])


class PowerRulesTest(unittest.TestCase):
    def test_rail_without_reference_decoupling_is_quiet(self):
        pad = netlist.Pad("U9", "1", "VREF", "comp-U9", "x.epcb2", 1)
        board = netlist.Netlist("PCB1", [pad], {"VREF": [pad]})
        data = {
            "rails": {"VREF": {"voltage": None, "ground": False}},
            "components": {"U9": {"value": "", "pins": {
                "1": {"net": "VREF", "name": "VDD"}}}},
            "interfaces": {},
            "geometry": {},
        }
        self.assertEqual([], power.check(data, board))

    def setUp(self):
        self.catalog = _json("parts.json")
        self.contract = contract.load(os.path.join(CASE, "contract.json"))

    def test_reference_board_is_clean(self):
        self.assertEqual(rules.run(self.contract, _board("reference"), self.catalog), [])

    def test_revision_hits_four_rules(self):
        findings = rules.run(self.contract, _board("revb"), self.catalog)
        self.assertEqual([f["rule"] for f in findings],
                         ["PWR001", "PWR002", "PWR004", "PWR003"])

    def test_pwr003_is_a_warning(self):
        findings = rules.run(self.contract, _board("revb"), self.catalog)
        pwr003 = [item for item in findings if item["rule"] == "PWR003"][0]
        self.assertEqual("warning", pwr003["severity"])

    def test_findings_point_at_the_pad(self):
        findings = rules.run(self.contract, _board("revb"), self.catalog)
        by_rule = dict((f["rule"], f) for f in findings)
        self.assertEqual(by_rule["PWR001"]["ref"], "U2")
        self.assertEqual(by_rule["PWR001"]["pin"], "1")
        self.assertEqual(by_rule["PWR001"]["expected"], "3V3")
        self.assertEqual(by_rule["PWR001"]["actual"], "VIN")
        self.assertEqual(by_rule["PWR004"]["pin"], "2")
        self.assertTrue(by_rule["PWR003"]["message"].startswith("电源轨 3V3"))
        for finding in findings:
            self.assertTrue(finding["file"].endswith("PCB1.epcb2"))
            self.assertGreater(finding["line"], 0)


if __name__ == "__main__":
    unittest.main()
