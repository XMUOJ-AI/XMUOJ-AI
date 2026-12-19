"""Check current recommendation prerequisites without reading any answer content."""
import json
import os
from pathlib import Path
import re
import stat

from django.conf import settings
from django.db.models import Exists, OuterRef

from knowledge.models import ProblemKnowledge
from options.options import SysOptions
from submission.models import JudgeStatus, Submission


def completed(user_id):
    return Submission.objects.filter(user_id=user_id, contest__isnull=True, result=JudgeStatus.ACCEPTED)


def visible_mappings():
    # A prerequisite tag describes what a problem assumes, not the skill it exercises.
    return ProblemKnowledge.objects.filter(review_status="approved", role__in=("primary", "secondary"), knowledge_point__status="active",
                                           problem__contest__isnull=True, problem__visible=True)


def recheck(path):
    mappings = visible_mappings().filter(knowledge_point_id=OuterRef("knowledge_point_id"), problem_id=OuterRef("problem_id"))
    passed = completed(path.user_id).filter(problem_id=OuterRef("problem_id"))
    return (path.steps.select_related("knowledge_point", "problem")
            .defer("problem__description", "problem__input_description", "problem__output_description", "problem__hint",
                   "problem__template", "problem__samples", "knowledge_point__description")
            .annotate(mapped=Exists(mappings), passed=Exists(passed)))


def judgeable(problem):
    if not isinstance(problem.languages, list) or not any(lang in SysOptions.language_names for lang in problem.languages):
        return False
    if problem.spj and not (problem.spj_compile_ok and problem.spj_code and problem.spj_version and
                            any(lang["name"] == problem.spj_language for lang in SysOptions.spj_languages)):
        return False
    scores = problem.test_case_score
    if not scores or not isinstance(scores, list) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", problem.test_case_id):
        return False
    folder = Path(settings.TEST_CASE_DIR) / problem.test_case_id
    info = folder / "info"
    try:
        if not stat.S_ISDIR(folder.lstat().st_mode):
            return False
        header = info.lstat()
        if not stat.S_ISREG(header.st_mode) or header.st_size > 8 * 1024 * 1024:
            return False
        manifest = json.loads(info.read_bytes())
        cases = manifest["test_cases"]
        if manifest["spj"] is not problem.spj or not isinstance(cases, dict) or len(cases) != len(scores):
            return False
        for index, score in enumerate(scores, 1):
            case = cases[str(index)]
            if not problem.spj and not re.fullmatch("[0-9a-fA-F]{32}", case["stripped_output_md5"]):
                return False
            if problem.rule_type == "OI" and (type(score["score"]) is not int or score["score"] < 0):
                return False
            for kind in (("input",) if problem.spj else ("input", "output")):
                name = f"{index}.{'in' if kind == 'input' else 'out'}"
                if score[kind+"_name"] != name or case[kind+"_name"] != name:
                    return False
                # A single non-following stat checks type and size together. Do not cache across requests.
                target = os.lstat(os.path.join(folder, name))
                if not stat.S_ISREG(target.st_mode) or target.st_size != case[kind+"_size"]:
                    return False
        return True
    except (OSError, TypeError, ValueError, KeyError, RecursionError):
        return False
