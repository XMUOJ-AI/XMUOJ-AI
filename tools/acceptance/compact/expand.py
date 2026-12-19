"""Supplement the frozen 20-problem pilot and verify mastery with three distinct problems per topic."""
from collections import Counter, defaultdict
from io import StringIO
import json
import sys
from zipfile import ZipFile

from common import HERE, User, api, student, wait
from compiled import SUPPLEMENT_BODIES, verify
from functional import OPTIONS, finalized, request
from starter import commit
from submissions import PROGRAMS, SUPPLEMENT, wrong
from agent_service.models import AgentRun, AgentToolCall, ErrorPattern, ProviderAttempt
from agent_service.policy import available
from conf.models import JudgeServer
from django.core.management import call_command
from django.db import transaction
from knowledge.management.commands.seed_knowledge_demo import Command
from knowledge.models import KnowledgePoint, ProblemKnowledge
from learning.eligibility import judgeable
from learning.models import ProblemKnowledgeRating
from problem.models import Problem
from problem_import.models import ExternalProblemBinding

PACKAGE = "prerequisites-5.zip"
BATCH = "xmuoj-prerequisites-1.0.0"
EXTRA = {"XMUOJ-"+key for key in SUPPLEMENT}
BASE = {"XMUOJ-"+key for key in PROGRAMS}


def inventory():
    assert set(Problem.objects.values_list("_id", flat=True)) == (BASE | EXTRA)
    assert ExternalProblemBinding.objects.count() == 25
    assert all(p.visible and judgeable(p) for p in Problem.objects.all())
    mapped = ProblemKnowledge.objects.filter(role="primary", review_status="approved", knowledge_point__status="active")
    groups = defaultdict(list)
    for topic, label in mapped.order_by("problem___id").values_list("knowledge_point__code", "problem___id"):
        groups[topic].append(label.removeprefix("XMUOJ-"))
    assert len(groups) == 7 and sorted(map(len, groups.values())) == [3]*5+[5]*2
    assert Counter(code for codes in groups.values() for code in codes) == Counter([*PROGRAMS, *SUPPLEMENT])
    return groups


def expand():
    assert not available() and len(BASE) == 20 and len(EXTRA) == 5 and not BASE & EXTRA
    with ZipFile(HERE/PACKAGE) as archive:
        records = [json.loads(line) for line in archive.read("metadata/problems.jsonl").splitlines()]
    assert {"XMUOJ-"+r["source_id"] for r in records} == EXTRA
    path = HERE/"prerequisites-errors.json"
    patterns = json.loads(path.read_text(encoding="utf-8"))
    assert len(patterns) == 5 and {r["problem_id"] for r in patterns} == EXTRA
    before = set(Problem.objects.values_list("_id", flat=True))
    assert before == BASE or before == BASE | EXTRA
    assert Problem.objects.filter(_id__in=BASE, visible=True).count() == 20
    users = {key: User.objects.get(username=key, is_disabled=False) for key in ("demo_reviewer", "demo_approver")}
    author, reviewer = users["demo_reviewer"], users["demo_approver"]
    original = list(Problem.objects.filter(_id__in=BASE).order_by("id").values_list("id", "test_case_id"))
    demo = Command()
    for _ in range(2):
        commit(PACKAGE, BATCH, author)
        assert Problem.objects.count() == 25
    with transaction.atomic():
        if Problem.objects.filter(_id__in=EXTRA, visible=False).count() == 5:
            assert not ProblemKnowledge.objects.filter(problem___id__in=EXTRA).exists()
            assert not ErrorPattern.objects.filter(code__in=[r["code"] for r in patterns]).exists()
            for row in records:
                topic = "demo_" + row["tags_original"][0].lower()
                point = KnowledgePoint.objects.get(code=topic, status="active")
                assert row["review_status"] == "pending" and point.name in row["knowledge_candidates"]
                problem = Problem.objects.get(_id="XMUOJ-"+row["source_id"])
                assert set(row["allowed_languages"]) <= set(problem.languages)
                problem.visible, problem.languages = True, row["allowed_languages"]
                problem.save(update_fields=["visible", "languages"])
                mapping = demo.submit_mapping(users, problem, [{"knowledge_code": topic, "role": "primary", "weight": "1.000"}])
                demo.review(users, "problem_mapping", mapping, True)
                ProblemKnowledgeRating.objects.update_or_create(problem=problem, knowledge_point=point,
                                                                defaults={"source": "manual", "rating": row["initial_problem_rating"]})
            call_command("import_error_patterns", str(path), author=author.pk, reviewer=reviewer.pk, stdout=StringIO())
        for row in patterns:
            assert ErrorPattern.objects.filter(code=row["code"], problem___id=row["problem_id"], review_status="approved",
                                               verdict="WA", fix_direction=row["fix_direction"]).exists()
        groups = inventory()
        assert original == list(Problem.objects.filter(_id__in=BASE).order_by("id").values_list("id", "test_case_id"))
    return {"before": len(before), "after": 25, "after_repeat": 25, "legacy_bindings_unchanged": True,
            "simulated_approvals": {k: len(v) for k, v in sorted(groups.items())}}


