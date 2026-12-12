# -*- coding: utf-8 -*-
"""案例 C（差分对 + 线宽）的回归测试：参考板干净，改版板命中几何规则。"""

import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from banjian import contract, eprj, geometry, netlist, rules  # noqa: E402
from banjian.rules import geometry as geometry_rules  # noqa: E402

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
        self.assertEqual(geo["nets"]["USB_DP"],
                         {"width": 6, "length": 1400.0, "vias": 4, "layers": [1, 2]})
        self.assertEqual(geo["nets"]["USB_DN"],
                         {"width": 6, "length": 1520.0, "vias": 4, "layers": [1, 2]})

    def test_width_is_the_narrowest_segment(self):
        # 差分对 6mil，其余网络走 10mil：契约里记的是每网最小线宽
        geo = _json(os.path.join(CASE_C, "contract.json"))["geometry"]
        self.assertEqual(geo["nets"]["GND"]["width"], 10)
        self.assertEqual(geo["tolerances"], {"width_ratio": 0.9, "skew": 50.0})


class _Copper(object):
    def __init__(self, stats):
        self._stats = stats

    def stats(self):
        return self._stats


class PairMetadataTest(unittest.TestCase):
    def test_native_metadata_pair_is_used(self):
        stats = {
            "D_PLUS": {"width": 6, "length": 100.0, "vias": 0, "layers": [2]},
            "D_MINUS": {"width": 6, "length": 100.0, "vias": 0, "layers": [2]},
        }
        metadata = {
            "D_PLUS": {"differential": "USB", "positive": True},
            "D_MINUS": {"differential": "USB", "positive": False},
        }
        data = contract.extract_geometry(_Copper(stats), metadata)
        self.assertEqual({"USB": {"P": "D_PLUS", "N": "D_MINUS"}}, data["pairs"])

    def test_regex_fallback_still_works(self):
        stats = {
            "USB_DP": {"width": 6, "length": 100.0, "vias": 0, "layers": [2]},
            "USB_DN": {"width": 6, "length": 100.0, "vias": 0, "layers": [2]},
        }
        data = contract.extract_geometry(_Copper(stats), {})
        self.assertEqual({"USB": {"P": "USB_DP", "N": "USB_DN"}}, data["pairs"])

    def test_non_string_differential_name_is_ignored(self):
        stats = {
            "D_PLUS": {"width": 6, "length": 100.0, "vias": 0, "layers": [2]},
            "D_MINUS": {"width": 6, "length": 100.0, "vias": 0, "layers": [2]},
        }
        metadata = {
            "D_PLUS": {"differential": {"bad": 1}, "positive": True},
            "D_MINUS": {"differential": {"bad": 1}, "positive": False},
        }
        data = contract.extract_geometry(_Copper(stats), metadata)
        self.assertEqual({}, data["pairs"])


class CopperPrimitiveTest(unittest.TestCase):
    def test_poly_is_counted_as_unsupported(self):
        tmp = tempfile.mkdtemp(prefix="bj-copper-")
        self.addCleanup(shutil.rmtree, tmp, True)
        path = os.path.join(tmp, "board.epcb2")

        def line(head, body):
            return (json.dumps(head, separators=(",", ":")) + "||"
                    + json.dumps(body, separators=(",", ":")) + "|")

        lines = [
            line({"type": "DOCHEAD", "ticket": 1}, {"docType": "PCB"}),
            line({"type": "LINE", "ticket": 1, "id": "L1"},
                 {"netName": "USB_DP", "layerId": 1, "width": 6,
                  "startX": 0, "startY": 0, "endX": 10, "endY": 0}),
            line({"type": "POLY", "ticket": 2, "id": "P1"},
                 {"netName": "USB_DP", "layerId": 1, "width": 10,
                  "polyType": "NORMAL", "path": [0, 0, "L", 10, 0, 10, 10]}),
            line({"type": "VIA", "ticket": 3, "id": "V1"},
                 {"netName": "USB_DP", "centerX": 5, "centerY": 5,
                  "viaDiameter": 20, "holeDiameter": 10}),
        ]
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("\n".join(lines) + "\n")
        copper = geometry.read_copper(path)
        self.assertEqual({"USB_DP": 1}, copper.unsupported)
        stats = copper.stats()["USB_DP"]
        self.assertEqual(1, stats["unsupported"])
        self.assertEqual(1, stats["vias"])


class UnsupportedPairExtractTest(unittest.TestCase):
    def test_pair_with_poly_fails_extraction(self):
        stats = {
            "D_PLUS": {"width": 6, "length": 100.0, "vias": 0, "layers": [2]},
            "D_MINUS": {"width": 6, "length": 100.0, "vias": 0, "layers": [2]},
        }
        copper = _Copper(stats)
        copper.unsupported = {"D_PLUS": 1}
        metadata = {
            "D_PLUS": {"differential": "USB", "positive": True},
            "D_MINUS": {"differential": "USB", "positive": False},
        }
        with self.assertRaises(contract.ContractError):
            contract.extract_geometry(copper, metadata)


class GeometryDriftTest(unittest.TestCase):
    def _data(self, vias, layers):
        return {
            "rails": {}, "components": {}, "interfaces": {},
            "geometry": {
                "tolerances": {"width_ratio": 0.9, "skew": 50.0},
                "nets": {
                    "USB_DP": {"width": 6, "length": 100.0,
                               "vias": vias, "layers": layers},
                    "USB_DN": {"width": 6, "length": 100.0,
                               "vias": vias, "layers": layers},
                },
                "pairs": {"USB": {"P": "USB_DP", "N": "USB_DN"}},
            },
        }

    def _stats(self, vias, layers):
        return {
            "USB_DP": {"file": "x.epcb2", "line": 1, "width": 6,
                       "length": 100.0, "vias": vias, "layers": layers},
            "USB_DN": {"file": "x.epcb2", "line": 2, "width": 6,
                       "length": 100.0, "vias": vias, "layers": layers},
        }

    def test_more_vias_on_pair_is_reported(self):
        stats = self._stats(2, [2])
        stats["USB_DN"]["vias"] = 0
        found = geometry_rules.check(self._data(0, [2]), None, geometry=stats)
        self.assertEqual(["GEO003"], [item["rule"] for item in found])
        self.assertEqual("warning", found[0]["severity"])
        self.assertIn("过孔", found[0]["message"])

    def test_layer_change_on_pair_is_reported(self):
        stats = self._stats(0, [1, 2])
        stats["USB_DN"]["layers"] = [2]
        found = geometry_rules.check(self._data(0, [2]), None, geometry=stats)
        self.assertEqual(["GEO003"], [item["rule"] for item in found])
        self.assertIn("走线层", found[0]["message"])

    def test_fewer_vias_is_quiet(self):
        found = geometry_rules.check(self._data(4, [2]), None,
                                     geometry=self._stats(2, [2]))
        self.assertEqual([], found)

    def test_unsupported_copper_on_pair_is_reported(self):
        stats = self._stats(0, [2])
        stats["USB_DP"]["unsupported"] = 1
        found = geometry_rules.check(self._data(0, [2]), None, geometry=stats)
        self.assertEqual(["GEO004"], [item["rule"] for item in found])
        self.assertIn("POLY", found[0]["message"])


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
