"""A real one-case test set scoped to a single Django test."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from django.test import override_settings


def install_test_case(test, problem):
    temporary = TemporaryDirectory()
    test.addCleanup(temporary.cleanup)
    folder = Path(temporary.name)
    settings = override_settings(TEST_CASE_DIR=str(folder))
    settings.enable()
    test.addCleanup(settings.disable)
    root = folder / problem.test_case_id
    root.mkdir()
    case = {"input_name": "1.in", "output_name": "1.out"}
    problem.test_case_score = [dict(case, score=100)]
    problem.save(update_fields=["test_case_score"])
    (root/"1.in").write_bytes(b"1\n")
    (root/"1.out").write_bytes(b"1\n")
    info = dict(case, input_size=2, output_size=2, stripped_output_md5="c4ca4238a0b923820dcc509a6f75849b")
    (root/"info").write_text(json.dumps({"spj": False, "test_cases": {"1": info}}))
    return root
