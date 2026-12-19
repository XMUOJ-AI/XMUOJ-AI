"""The portable report may only contain complete, non-identifying measurements."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from tools.acceptance.compact.assess import SCENARIOS
from tools.acceptance.compact.timeline import page

ROOT = Path(__file__).resolve().parents[2]


class TimelineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.template = (ROOT/"tools/acceptance/compact/timeline.html").read_bytes()
        cls.reports = {name: json.loads((ROOT/f"docs/reviews/phase2/load/{name}.json").read_bytes()) for name in SCENARIOS}

    def test_export_keeps_observed_counts_and_only_numeric_fields(self):
        bundle = deepcopy(self.reports)
        bundle["mixed"]["minutes"][0]["private"] = "keep-this-in-the-lab"
        bundle["burst"]["path"] = "/private/temporary"
        html = page(self.template, bundle, self.reports["base"])
        self.assertNotIn("keep-this-in-the-lab", html)
        self.assertNotIn("/private/temporary", html)
        self.assertNotIn("__LOAD_RESULTS__", html)
        self.assertNotIn("https://", html)
        data = json.loads(page(b"__LOAD_RESULTS__", bundle, self.reports["base"]))
        self.assertEqual(len(data["reports"]["mixed"]["minutes"]), 30)
        self.assertEqual(data["reports"]["comparison"]["readingCount"], 60)
        self.assertEqual(data["reports"]["mixed"]["p95"]["refresh"], bundle["mixed"]["ms"]["refresh"]["p95"])
        self.assertEqual(sum(r["ordinary_over_500ms"] for r in data["reports"]["mixed"]["minutes"]), 3)

    def test_incomplete_or_inconsistent_results_are_not_exported(self):
        for keys, value in (
                (("mixed", "minutes"), self.reports["mixed"]["minutes"][:-1]),
                (("mixed", "minutes", 0, "n_ordinary"), 0),
                (("base", "minutes", 0, "refresh_over_1s"), 90),
                (("mixed", "machine", "minutes_including_setup"), []),
                (("base", "minutes", 0, "p95_ms", "refresh"), float("nan")),
                (("burst", "duplicate_grades"), 1), (("readings", "automatic_provider_attempts"), 1),
                (("mixed", "exercise_pool"), 25), (("burst", "judge_slot_ceiling"), 1)):
            with self.subTest(key=keys):
                bundle = deepcopy(self.reports)
                target = bundle
                for k in keys[:-1]:
                    target = target[k]
                target[keys[-1]] = value
                with self.assertRaises(ValueError):
                    page(self.template, bundle)

    def test_export_rejects_failed_audits_and_unconfirmed_practice_attempts(self):
        bundle = deepcopy(self.reports)
        bundle["burst"]["receipts"] = {"requested": 60, "stored": 60, "acknowledged": 59,
                                       "stored_without_response": 1, "missing_or_different": 0}
        with self.assertRaisesRegex(ValueError, "practice receipts"):
            page(self.template, bundle)
        bundle["burst"]["receipts"].update(acknowledged=60, stored_without_response=0)
        bundle["mixed"]["audit_failed"] = "AssertionError"
        with self.assertRaisesRegex(ValueError, "incomplete audit"):
            page(self.template, bundle)
