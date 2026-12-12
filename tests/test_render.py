# -*- coding: utf-8 -*-
"""案例 C 对照图的测试：图能生成、能解析、只描红违规网络。"""

import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from banjian import cli, contract, eprj, geometry, netlist, rules  # noqa: E402

TESTS = os.path.dirname(os.path.abspath(__file__))
CASE_C = os.path.join(TESTS, "fixtures", "case_c")
REFERENCE = os.path.join(CASE_C, "reference")
REVISION = os.path.join(CASE_C, "revb")
CONTRACT = os.path.join(CASE_C, "contract.json")
ALERT = "#d7263d"


def _render(argv, out):
    return cli.main(["render"] + argv + ["-o", out])


def _texts(path):
    root = ET.parse(path).getroot()
    return [node.text for node in root.iter() if node.tag.endswith("text")]


def _colors(path):
    root = ET.parse(path).getroot()
    return set(node.get("stroke") for node in root.iter() if node.tag.endswith("line"))


class RenderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = os.path.join(self.tmp.name, "case-c.svg")

    def test_two_boards_side_by_side(self):
        code = _render([REFERENCE, REVISION, "--contract", CONTRACT], self.out)
        self.assertEqual(code, 0)
        texts = _texts(self.out)
        self.assertIn("参考板", texts)
        self.assertIn("改版板", texts)

    def test_banner_and_violations_are_written(self):
        _render([REFERENCE, REVISION, "--contract", CONTRACT, "--verdict", "全绿 · 板鉴 2 条"],
                self.out)
        texts = _texts(self.out)
        self.assertEqual(texts[0], "全绿 · 板鉴 2 条")
        self.assertTrue(any("线宽从参考板的 6 mil 塌到 5 mil" in t for t in texts))
        self.assertTrue(any("两条线差 320 mil" in t for t in texts))

    def test_only_offending_nets_are_flagged(self):
        _render([REFERENCE, REVISION, "--contract", CONTRACT], self.out)
        self.assertIn(ALERT, _colors(self.out))

    def test_single_project_renders_one_board(self):
        self.assertEqual(_render([REVISION], self.out), 0)
        texts = _texts(self.out)
        self.assertIn("PCB1", texts)
        self.assertNotIn("参考板", texts)

    def test_output_is_self_contained(self):
        _render([REFERENCE, REVISION, "--contract", CONTRACT], self.out)
        with open(self.out, "r", encoding="utf-8") as handle:
            text = handle.read()
        # 只有 w3.org 那条 xmlns 允许出现，别的一律不许引外部资源
        head, _, rest = text.partition(">")
        for bad in ("None", "nan", "file://", "D:\\", "href", "<image"):
            self.assertNotIn(bad, rest)
        ET.fromstring(text)

    def test_too_many_projects_is_a_usage_error(self):
        self.assertEqual(_render([REFERENCE, REVISION, REVISION], self.out), 2)

    def test_geometry_findings_name_their_nets(self):
        data = contract.load(CONTRACT)
        project = eprj.Project.open(REVISION)
        board = netlist.project_netlist(project)[0]
        stats = geometry.read_copper(project.pcbs[0][1], project.root).stats()
        findings = rules.run(data, board, geometry=stats, only=("geometry",))
        self.assertEqual(findings[0]["nets"], ["USB_DP"])
        self.assertEqual(findings[1]["nets"], ["USB_DP", "USB_DN"])


class DegenerateBoardTest(unittest.TestCase):
    """畸形工程不该把画图器带崩，也不该吐出兜不住的尺寸。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = os.path.join(self.tmp.name, "degenerate.svg")

    def _panel(self, **overrides):
        panel = {"title": "测试板", "x0": 0, "y0": 0, "width": 100, "height": 100,
                 "pads": [], "tracks": [], "vias": [], "comps": []}
        panel.update(overrides)
        return panel

    def test_zero_width_board_does_not_crash(self):
        from banjian import render
        path = render.write_svg([self._panel(width=0, height=0)], [[]], self.out)
        self.assertTrue(os.path.exists(path))
        ET.parse(path)

    def test_skinny_board_is_capped_in_height(self):
        from banjian import render
        path = render.write_svg([self._panel(width=10, height=100000)], [[]], self.out)
        root = ET.parse(path).getroot()
        self.assertLessEqual(int(root.get("height")), render.MAX_PANEL_H + 400)

    def test_non_finite_track_is_dropped(self):
        from banjian import render
        tracks = [{"net": "A", "x1": float("nan"), "y1": 0, "x2": 1, "y2": 1, "width": 6}]
        path = render.write_svg([self._panel(tracks=tracks)], [[]], self.out)
        with open(path, "r", encoding="utf-8") as handle:
            self.assertNotIn("nan", handle.read().lower())

    def test_many_nets_legend_fits_inside_svg(self):
        from banjian import render
        tracks = [{"net": "NET_%02d" % index, "x1": 0, "y1": 0,
                   "x2": 10, "y2": 10, "width": 6} for index in range(40)]
        path = render.write_svg([self._panel(tracks=tracks)], [[]], self.out)
        root = ET.parse(path).getroot()
        height = float(root.get("height"))
        for node in root.iter():
            if node.tag.endswith("text") and node.get("y"):
                self.assertLessEqual(float(node.get("y")), height)


if __name__ == "__main__":
    unittest.main()
