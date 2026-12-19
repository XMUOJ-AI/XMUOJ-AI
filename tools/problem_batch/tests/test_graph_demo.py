"""Ensure the distributable graph pack is reproducible and its oracles stay correct."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[3]


def unpack(path):
    # Compare content, not the ZIP implementation or host compression library.
    with ZipFile(path) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


class GraphDemoTest(unittest.TestCase):
    def test_regeneration_and_known_answers(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "graph.zip"
            subprocess.run([sys.executable, str(ROOT / "tools/problem_batch/build_graph_demo.py"), str(target)], check=True)
            data = unpack(target)
        self.assertEqual(data, unpack(ROOT / "docs/examples/graph-demo.zip"))
        expected = {
            "XMUOJ-BFS": [2, 0, -1, 1, -1, 2, -1, 99, 1, 1],
            "XMUOJ-DFS": [1, 1, 6, 3, 3, 2, 4, 1, 1, 1],
        }
        for folder in ("1", "2"):
            problem = json.loads(data[f"{folder}/problem.json"])
            self.assertFalse(problem["allow_public_test_case_download"])
            answers = [int(data[f"{folder}/testcase/{n}.out"]) for n in range(1, 11)]
            self.assertEqual(answers, expected.pop(problem["display_id"]))
        self.assertFalse(expected)
