# -*- coding: utf-8 -*-
"""记录类型白名单：认识的类型能读，不认识的必须当场失败。"""

import io
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from banjian import eprj  # noqa: E402

FIXTURE_ROOTS = [
    os.path.join("tests", "fixtures", name)
    for name in ("blink", "case_a", "case_b", "case_c")
]


def _source_files(root):
    found = []
    for base, _, names in os.walk(root):
        for name in names:
            if name.endswith(".epcb2") or name.endswith(".esch2"):
                found.append(os.path.join(base, name))
    return sorted(found)


class KnownTypesTest(unittest.TestCase):
    def test_fixtures_only_use_known_types(self):
        seen = set()
        for root in FIXTURE_ROOTS:
            for path in _source_files(root):
                for record in eprj.read_source(path):
                    seen.add(record.type)
        self.assertTrue(seen)
        unknown = seen - eprj.KNOWN_TYPES
        self.assertEqual(set(), unknown, "样本里出现了白名单之外的类型：%s" % sorted(unknown))

    def test_whitelist_has_no_typos_against_samples(self):
        # 白名单里的每个类型都应该是大写字母组成，避免抄写时混入小写
        for name in eprj.KNOWN_TYPES:
            self.assertEqual(name, name.upper())
            self.assertTrue(name.replace("_", "").isalnum(), name)


class EncodingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bj-utf8-")
        self.path = os.path.join(self.tmp, "board.epcb2")
        with open(self.path, "wb") as handle:
            handle.write(b'{"type": "DOCHEAD", "ticket": 1}||'
                         b'{"docType": "PCB", "x": "\xff"}\n')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_invalid_utf8_fails_in_strict_mode(self):
        with self.assertRaises(eprj.SourceError) as caught:
            eprj.read_source(self.path)
        self.assertIn("UTF-8", str(caught.exception))

    def test_lenient_mode_tolerates_invalid_utf8(self):
        records = eprj.read_source(self.path, strict=False)
        self.assertEqual(1, len(records))


class UnknownTypeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bj-types-")
        self.path = os.path.join(self.tmp, "board.epcb2")
        with io.open(self.path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(u'{"type": "DOCHEAD", "ticket": 1, "id": "D1"}||{"docType": "PCB"}\n')
            handle.write(u'{"type": "LINE", "ticket": 1, "id": "L1"}||{"netName": "GND"}\n')
            handle.write(u'{"type": "MYSTERY_OBJ", "ticket": 1, "id": "X1"}||{"foo": 1}\n')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_unknown_type_raises_with_line_and_name(self):
        with self.assertRaises(eprj.SourceError) as caught:
            eprj.read_source(self.path)
        message = str(caught.exception)
        self.assertIn("MYSTERY_OBJ", message)
        self.assertIn(":3:", message)

    def test_missing_type_raises(self):
        path = os.path.join(self.tmp, "no-type.epcb2")
        with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(u'{"ticket": 1, "id": "X1"}||{"foo": 1}\n')
        with self.assertRaises(eprj.SourceError) as caught:
            eprj.read_source(path)
        self.assertIn("不认识的记录类型", str(caught.exception))

    def test_lenient_mode_keeps_record_for_doctor(self):
        records = eprj.read_source(self.path, strict=False)
        self.assertEqual(3, len(records))
        self.assertEqual("MYSTERY_OBJ", records[-1].type)
        self.assertTrue({"MYSTERY_OBJ"} - eprj.KNOWN_TYPES)


if __name__ == "__main__":
    unittest.main()
