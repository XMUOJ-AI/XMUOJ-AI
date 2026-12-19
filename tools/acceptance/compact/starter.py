"""Exercise formal imports, synthetic review and the real JudgeServer through HTTPS."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
import json
import sys
from time import perf_counter
from zipfile import ZipFile

from common import HERE, api, student, wait
from submissions import PROGRAMS, wrong
from django.core.management import call_command
from django.db import connections, transaction
from django.conf import settings
from pathlib import Path
from conf.models import JudgeServer
from knowledge.management.commands.seed_knowledge_demo import Command, DEPENDENCIES
from knowledge.models import KnowledgePoint, ProblemKnowledge, KnowledgeDependency
from learning.models import ProblemKnowledgeRating, LearningSubmissionEvent, RatingHistory
from agent_service.models import AgentRun, ProviderAttempt
from problem.models import Problem
from problem_import.models import ExternalProblemBinding
from submission.models import Submission


def commit(filename, batch, author):
    call_command("import_collected_problems", str(HERE/filename), "--commit", "--uploaded-by", author.username,
                 "--batch-id", batch, "--acknowledge-warning", "IMPORT_TAG_UNRESOLVED",
                 "--acknowledge-warning", "IMPORT_TAG_MAPPING_PENDING", "--acknowledge-warning", "IMPORT_KNOWLEDGE_CANDIDATE_INCOMPLETE",
                 "--acknowledge-warning", "IMPORT_REVIEW_REQUIRED", stdout=StringIO())


def seed():
    assert not Problem.objects.exists() and not Submission.objects.exists()
    demo = Command()
    users, _ = demo.accounts(False)
    author = users["demo_reviewer"]
    demo.points(author)
    for p, d, relation, weight in DEPENDENCIES:
        if not KnowledgeDependency.objects.filter(prerequisite__code=p, dependent__code=d).exists():
            change = demo.submit_dependency(users, p, d, relation, weight, "隔离测试的知识依赖")
            demo.review(users, "dependency_change", change, True)
    # Upgrade from the original two, including the case where both external bindings pre-exist.
    commit("graph-demo.zip", "xmuoj-graph-demo-1.0.1", author)
    assert Problem.objects.count() == 2
    original = list(Problem.objects.order_by("id").values_list("pk", "test_case_id"))
    for _ in range(2):
        commit("starter-20.zip", "xmuoj-starter-1.0.0", author)
        assert Problem.objects.filter(visible=False).count() == Problem.objects.count() == ExternalProblemBinding.objects.count() == 20
        assert original == list(Problem.objects.order_by("id").values_list("pk", "test_case_id")[:2])
    with ZipFile(HERE/"starter-20.zip") as archive:
        records = [json.loads(line) for line in archive.read("metadata/problems.jsonl").splitlines()]
    counts = Counter()
    with transaction.atomic():
        for row in records:
            code = row["source_id"]
            topic = "demo_" + row["tags_original"][0].lower()
            counts[topic] += 1
            problem = Problem.objects.get(_id="XMUOJ-"+code)
            point = KnowledgePoint.objects.get(code=topic)
            assert point.name in row["knowledge_candidates"] and row["review_status"] == "pending"
            assert set(row["allowed_languages"]) <= set(problem.languages)
            problem.visible, problem.languages = True, row["allowed_languages"]
            problem.save(update_fields=["visible", "languages"])
            mapping = demo.submit_mapping(users, problem, [{"knowledge_code": topic, "role": "primary", "weight": "1.000"}])
            demo.review(users, "problem_mapping", mapping, True)
            ProblemKnowledgeRating.objects.update_or_create(problem=problem, knowledge_point=point,
                                                           defaults={"source": "manual", "rating": row["initial_problem_rating"]})
        for commit_notes, expected in ((False, 21), (True, 21), (True, 0)):
            out = StringIO()
            call_command("import_readings", str(HERE/"starter-readings.json"), actor=author.pk, commit=commit_notes, stdout=out)
            assert json.loads(out.getvalue())["new"] == expected
    assert ProblemKnowledge.objects.filter(review_status="approved", role="primary").count() == 20
    assert counts["demo_bfs"] == counts["demo_dfs"] == 5
    return {"initial": 2, "after_upgrade": 20, "after_repeat": 20, "unchanged_legacy_bindings": True, "simulated_approvals": dict(counts),
            "readings": 21, "new_readings_on_repeat": 0}


def verify(code):
    try:
        user, client = student("qa_bank")
        problem = Problem.objects.get(_id="XMUOJ-"+code, visible=True)
        path = Path(settings.TEST_CASE_DIR) / problem.test_case_id
        cases = json.loads((path/"info").read_text())["test_cases"]
        assert len(cases) == len(problem.test_case_score)
        for case in cases.values():
            for key in ("input", "output"):
                assert (path/case[key+"_name"]).stat().st_size == case[key+"_size"] > 0
        results = {"code": code, "cases": len(cases)}
        for label, src, verdict in (("mutant", wrong(code), -1), ("reference", PROGRAMS[code], 0)):
            start = perf_counter()
            sid = api(client, "submission", {"problem_id": problem.pk, "language": "Python3", "code": src})["submission_id"]
            wait(lambda: Submission.objects.filter(pk=sid).exclude(result__in=(6, 7)).exists(), "judge "+code)
            sub = Submission.objects.get(pk=sid)
            assert sub.result == verdict, (code, label, sub.result)
            details = sub.info["data"]
            assert {int(row["test_case"]) for row in details} == set(range(1, len(cases)+1))
            assert all(row["result"] in (-1, 0) for row in details)
            passed = sum(row["result"] == 0 for row in details)
            assert (passed == len(cases)) == (verdict == 0)
            wait(lambda: LearningSubmissionEvent.objects.filter(submission=sub, status="processed", processed_revision=1).exists(), "rating "+code)
            assert RatingHistory.objects.filter(user=user, submission_id=sid, result=verdict).count() == 1
            results[label] = {"passed": passed, "verdict": "AC" if verdict == 0 else "WA", "elapsed_s": round(perf_counter()-start, 3)}
        client.close()
        print(code, results["reference"]["passed"], "AC / WA", file=sys.stderr, flush=True)
        return results
    finally:
        connections.close_all()


def judge():
    wait(lambda: JudgeServer.objects.count() == 1 and JudgeServer.objects.get().status == "normal", "judge heartbeat")
    calls, runs = ProviderAttempt.objects.count(), AgentRun.objects.count()
    with ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(pool.map(verify, PROGRAMS))
    assert sum(row["cases"] for row in rows) == 301 and len(rows) == 20
    assert ProviderAttempt.objects.count() == calls and AgentRun.objects.count() == runs
    wait(lambda: JudgeServer.objects.get().task_number == 0, "release judge slot")
    return {"engine": JudgeServer.objects.get().judger_version, "language": "Python3", "automatic_calls": 0, "exercises": rows}


if __name__ == "__main__":
    print(json.dumps({"seed": seed, "judge": judge}[sys.argv[1]](), indent=2))
