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

    def test_unexpected_failure_is_internal(self):
        with mock.patch.object(contract, "load", side_effect=KeyError("components")):
            code, _, err = _call(["check", os.path.join(CASE_A, "revb"),
                                  "--contract", os.path.join(CASE_A, "contract.json")])
        self.assertEqual(cli.EXIT_INTERNAL, code)
        self.assertIn("板鉴内部错误", err)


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


if __name__ == "__main__":
    unittest.main()
