import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from tools.acceptance.compact.suites import verify_suites


EXAMPLES = Path(__file__).resolve().parents[2] / "docs" / "examples"


class RestoredSuitesTest(unittest.TestCase):
    def test_identical_size_change_and_missing_supplement_are_detected(self):
        installed = {}
        with TemporaryDirectory() as tmp:
            for pack, expanded, count in (("starter-20.zip", False, 301), ("prerequisites-5.zip", True, 376)):
                root = Path(tmp) / pack
                with ZipFile(EXAMPLES / pack) as archive:
                    archive.extractall(root)
                for path in root.glob("*/problem.json"):
                    record = json.loads(path.read_bytes())
                    installed[record["display_id"]] = (path.parent / "testcase", len(record["test_case_score"]))
                self.assertEqual(verify_suites(EXAMPLES, installed, expanded), count)
                with self.assertRaises(ValueError):
                    verify_suites(EXAMPLES, installed, not expanded)
            target = installed["XMUOJ-COOL"][0] / "1.out"
            original = target.read_bytes()
            target.write_bytes(bytes([original[0] ^ 1]) + original[1:])
            with self.assertRaisesRegex(ValueError, "differ"):
                verify_suites(EXAMPLES, installed, True)
