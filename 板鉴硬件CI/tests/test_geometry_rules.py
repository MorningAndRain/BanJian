# -*- coding: utf-8 -*-
"""案例 C（差分对 + 线宽）的回归测试：参考板干净，改版板命中几何规则。"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from banjian import contract, eprj, geometry, netlist, rules  # noqa: E402

TESTS = os.path.dirname(os.path.abspath(__file__))
CASE_C = os.path.join(TESTS, "fixtures", "case_c")
CASE_A = os.path.join(TESTS, "fixtures", "case_a")


def _json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _project(root):
    return eprj.Project.open(root)


def _board(root):
    return netlist.project_netlist(_project(root))[0]


def _stats(root):
    project = _project(root)
    return geometry.read_copper(project.pcbs[0][1], project.root).stats()


class GeometryExtractTest(unittest.TestCase):
    def test_extract_reproduces_golden_contract(self):
        self.assertEqual(contract.extract(_project(os.path.join(CASE_C, "reference"))),
                         _json(os.path.join(CASE_C, "contract.json")))

    def test_pair_and_lengths(self):
        geo = _json(os.path.join(CASE_C, "contract.json"))["geometry"]
        self.assertEqual(geo["pairs"], {"USB": {"N": "USB_DN", "P": "USB_DP"}})
        self.assertEqual(geo["nets"]["USB_DP"], {"width": 6, "length": 1400.0})
        self.assertEqual(geo["nets"]["USB_DN"], {"width": 6, "length": 1520.0})

    def test_width_is_the_narrowest_segment(self):
        # 差分对 6mil，其余网络走 10mil：契约里记的是每网最小线宽
        geo = _json(os.path.join(CASE_C, "contract.json"))["geometry"]
        self.assertEqual(geo["nets"]["GND"]["width"], 10)
        self.assertEqual(geo["tolerances"], {"width_ratio": 0.9, "skew": 50.0})


class GeometryRulesTest(unittest.TestCase):
    def setUp(self):
        self.contract = contract.load(os.path.join(CASE_C, "contract.json"))

    def test_reference_board_is_clean(self):
        self.assertEqual(rules.run(self.contract, _board(os.path.join(CASE_C, "reference")),
                                   geometry=_stats(os.path.join(CASE_C, "reference"))), [])

    def test_revision_hits_geometry_rules(self):
        findings = rules.run(self.contract, _board(os.path.join(CASE_C, "revb")),
                             geometry=_stats(os.path.join(CASE_C, "revb")),
                             only=("geometry",))
        self.assertEqual([f["rule"] for f in findings], ["GEO001", "GEO002"])
        self.assertIn("USB_DP 的线宽从参考板的 6 mil 塌到 5 mil", findings[0]["message"])
        self.assertIn("两条线差 320 mil（参考板差 120 mil，容差 50 mil）", findings[1]["message"])
        for finding in findings:
            self.assertTrue(finding["file"].endswith("PCB1.epcb2"))
            self.assertGreater(finding["line"], 0)

    def test_other_rule_families_stay_quiet(self):
        board = _board(os.path.join(CASE_C, "revb"))
        self.assertEqual([f["rule"] for f in rules.run(self.contract, board, only=("power",))], [])
        self.assertEqual([f["rule"] for f in rules.run(self.contract, board, only=("interface",))], [])

    def test_without_copper_stats_only_routing_free_rules_run(self):
        # 只给网表、不给铜箔时几何规则自动沉默，不会假报
        self.assertEqual(rules.run(self.contract, _board(os.path.join(CASE_C, "revb")),
                                   only=("geometry",)), [])

    def test_case_a_has_no_geometry_drift(self):
        root = os.path.join(CASE_A, "revb")
        data = contract.load(os.path.join(CASE_A, "contract.json"))
        self.assertEqual(rules.run(data, _board(root), geometry=_stats(root),
                                   only=("geometry",)), [])


if __name__ == "__main__":
    unittest.main()
