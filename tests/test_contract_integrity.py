# -*- coding: utf-8 -*-
"""契约完整性（INT）与解析严格性回归：这些用例以前都是「静默通过」。"""

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from banjian import contract, eprj, netlist, rules, sch  # noqa: E402
from banjian.rules import integrity  # noqa: E402

FIXTURES = os.path.join(HERE, "fixtures")
CASE_A = os.path.join(FIXTURES, "case_a")
CASE_C = os.path.join(FIXTURES, "case_c")


def _copy_board(source, target):
    shutil.copytree(source, target)
    return os.path.join(target, "pcb", "PCB1.epcb2")


def _read_lines(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read().splitlines()


def _write_lines(path, lines):
    with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")


def _rewrite_pad_net(path, old, new):
    lines = _read_lines(path)
    done = 0
    out = []
    for line in lines:
        if "PAD_NET" in line and not done:
            head, sep, body = line.partition("||")
            try:
                payload = json.loads(body.rstrip("|"))
            except ValueError:
                payload = None
            if payload and payload.get("padNet") == old:
                payload["padNet"] = new
                line = head + sep + json.dumps(
                    payload, ensure_ascii=False, separators=(",", ":")) + "|"
                done += 1
        out.append(line)
    _write_lines(path, out)
    return done


def _rewrite_pad_net_id(path):
    lines = _read_lines(path)
    count = 0
    out = []
    for line in lines:
        if "PAD_NET" in line:
            head, sep, body = line.partition("||")
            try:
                header = json.loads(head)
            except ValueError:
                header = None
            if header and header.get("type") == "PAD_NET":
                header["id"] = "drifted"
                line = json.dumps(header, ensure_ascii=False,
                                  separators=(",", ":")) + sep + body
                count += 1
        out.append(line)
    _write_lines(path, out)
    return count


class ParserStrictnessTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bj-int-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_pad_net_id_drift_raises(self):
        path = _copy_board(os.path.join(CASE_A, "revb"), os.path.join(self.tmp, "b"))
        self.assertGreater(_rewrite_pad_net_id(path), 0)
        with self.assertRaises(eprj.SourceError) as caught:
            netlist.pcb_netlist(path)
        self.assertIn("PAD_NET", str(caught.exception))


class ContractLoadTest(unittest.TestCase):
    def setUp(self):
        self.data = contract.load(os.path.join(CASE_A, "contract.json"))

    def _roundtrip(self, mutate):
        payload = json.loads(json.dumps(self.data))
        mutate(payload)
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8")
        try:
            json.dump(payload, handle, ensure_ascii=False)
        finally:
            handle.close()
        self.addCleanup(os.unlink, handle.name)
        with self.assertRaises(contract.ContractError):
            contract.load(handle.name)

    def test_missing_interfaces_section(self):
        self._roundtrip(lambda data: data.pop("interfaces"))

    def test_empty_components(self):
        self._roundtrip(lambda data: data.update({"components": {}}))

    def test_pair_points_to_unknown_net(self):
        source = contract.load(os.path.join(CASE_C, "contract.json"))
        source["geometry"]["nets"]["USB_XX"] = source["geometry"]["nets"].pop("USB_DP")
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8")
        try:
            json.dump(source, handle, ensure_ascii=False)
        finally:
            handle.close()
        self.addCleanup(os.unlink, handle.name)
        with self.assertRaises(contract.ContractError) as caught:
            contract.load(handle.name)
        self.assertIn("USB_DP", str(caught.exception))


class IntegrityRulesTest(unittest.TestCase):
    def setUp(self):
        self.data = contract.load(os.path.join(CASE_A, "contract.json"))
        self.board = netlist.pcb_netlist(os.path.join(CASE_A, "reference", "pcb", "PCB1.epcb2"))
        self.tmp = tempfile.mkdtemp(prefix="bj-int-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_contract_rail_missing_on_board(self):
        self.data["rails"]["NOT_ON_BOARD"] = {"voltage": 5.0, "ground": False}
        found = integrity.check(self.data, self.board)
        self.assertEqual(["INT003"], [item["rule"] for item in found])

    def test_ground_pin_must_connect_ground(self):
        path = _copy_board(os.path.join(CASE_A, "reference"), os.path.join(self.tmp, "g"))
        self.assertEqual(1, _rewrite_pad_net(path, "GND", "3V3"))
        board = netlist.pcb_netlist(path)
        found = rules.run(self.data, board, None)
        rules_hit = [item for item in found if item["rule"] == "PWR001"]
        self.assertEqual(1, len(rules_hit))
        self.assertIn("应接地", rules_hit[0]["message"])

    def test_unknown_component_in_contract(self):
        self.board.pads = [pad for pad in self.board.pads if pad.ref != "U2"]
        found = integrity.check(self.data, self.board)
        self.assertEqual(["INT001"], [item["rule"] for item in found])


class ContractShapeTest(unittest.TestCase):
    """契约是人审、手改的；结构错误必须干净地报 ContractError。"""

    def setUp(self):
        self.data = contract.load(os.path.join(CASE_A, "contract.json"))
        self.tmp = tempfile.mkdtemp(prefix="bj-shape-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _write(self, data, name="contract.json"):
        path = os.path.join(self.tmp, name)
        with io.open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False)
        return path

    def test_null_rail_rejected(self):
        self.data["rails"]["GND"] = None
        with self.assertRaises(contract.ContractError):
            contract.load(self._write(self.data))

    def test_nan_voltage_rejected(self):
        self.data["rails"]["3V3"]["voltage"] = float("nan")
        with self.assertRaises(contract.ContractError):
            contract.load(self._write(self.data))

    def test_nonfinite_tolerance_rejected(self):
        self.data["geometry"]["tolerances"]["width_ratio"] = float("inf")
        with self.assertRaises(contract.ContractError):
            contract.load(self._write(self.data))


class VacuousContractTest(unittest.TestCase):
    def setUp(self):
        self.data = contract.load(os.path.join(CASE_A, "contract.json"))
        self.data["rails"] = {}
        self.data["interfaces"] = {}
        self.data["geometry"]["nets"] = {}
        self.data["geometry"]["pairs"] = {}
        self.board = netlist.pcb_netlist(
            os.path.join(CASE_A, "reference", "pcb", "PCB1.epcb2"))

    def test_empty_constraints_are_flagged(self):
        found = integrity.check(self.data, self.board)
        self.assertIn("INT000", [item["rule"] for item in found])

    def test_empty_ground_set_does_not_spam_pwr001(self):
        found = rules.run(self.data, self.board)
        self.assertEqual(["INT000"], [item["rule"] for item in found])


class SameSheetMergeTest(unittest.TestCase):
    def test_pins_and_attrs_are_merged(self):
        merged = {}
        sch._merge_component(merged, "U1",
                             {"pins": {"1": "A"}, "attrs": {"Designator": "U1"}}, "x", 1)
        sch._merge_component(merged, "U1",
                             {"pins": {"2": "B"}, "attrs": {"Value": "X"}}, "x", 2)
        self.assertEqual({"1": "A", "2": "B"}, merged["U1"]["pins"])
        self.assertEqual("X", merged["U1"]["attrs"]["Value"])

    def test_conflicting_pin_name_raises(self):
        merged = {}
        sch._merge_component(merged, "U1", {"pins": {"1": "A"}, "attrs": {}}, "x", 1)
        with self.assertRaises(eprj.SourceError):
            sch._merge_component(merged, "U1", {"pins": {"1": "B"}, "attrs": {}}, "x", 2)


class MultiSheetTest(unittest.TestCase):
    class _Stub(object):
        def __init__(self, sheets):
            self.sheets = sheets

    def test_project_pins_reads_every_sheet(self):
        project = self._Stub([("S1", "p1", "a.esch2"), ("S1", "p2", "b.esch2")])
        seen = []

        def fake(path):
            seen.append(path)
            return {"U%d" % len(seen): {"pins": {"1": "VDD"}, "attrs": {}}}

        with mock.patch.object(sch, "sheet_pins", fake):
            merged = sch.project_pins(project)
        self.assertEqual(["a.esch2", "b.esch2"], seen)
        self.assertEqual({"U1", "U2"}, set(merged))

    def test_conflicting_ref_raises(self):
        project = self._Stub([("S1", "p1", "a.esch2"), ("S1", "p2", "b.esch2")])
        pages = {
            "a.esch2": {"U1": {"pins": {"1": "VDD"}, "attrs": {}}},
            "b.esch2": {"U1": {"pins": {"1": "GND"}, "attrs": {}}},
        }

        with mock.patch.object(sch, "sheet_pins", lambda path: pages[path]):
            with self.assertRaises(eprj.SourceError):
                sch.project_pins(project)

    def test_disjoint_pins_merge_across_sheets(self):
        project = self._Stub([("S1", "p1", "a.esch2"), ("S1", "p2", "b.esch2")])
        pages = {
            "a.esch2": {"U1": {"pins": {"1": "VDD"}, "attrs": {}}},
            "b.esch2": {"U1": {"pins": {"2": "GND"}, "attrs": {}}},
        }
        with mock.patch.object(sch, "sheet_pins", lambda path: pages[path]):
            merged = sch.project_pins(project)
        self.assertEqual({"1": "VDD", "2": "GND"}, merged["U1"]["pins"])


if __name__ == "__main__":
    unittest.main()
