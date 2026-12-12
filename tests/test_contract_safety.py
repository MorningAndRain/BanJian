# -*- coding: utf-8 -*-
"""契约抽取的安全边界：没有原理图、引脚名缺失、地网识别。"""

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from banjian import contract, eprj, netlist, rules, sch  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
CASE_A = os.path.join(FIXTURES, "case_a")


def _read_lines(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read().splitlines()


def _write_lines(path, lines):
    with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")


def _rewrite_pad_net(path, ref, num, new_net):
    """把某个位号/焊盘的 padNet 改成 new_net，返回改了几条。"""
    board = netlist.pcb_netlist(path)
    target = next(pad for pad in board.pads if pad.ref == ref and pad.num == num)
    lines = _read_lines(path)
    changed = 0
    out = []
    for line in lines:
        if '"type":"PAD_NET"' in line:
            head, sep, body = line.partition("||")
            try:
                parsed = json.loads(json.loads(head)["id"])
                payload = json.loads(body.rstrip("|"))
            except (ValueError, KeyError, TypeError):
                out.append(line)
                continue
            if (parsed[0] == "PAD_NET" and parsed[1] == target.component
                    and str(parsed[2]) == str(num)):
                payload["padNet"] = new_net
                line = head + sep + json.dumps(
                    payload, ensure_ascii=False, separators=(",", ":")) + "|"
                changed += 1
        out.append(line)
    _write_lines(path, out)
    return changed


class ExtractSafetyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bj-safety-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _copy_reference(self):
        root = os.path.join(self.tmp, "board")
        shutil.copytree(os.path.join(CASE_A, "reference"), root)
        return root

    def test_extract_without_schematic_fails(self):
        root = self._copy_reference()
        shutil.rmtree(os.path.join(root, "sch"))
        with self.assertRaises(contract.ContractError):
            contract.extract(eprj.Project.open(root))

    def test_extract_with_partial_pin_names_fails(self):
        project = eprj.Project.open(os.path.join(CASE_A, "reference"))
        partial = {"U1": {"pins": {"1": "VOUT"}, "attrs": {}}}
        with mock.patch.object(sch, "project_pins", return_value=partial):
            with self.assertRaises(contract.ContractError) as caught:
                contract.extract(project)
        self.assertIn("引脚名", str(caught.exception))

    def test_allow_unnamed_is_explicit_opt_in(self):
        project = eprj.Project.open(os.path.join(CASE_A, "reference"))
        partial = {"U1": {"pins": {"1": "VOUT"}, "attrs": {}}}
        with mock.patch.object(sch, "project_pins", return_value=partial):
            data = contract.extract(project, allow_unnamed=True)
        self.assertEqual("", data["components"]["U2"]["pins"]["1"]["name"])

    def test_gnd_pin_on_unusual_ground_net_is_ground(self):
        root = self._copy_reference()
        path = os.path.join(root, "pcb", "PCB1.epcb2")
        self.assertEqual(1, _rewrite_pad_net(path, "U2", "3", "SENSOR_GND"))
        project = eprj.Project.open(root)
        data = contract.extract(project)
        self.assertTrue(data["rails"]["SENSOR_GND"]["ground"])
        board = netlist.project_netlist(project)[0]
        self.assertEqual([], rules.run(data, board))

    def test_gnd_pin_short_to_power_rail_is_not_blessed(self):
        root = self._copy_reference()
        path = os.path.join(root, "pcb", "PCB1.epcb2")
        self.assertEqual(1, _rewrite_pad_net(path, "U2", "3", "3V3"))
        project = eprj.Project.open(root)
        data = contract.extract(project)
        self.assertFalse(data["rails"]["3V3"]["ground"])
        board = netlist.project_netlist(project)[0]
        findings = rules.run(data, board)
        self.assertIn("PWR001", [item["rule"] for item in findings])


class PinClassTest(unittest.TestCase):
    def test_common_power_pin_names(self):
        for name in ("AVDD33", "DVDD18", "PVDD", "VDD_IO", "VCCIO"):
            self.assertTrue(contract.POWER_PINS.match(name), name)

    def test_common_ground_pin_names(self):
        for name in ("GND", "AGND", "DGND", "PGND", "GNDA", "GND_P", "AGND_P"):
            self.assertTrue(contract.GROUND_PINS.match(name), name)


if __name__ == "__main__":
    unittest.main()
