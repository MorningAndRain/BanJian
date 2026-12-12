# -*- coding: utf-8 -*-
"""`bj check --sarif` 的回归测试：GitHub 代码扫描能直接吃这个文件。"""

import io
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from banjian import cli, contract, eprj, geometry, netlist, rules, sarif  # noqa: E402

TESTS = os.path.dirname(os.path.abspath(__file__))
CASE_C = os.path.join(TESTS, "fixtures", "case_c")
REFERENCE = os.path.join(CASE_C, "reference")
REVISION = os.path.join(CASE_C, "revb")
CONTRACT = os.path.join(CASE_C, "contract.json")


def _findings(root):
    project = eprj.Project.open(root)
    board = netlist.project_netlist(project)[0]
    copper = geometry.read_copper(project.pcbs[0][1], project.root)
    return rules.run(contract.load(CONTRACT), board, {}, geometry=copper.stats())


class BuildTest(unittest.TestCase):
    def setUp(self):
        self.items = _findings(REVISION)
        self.payload = sarif.build(self.items, "0.5.0")
        self.run = self.payload["runs"][0]
        self.rules = self.run["tool"]["driver"]["rules"]

    def test_shape(self):
        self.assertEqual(self.payload["version"], "2.1.0")
        self.assertIn("sarif", self.payload["$schema"])
        driver = self.run["tool"]["driver"]
        self.assertEqual(driver["name"], "板鉴 bj")
        self.assertEqual(driver["semanticVersion"], "0.5.0")

    def test_rules_cover_every_violation(self):
        ids = [rule["id"] for rule in self.rules]
        self.assertEqual(len(ids), len(set(ids)))
        for item in self.items:
            self.assertIn(item["rule"], ids)
        pair = [rule for rule in self.rules if rule["id"] == "GEO002"][0]
        self.assertIn("差分对", pair["shortDescription"]["text"])
        self.assertTrue(pair["helpUri"].startswith("https://github.com/"))
        self.assertTrue(pair["helpUri"].endswith(".md"))

    def test_results_match_findings(self):
        self.assertEqual(len(self.run["results"]), len(self.items))
        for result, item in zip(self.run["results"], self.items):
            self.assertEqual(result["ruleId"], item["rule"])
            self.assertEqual(result["level"], "error")
            self.assertEqual(result["message"]["text"], item["message"])
            index = [rule["id"] for rule in self.rules].index(item["rule"])
            self.assertEqual(result["ruleIndex"], index)

    def test_location_is_relative(self):
        for result in self.run["results"]:
            physical = result["locations"][0]["physicalLocation"]
            location = physical["artifactLocation"]
            self.assertEqual(location["uriBaseId"], "SRCROOT")
            self.assertFalse(location["uri"].startswith("/"))
            self.assertNotIn("\\", location["uri"])
            self.assertGreaterEqual(physical["region"]["startLine"], 1)

    def test_empty_findings_still_valid(self):
        payload = sarif.build([], "0.5.0")
        self.assertEqual(payload["runs"][0]["results"], [])
        self.assertTrue(payload["runs"][0]["tool"]["driver"]["rules"])

    def test_help_uri_points_at_the_right_case_doc(self):
        uris = {rule["id"]: rule["helpUri"] for rule in self.rules}
        self.assertTrue(uris["IF001"].endswith("/案例B-接口.md"))
        self.assertTrue(uris["INT001"].endswith("/项目说明.md"))
        self.assertTrue(uris["GEO001"].endswith("/案例C-几何.md"))

    def test_markdown_link_in_message_is_neutralised(self):
        item = {"rule": "PWR001", "severity": "error", "file": "pcb/PCB1.epcb2",
                "line": 3, "message": "看 [这里](https://evil.example/x)"}
        result = sarif.build([item], "0.8.0")["runs"][0]["results"][0]
        self.assertNotIn("[这里](", result["message"]["text"])
        self.assertIn("\\[这里\\]", result["message"]["text"])

    def test_fingerprint_survives_line_shift(self):
        base = {"rule": "PWR003", "severity": "error", "file": "pcb/PCB1.epcb2",
                "message": "电源轨 3V3 上没有对地电容"}
        first = dict(base, line=10)
        second = dict(base, line=99)
        one = sarif.build([first], "0.8.0")["runs"][0]["results"][0]
        two = sarif.build([second], "0.8.0")["runs"][0]["results"][0]
        self.assertEqual(one["partialFingerprints"], two["partialFingerprints"])
        self.assertEqual(len(one["partialFingerprints"]["primaryLocationLineHash"]), 16)

    def test_bad_line_falls_back_to_one(self):
        item = {"rule": "IF001", "severity": "error", "file": "pcb/PCB1.epcb2",
                "line": 0, "message": "x"}
        result = sarif.build([item], "0.8.0")["runs"][0]["results"][0]
        self.assertEqual(result["locations"][0]["physicalLocation"]["region"]["startLine"], 1)

    def test_spaces_in_path_are_percent_encoded(self):
        item = {"rule": "GEO001", "severity": "error", "file": "my board/pcb/PCB1.epcb2",
                "line": 5, "message": "x"}
        uri = sarif.build([item], "0.8.0")["runs"][0]["results"][0]["locations"][0][
            "physicalLocation"]["artifactLocation"]["uri"]
        self.assertEqual(uri, "my%20board/pcb/PCB1.epcb2")


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bj-sarif-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _read(self, path):
        with io.open(path, encoding="utf-8") as handle:
            return json.load(handle)

    def test_revision_writes_results_and_exits_one(self):
        out = os.path.join(self.tmp, "bj.sarif")
        code = cli.main(["check", REVISION, "--contract", CONTRACT, "--sarif", out])
        self.assertEqual(code, 1)
        payload = self._read(out)
        self.assertEqual(len(payload["runs"][0]["results"]), 2)
        physical = payload["runs"][0]["results"][0]["locations"][0]["physicalLocation"]
        self.assertTrue(physical["artifactLocation"]["uri"].endswith("pcb/PCB1.epcb2"))

    def test_reference_writes_empty_results_and_exits_zero(self):
        out = os.path.join(self.tmp, "ref.sarif")
        code = cli.main(["check", REFERENCE, "--contract", CONTRACT, "--sarif", out])
        self.assertEqual(code, 0)
        self.assertEqual(self._read(out)["runs"][0]["results"], [])


if __name__ == "__main__":
    unittest.main()
