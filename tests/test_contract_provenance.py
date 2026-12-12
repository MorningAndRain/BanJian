# -*- coding: utf-8 -*-
"""契约 provenance：units / ruleset / tool_version / 源文件哈希。"""

import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import banjian  # noqa: E402
from banjian import contract, eprj  # noqa: E402

TESTS = os.path.dirname(os.path.abspath(__file__))
CASE_A = os.path.join(TESTS, "fixtures", "case_a")
REFERENCE = os.path.join(CASE_A, "reference")


class ProvenanceExtractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = contract.extract(eprj.Project.open(REFERENCE))
        cls.sources = dict((item["path"], item["sha256"])
                           for item in cls.data["sources"])

    def test_units_and_versions(self):
        self.assertEqual("mil", self.data["units"])
        self.assertEqual(contract.RULESET, self.data["ruleset"])
        self.assertEqual(banjian.__version__, self.data["tool_version"])

    def test_sources_cover_pcb_schematic_and_index(self):
        self.assertIn("pcb/PCB1.epcb2", self.sources)
        self.assertIn("sch/Schematic1/P1.esch2", self.sources)
        self.assertIn("case-a-reference.eprj3", self.sources)

    def test_source_hash_matches_normalised_bytes(self):
        path = os.path.join(REFERENCE, "pcb", "PCB1.epcb2")
        with open(path, "rb") as handle:
            raw = handle.read()
        raw = raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         self.sources["pcb/PCB1.epcb2"])


class ProvenanceLoadTest(unittest.TestCase):
    def setUp(self):
        self.data = contract.load(os.path.join(CASE_A, "contract.json"))
        self.tmp = tempfile.mkdtemp(prefix="bj-prov-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _write(self, data, name="contract.json"):
        path = os.path.join(self.tmp, name)
        with io.open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False)
        return path

    def test_unknown_units_rejected(self):
        self.data["units"] = "mm"
        with self.assertRaises(contract.ContractError):
            contract.load(self._write(self.data))

    def test_ruleset_mismatch_rejected(self):
        self.data["ruleset"] = contract.RULESET + 1
        with self.assertRaises(contract.ContractError):
            contract.load(self._write(self.data))

    def test_legacy_contract_without_provenance_still_loads(self):
        for key in ("units", "ruleset", "tool_version", "sources"):
            self.data.pop(key, None)
        contract.load(self._write(self.data))


if __name__ == "__main__":
    unittest.main()