def check_student(topic, group):
    all_sources = {**PROGRAMS, **SUPPLEMENT}
    a, b, c = sorted(group, key=lambda code: (code in SUPPLEMENT, code))[:3]
    user, client = student("qa_mastery")
    outcome = {"third_problem": c, "levels": []}
    with client:
        for code, verdict, count, passed, level in ((a, 0, 1, 1, "unknown"), (b, 0, 2, 2, "unknown"),
                                                    (c, -1, 3, 2, "learning"), (c, 0, 3, 3, "mastered")):
            problem = Problem.objects.get(_id="XMUOJ-"+code)
            source = all_sources[code] if verdict == 0 else wrong(code)
            sid = api(client, "submission", {"problem_id": problem.pk, "language": "Python3", "code": source})["submission_id"]
            event = finalized(sid, 1, verdict)
            cases = event.submission.info["data"]
            assert len(cases) == len(problem.test_case_score)
            assert all(r["result"] in (0, -1) for r in cases)
            assert any(r["result"] == verdict for r in cases)
            review = api(client, "learning/review")
            assert len(review["topics"]) == 1 and review["topics"][0]["code"] == topic
            mastery = review["topics"][0]["mastery"]
            assert (mastery["problems"], mastery["accepted"], mastery["level"]) == (count, passed, level)
            outcome["levels"].append(level)
            if code == c:
                outcome["cases"] = len(cases)
                if verdict == -1:
                    outcome["caught"] = sum(r["result"] == -1 for r in cases)
                    if c in SUPPLEMENT:
                        row = ErrorPattern.objects.get(problem=problem, verdict="WA", review_status="approved")
                        assert not AgentRun.objects.filter(user=user).exists()
                        local = request(client, {**OPTIONS, "service_type": "code_explanation", "submission_id": sid})
                        assert local["result"]["improvement_directions"] == [row.fix_direction]
                        feedback = request(client, {**OPTIONS, "service_type": "submission_feedback", "submission_id": sid})
                        assert "本地规则" in feedback["result"]["verdict_summary"]
                        assert feedback["result"]["likely_causes"] == [
                            {"cause": "待验证：" + row.cause_short, "confidence": 0, "check_first": row.fix_direction}]
                        for run, tool in ((local, "search_error_patterns"), (feedback, "get_error_patterns")):
                            log = AgentToolCall.objects.get(run_id=run["run_id"], tool_name=tool)
                            assert [p["id"] for p in log.result_summary["references"]["patterns"]] == [row.pk]
                else:
                    assert all(r["result"] == 0 for r in cases)
        path = api(client, "recommendation/refresh", {"target_knowledge_code": topic})
        assert not any(s["problem_id"] in {"XMUOJ-"+key for key in (a, b, c)} for s in path["steps"])
    return outcome


def validate():
    assert not available() and set(SUPPLEMENT) == set(SUPPLEMENT_BODIES)
    wait(lambda: JudgeServer.objects.count() == 1 and JudgeServer.objects.get().status == "normal", "judge heartbeat")
    before, runs = ProviderAttempt.objects.count(), AgentRun.objects.count()
    groups = inventory()
    history = {topic: check_student(topic, members) for topic, members in sorted(groups.items())}
    assert sum(row["cases"] for row in history.values() if row["third_problem"] in SUPPLEMENT) == 75
    compiled = {language: verify(language, SUPPLEMENT_BODIES, 75) for language in ("C", "C++")}
    assert ProviderAttempt.objects.count() == before and AgentRun.objects.count() == runs+10
    return {"students": 7, "python_submissions": 28, "mastery": history, "additional_passed_cases": compiled,
            "explicit_local_checks": 10, "matched_explanations": 5, "matched_feedback": 5, "provider_calls": 0}


if __name__ == "__main__":
    print(json.dumps({"expand": expand, "check-expansion": validate}[sys.argv[1]](), indent=2))
