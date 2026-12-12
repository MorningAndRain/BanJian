# -*- coding: utf-8 -*-
"""退出码与输出落地：0 通过 / 1 违规 / 2 用错 / 3 内部错误，写文件不留半截。"""

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from banjian import cli, contract, output  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "fixtures")
CASE_A = os.path.join(FIXTURES, "case_a")


def _call(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            code = cli.main(argv)
        except SystemExit as exited:
            code = exited.code
    return code, out.getvalue(), err.getvalue()


class ExitCodeTest(unittest.TestCase):
    def test_no_arguments_is_usage(self):
        code, out, _ = _call([])
        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("退出码", out)

    def test_clean_board_is_zero(self):
        code, _, _ = _call(["check", os.path.join(CASE_A, "reference"),
                            "--contract", os.path.join(CASE_A, "contract.json")])
        self.assertEqual(cli.EXIT_OK, code)

    def test_violations_are_one(self):
        code, _, _ = _call(["check", os.path.join(CASE_A, "revb"),
                            "--contract", os.path.join(CASE_A, "contract.json")])
        self.assertEqual(cli.EXIT_PROBLEM, code)

    def test_missing_contract_is_usage(self):
        code, _, err = _call(["check", os.path.join(CASE_A, "revb"),
                              "--contract", os.path.join(CASE_A, "nope.json")])
        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("读取契约失败", err)

    def test_missing_project_is_usage(self):
        code, _, err = _call(["check", os.path.join(FIXTURES, "no-such-board"),
                              "--contract", os.path.join(CASE_A, "contract.json")])
        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("打开工程失败", err)

    def test_only_filters_prefixes(self):
        code, out, _ = _call(["check", os.path.join(CASE_A, "reference"),
                              "--contract", os.path.join(CASE_A, "contract.json"),
                              "--only", "PWR"])
        self.assertEqual(cli.EXIT_OK, code)
        self.assertIn("契约检查通过", out)

    def test_unknown_only_prefix_is_usage(self):
        code, _, err = _call(["check", os.path.join(CASE_A, "revb"),
                              "--contract", os.path.join(CASE_A, "contract.json"),
                              "--only", "NOPE"])
        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("未知规则前缀", err)
        self.assertIn("PWR", err)

    def test_only_skips_other_rule_families(self):
        code, out, _ = _call(["check", os.path.join(CASE_A, "revb"),
                              "--contract", os.path.join(CASE_A, "contract.json"),
                              "--only", "GEO,IF"])
        self.assertEqual(cli.EXIT_OK, code)
        self.assertIn("契约检查通过", out)

    def test_warning_blocks_by_default(self):
        warning = {"rule": "PWR003", "severity": "warning", "message": "x"}
        with mock.patch.object(cli.rules, "run", return_value=[warning]):
            code, out, _ = _call(["check", os.path.join(CASE_A, "reference"),
                                  "--contract", os.path.join(CASE_A, "contract.json")])
        self.assertEqual(cli.EXIT_PROBLEM, code)
        self.assertIn("WARNING", out)

    def test_fail_on_error_ignores_warning(self):
        warning = {"rule": "PWR003", "severity": "warning", "message": "x"}
        with mock.patch.object(cli.rules, "run", return_value=[warning]):
            code, out, _ = _call(["check", os.path.join(CASE_A, "reference"),
                                  "--contract", os.path.join(CASE_A, "contract.json"),
                                  "--fail-on", "error"])
        self.assertEqual(cli.EXIT_OK, code)
        self.assertIn("未达到", out)

    def test_only_power_does_not_parse_copper(self):
        with mock.patch.object(cli.geometry, "read_copper",
                               side_effect=AssertionError("copper should not be parsed")):
            code, _, _ = _call(["check", os.path.join(CASE_A, "reference"),
                                "--contract", os.path.join(CASE_A, "contract.json"),
                                "--only", "PWR"])
        self.assertEqual(cli.EXIT_OK, code)

    def test_empty_only_stays_quiet(self):
        code, _, _ = _call(["check", os.path.join(CASE_A, "revb"),
                            "--contract", os.path.join(CASE_A, "contract.json"),
                            "--only", ","])
        self.assertEqual(cli.EXIT_OK, code)

    def test_unexpected_failure_is_internal(self):
        with mock.patch.object(contract, "load", side_effect=KeyError("components")):
            code, _, err = _call(["check", os.path.join(CASE_A, "revb"),
                                  "--contract", os.path.join(CASE_A, "contract.json")])
        self.assertEqual(cli.EXIT_INTERNAL, code)
        self.assertIn("板鉴内部错误", err)

    def test_extract_without_schematic_is_usage(self):
        tmp = tempfile.mkdtemp(prefix="bj-cli-")
        self.addCleanup(shutil.rmtree, tmp, True)
        root = os.path.join(tmp, "board")
        shutil.copytree(os.path.join(CASE_A, "reference"), root)
        shutil.rmtree(os.path.join(root, "sch"))
        code, _, err = _call(["extract", root])
        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("原理图", err)

    def _multi_pcb_project(self):
        tmp = tempfile.mkdtemp(prefix="bj-multi-")
        self.addCleanup(shutil.rmtree, tmp, True)
        root = os.path.join(tmp, "board")
        shutil.copytree(os.path.join(CASE_A, "reference"), root)
        shutil.copyfile(os.path.join(root, "pcb", "PCB1.epcb2"),
                        os.path.join(root, "pcb", "PCB2.epcb2"))
        return root

    def test_extract_multiple_pcbs_requires_pcb_choice(self):
        root = self._multi_pcb_project()
        code, _, err = _call(["extract", root])
        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("--pcb", err)

    def test_extract_can_choose_pcb_by_name(self):
        root = self._multi_pcb_project()
        out = os.path.join(os.path.dirname(root), "contract.json")
        code, _, _ = _call(["extract", root, "--pcb", "PCB1", "-o", out])
        self.assertEqual(cli.EXIT_OK, code)
        with io.open(out, encoding="utf-8") as handle:
            self.assertEqual("PCB1", json.load(handle)["board"])

    def test_check_uses_contract_board_and_ignores_corrupt_other_pcb(self):
        root = self._multi_pcb_project()
        corrupt = os.path.join(root, "pcb", "PCB2.epcb2")
        with open(corrupt, "wb") as handle:
            handle.write(b"not a valid board\n")
        code, _, err = _call(["check", root,
                              "--contract", os.path.join(CASE_A, "contract.json")])
        self.assertEqual(cli.EXIT_OK, code, err)

    def test_check_rejects_mismatched_pcb(self):
        root = self._multi_pcb_project()
        code, _, err = _call(["check", root,
                              "--contract", os.path.join(CASE_A, "contract.json"),
                              "--pcb", "PCB2"])
        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("契约", err)

    def test_catalog_must_be_json_object(self):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        try:
            handle.write("[1]")
        finally:
            handle.close()
        self.addCleanup(os.unlink, handle.name)
        code, _, err = _call(["check", os.path.join(CASE_A, "reference"),
                              "--contract", os.path.join(CASE_A, "contract.json"),
                              "--catalog", handle.name])
        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("读取器件表失败", err)

    def test_catalog_nonfinite_voltage_is_usage(self):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        try:
            handle.write('{"rails": {"VIN": NaN}}')
        finally:
            handle.close()
        self.addCleanup(os.unlink, handle.name)
        code, _, err = _call(["check", os.path.join(CASE_A, "reference"),
                              "--contract", os.path.join(CASE_A, "contract.json"),
                              "--catalog", handle.name])
        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("读取器件表失败", err)

    def test_catalog_string_voltage_is_usage(self):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        try:
            handle.write('{"rails": {"VIN": "5V"}}')
        finally:
            handle.close()
        self.addCleanup(os.unlink, handle.name)
        code, _, err = _call(["check", os.path.join(CASE_A, "reference"),
                              "--contract", os.path.join(CASE_A, "contract.json"),
                              "--catalog", handle.name])
        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("读取器件表失败", err)

    def test_catalog_string_maxv_is_usage(self):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        try:
            handle.write('{"parts": {"U2": {"maxV": "3.6V"}}}')
        finally:
            handle.close()
        self.addCleanup(os.unlink, handle.name)
        code, _, err = _call(["check", os.path.join(CASE_A, "reference"),
                              "--contract", os.path.join(CASE_A, "contract.json"),
                              "--catalog", handle.name])
        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("读取器件表失败", err)

    def test_catalog_derating_out_of_range_is_usage(self):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        try:
            handle.write('{"derating": 1.5}')
        finally:
            handle.close()
        self.addCleanup(os.unlink, handle.name)
        code, _, err = _call(["check", os.path.join(CASE_A, "reference"),
                              "--contract", os.path.join(CASE_A, "contract.json"),
                              "--catalog", handle.name])
        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("读取器件表失败", err)

    def test_check_compares_material_values_from_schematic(self):
        with io.open(os.path.join(CASE_A, "contract.json"), encoding="utf-8") as handle:
            data = json.load(handle)
        data["components"]["U2"]["value"] = "OLD_PART"
        tmp = tempfile.mkdtemp(prefix="bj-bom-")
        self.addCleanup(shutil.rmtree, tmp, True)
        path = os.path.join(tmp, "contract.json")
        with io.open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False)
        schematic = {"U2": {"pins": {}, "attrs": {"Value": "NEW_PART"}}}
        with mock.patch.object(cli.sch, "project_pins", return_value=schematic):
            code, out, _ = _call(["check", os.path.join(CASE_A, "reference"),
                                  "--contract", path])
        self.assertEqual(cli.EXIT_PROBLEM, code)
        self.assertIn("BOM001", out)
        self.assertIn("OLD_PART", out)
        self.assertIn("NEW_PART", out)

    def test_check_without_schematic_reports_bom_unverifiable(self):
        with io.open(os.path.join(CASE_A, "contract.json"), encoding="utf-8") as handle:
            data = json.load(handle)
        data["components"]["U2"]["value"] = "OLD_PART"
        tmp = tempfile.mkdtemp(prefix="bj-bom-")
        self.addCleanup(shutil.rmtree, tmp, True)
        path = os.path.join(tmp, "contract.json")
        with io.open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False)
        root = os.path.join(tmp, "board")
        shutil.copytree(os.path.join(CASE_A, "reference"), root)
        shutil.rmtree(os.path.join(root, "sch"))
        code, out, _ = _call(["check", root, "--contract", path])
        self.assertEqual(cli.EXIT_PROBLEM, code)
        self.assertIn("BOM002", out)


class AtomicWriteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bj-out-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_overwrites_and_leaves_no_temp_file(self):
        path = os.path.join(self.tmp, "contract.json")
        output.write_text(path, "first")
        output.write_text(path, "second")
        with io.open(path, encoding="utf-8") as handle:
            self.assertEqual("second", handle.read())
        self.assertEqual(["contract.json"], sorted(os.listdir(self.tmp)))

    def test_missing_directory_raises_without_writing(self):
        with self.assertRaises(OSError):
            output.write_text(os.path.join(self.tmp, "nope", "a.json"), "x")
        self.assertEqual([], os.listdir(self.tmp))

    def test_contract_dump_is_json_with_newline(self):
        path = os.path.join(self.tmp, "c.json")
        contract.dump({"version": contract.VERSION}, path)
        with io.open(path, encoding="utf-8") as handle:
            text = handle.read()
        self.assertTrue(text.endswith("\n"))
        self.assertEqual({"version": contract.VERSION}, json.loads(text))

    def test_dump_json_sorts_keys(self):
        path = os.path.join(self.tmp, "sorted.json")
        output.dump_json({"b": 1, "a": 2}, path)
        with io.open(path, encoding="utf-8") as handle:
            text = handle.read()
        self.assertLess(text.index('"a"'), text.index('"b"'))


if __name__ == "__main__":
    unittest.main()
