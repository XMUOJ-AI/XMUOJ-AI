"""Check the actual instructor ZIP against independent reference submissions and semantic mutants."""
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/"tools/problem_batch"))
from starter.submissions import PROGRAMS, SUPPLEMENT, wrong


def run(program, data):
    # Only the checked-in instructor programs above are evaluated. ZIP members are data, never code.
    lines = iter(data.splitlines())
    with redirect_stdout(StringIO()) as output:
        exec(program, {"input": lambda: next(lines)})
    return output.getvalue()


class StarterTest(unittest.TestCase):
    def test_all_answers_and_known_mistakes(self):
        path = ROOT/"docs/examples/starter-20.zip"
        with tempfile.TemporaryDirectory() as temp:
            fresh = Path(temp)/"starter.zip"
            subprocess.run([sys.executable, str(ROOT/"tools/problem_batch/build_starter.py"), str(fresh)], check=True)
            with ZipFile(fresh) as output, ZipFile(path) as saved:
                self.assertEqual({k: output.read(k) for k in output.namelist()}, {k: saved.read(k) for k in saved.namelist()})
        with ZipFile(path) as data, ZipFile(ROOT/"docs/examples/graph-demo.zip") as demo:
            for name in demo.namelist():
                if name.startswith(("1/", "2/")):
                    self.assertEqual(data.read(name), demo.read(name))
            self.assertFalse(any(name.endswith(".py") for name in data.namelist()))
            records = [json.loads(row) for row in data.read("metadata/problems.jsonl").splitlines()]
            self.assertEqual({r["source_id"] for r in records}, set(PROGRAMS))
            self.assertEqual(Counter(r["tags_original"][0] for r in records),
                             {"BFS": 5, "DFS": 5, "STACK": 2, "QUEUE": 2, "GRAPH": 2, "ARRAY": 2, "PROGRAMMING_BASIC": 2})
            self.check_submissions(data, PROGRAMS)

    def test_extra_batch_covers_each_short_topic_without_reusing_existing_ids(self):
        path = ROOT/"docs/examples/prerequisites-5.zip"
        with tempfile.TemporaryDirectory() as temp:
            fresh = Path(temp)/"extra.zip"
            subprocess.run([sys.executable, str(ROOT/"tools/problem_batch/build_starter.py"), str(fresh), "--prerequisites"], check=True)
            with ZipFile(path) as data, ZipFile(fresh) as rebuilt:
                self.assertEqual({k: data.read(k) for k in data.namelist()}, {k: rebuilt.read(k) for k in rebuilt.namelist()})
                rows = [json.loads(row) for row in data.read("metadata/problems.jsonl").splitlines()]
                self.assertEqual(Counter(r["tags_original"][0] for r in rows),
                                 {"STACK": 1, "QUEUE": 1, "GRAPH": 1, "ARRAY": 1, "PROGRAMMING_BASIC": 1})
                self.assertEqual({r["source_id"] for r in rows}, set(SUPPLEMENT))
                self.assertTrue(set(PROGRAMS).isdisjoint(SUPPLEMENT))
                self.assertTrue(all(r["review_status"] == "pending" for r in rows))
                self.assertFalse(any(name.endswith(".py") for name in data.namelist()))
                self.check_submissions(data, SUPPLEMENT)

    def check_submissions(self, data, programs):
        for i in range(1, len(programs)+1):
            entry = json.loads(data.read(f"{i}/problem.json"))
            name = entry["display_id"].removeprefix("XMUOJ-")
            reference = compile(programs[name], name, "exec")
            mutant = compile(wrong(name), name, "exec")
            self.assertFalse(entry["allow_public_test_case_download"])
            self.assertGreaterEqual(len(entry["test_case_score"]), 10)
            caught = 0
            for case in entry["test_case_score"]:
                text = data.read(f"{i}/testcase/" + case["input_name"]).decode()
                answer = data.read(f"{i}/testcase/" + case["output_name"]).decode()
                self.assertEqual(run(reference, text), answer, (name, case))
                caught += run(mutant, text) != answer
            self.assertGreater(caught, 0, name)
