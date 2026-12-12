# -*- coding: utf-8 -*-
"""`bj diff` 的回归测试：只有「把约束改松」才该报错。"""

import io
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from banjian import cli, diff  # noqa: E402

CONTRACT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "fixtures", "case_c", "contract.json")


def _load():
    with io.open(CONTRACT, encoding="utf-8") as handle:
        return json.load(handle)


class CompareTest(unittest.TestCase):
    def test_same_contract_is_quiet(self):
        self.assertEqual(diff.compare(_load(), _load()), [])

    def test_missing_rail_is_looser(self):
        data = _load()
        del data["rails"]["GND"]
        changes = diff.compare(_load(), data)
        self.assertEqual([item["path"] for item in changes], ["rails.GND"])
        self.assertTrue(changes[0]["looser"])
        self.assertIn("整条电源轨", diff.describe(changes[0]))

    def test_member_removed_is_looser(self):
        data = _load()
        del data["interfaces"]["I2C"]["members"]["U3"]["3"]
        changes = diff.compare(_load(), data)
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]["path"], "interfaces.I2C.members.U3.3")
        self.assertTrue(changes[0]["looser"])

    def test_pullup_removed_is_looser(self):
        data = _load()
        data["interfaces"]["I2C"]["pullups"]["SDA"] = []
        changes = diff.compare(_load(), data)
        self.assertEqual([(item["path"], item["looser"]) for item in changes],
                         [("interfaces.I2C.pullups.SDA", True)])

    def test_tolerance_loosened(self):
        data = _load()
        data["geometry"]["tolerances"]["width_ratio"] = 0.7
        data["geometry"]["tolerances"]["skew"] = 100
        changes = diff.compare(_load(), data)
        self.assertEqual(sorted(item["path"] for item in changes),
                         ["geometry.tolerances.skew", "geometry.tolerances.width_ratio"])
        self.assertTrue(all(item["looser"] for item in changes))

    def test_tolerance_tightened_is_not_looser(self):
        data = _load()
        data["geometry"]["tolerances"]["width_ratio"] = 0.95
        changes = diff.compare(_load(), data)
        self.assertEqual(len(changes), 1)
        self.assertFalse(changes[0]["looser"])

    def test_geometry_entry_removed_is_looser(self):
        data = _load()
        del data["geometry"]["nets"]["USB_DP"]
        changes = diff.compare(_load(), data)
        self.assertTrue(changes)
        self.assertTrue(all(item["looser"] for item in changes))

    def test_pin_change_is_looser(self):
        data = _load()
        data["components"]["U3"]["pins"]["3"]["net"] = "GND"
        changes = diff.compare(_load(), data)
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]["path"], "components.U3.pins.3.net")
        self.assertTrue(changes[0]["looser"])

    def test_removed_component_is_looser_and_collapsed(self):
        data = _load()
        del data["components"]["U3"]
        changes = diff.compare(_load(), data)
        self.assertEqual([item["path"] for item in changes], ["components.U3"])
        self.assertTrue(changes[0]["looser"])
        self.assertTrue(changes[0]["whole"])
        self.assertIn("整个元件", diff.describe(changes[0]))

    def test_added_component_is_not_looser(self):
        data = _load()
        data["components"]["U9"] = data["components"]["U3"]
        changes = diff.compare(_load(), data)
        self.assertTrue(changes)
        self.assertFalse(any(item["looser"] for item in changes))

    def test_added_rail_is_not_looser(self):
        data = _load()
        data["rails"]["VBUS"] = {"voltage": 5.0, "ground": False}
        changes = diff.compare(_load(), data)
        self.assertEqual(len(changes), 2)
        self.assertFalse(any(item["looser"] for item in changes))

    def test_ruleset_change_is_looser(self):
        data = _load()
        data["ruleset"] = data["ruleset"] + 1
        changes = diff.compare(_load(), data)
        self.assertEqual([(item["path"], item["looser"]) for item in changes],
                         [("ruleset", True)])

    def test_connector_pin_change_is_looser(self):
        data = _load()
        data["connectors"]["J1"]["1"] = "GND"
        changes = diff.compare(_load(), data)
        self.assertEqual([(item["path"], item["looser"]) for item in changes],
                         [("connectors.J1.1", True)])

    def test_rail_voltage_changed_is_looser(self):
        data = _load()
        data["rails"]["3V3"]["voltage"] = None
        changes = diff.compare(_load(), data)
        self.assertEqual([(item["path"], item["looser"]) for item in changes],
                         [("rails.3V3.voltage", True)])

    def test_rail_widened_to_ground_is_looser(self):
        data = _load()
        data["rails"]["3V3"]["ground"] = True
        changes = diff.compare(_load(), data)
        self.assertEqual([(item["path"], item["looser"]) for item in changes],
                         [("rails.3V3.ground", True)])

    def test_interface_member_role_swap_is_looser(self):
        data = _load()
        u3 = data["interfaces"]["I2C"]["members"]["U3"]
        u3["3"], u3["4"] = u3["4"], u3["3"]
        changes = diff.compare(_load(), data)
        self.assertEqual(len(changes), 2)
        self.assertTrue(all(item["looser"] for item in changes))

    def test_interface_line_retarget_is_looser(self):
        data = _load()
        data["interfaces"]["I2C"]["lines"]["SDA"] = "GND"
        changes = diff.compare(_load(), data)
        self.assertEqual([(item["path"], item["looser"]) for item in changes],
                         [("interfaces.I2C.lines.SDA", True)])

    def test_geometry_width_lowered_is_looser(self):
        data = _load()
        data["geometry"]["nets"]["USB_DP"]["width"] = 5
        changes = diff.compare(_load(), data)
        self.assertEqual([(item["path"], item["looser"]) for item in changes],
                         [("geometry.nets.USB_DP.width", True)])

    def test_geometry_length_changed_is_looser(self):
        data = _load()
        data["geometry"]["nets"]["USB_DP"]["length"] = 1800.0
        changes = diff.compare(_load(), data)
        self.assertEqual([(item["path"], item["looser"]) for item in changes],
                         [("geometry.nets.USB_DP.length", True)])

    def test_component_value_changed_is_looser(self):
        data = _load()
        data["components"]["U3"]["value"] = "OTHER_PART"
        changes = diff.compare(_load(), data)
        self.assertEqual([(item["path"], item["looser"]) for item in changes],
                         [("components.U3.value", True)])


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bj-diff-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _write(self, name, data):
        path = os.path.join(self.tmp, name)
        with io.open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False)
        return path

    def test_exit_zero_when_nothing_loosened(self):
        data = _load()
        data["geometry"]["tolerances"]["width_ratio"] = 0.95
        self.assertEqual(cli.main(["diff", CONTRACT, self._write("new.json", data)]), 0)

    def test_exit_one_when_loosened(self):
        data = _load()
        del data["rails"]["GND"]
        self.assertEqual(cli.main(["diff", CONTRACT, self._write("new.json", data)]), 1)

    def test_exit_two_on_broken_contract(self):
        self.assertEqual(cli.main(["diff", CONTRACT, self._write("bad.json", {"version": 99})]), 2)


if __name__ == "__main__":
    unittest.main()
