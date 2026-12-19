"""Fixed, rolled-back student histories on the approved starter bank. No queued jobs or model requests."""
from collections import Counter
from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path

from common import HERE, User, settings
from django.db import transaction
from django.utils import timezone
from agent_service.models import AgentRun, ProviderAttempt
from knowledge.models import KnowledgePoint, ProblemKnowledge
from learning import ratings, services
from learning.models import LearningSubmissionEvent, ProblemKnowledgeRating, RatingHistory, StudentKnowledgeState
from problem.models import Problem
from submission.models import Submission

# (problem index, initial verdict[, final verdict]). Timestamps are set explicitly, independent of replay.
HISTORIES = {
    "cold": ([], "unknown"),
    "one": ([(0, -1)], "unknown"),
    "two": ([(0, -1), (1, 0)], "unknown"),
    "same_six": ([(0, -1)] * 6, "unknown"),
    "weak": ([(0, -1), (1, -1), (2, -1)], "weak"),
    "mixed": ([(0, -1), (1, -1), (2, 0)], "weak"),
    "half": ([(0, 0), (1, 0), (2, -1), (3, -1)], "learning"),
    "three": ([(0, 0), (1, 0), (2, 0)], "mastered"),
    "four_of_five": ([(0, 0), (1, -1), (2, 0), (3, 0), (4, 0)], "mastered"),
    "all_ac": ([(i, 0) for i in range(5)], "mastered"),
    "regrade_pass": ([(0, -1, 0), (1, 0), (2, 0)], "mastered"),
    "regrade_fail": ([(0, 0, -1), (1, -1), (2, 0)], "weak"),
    "ce_and_system": ([(0, -2), (1, 5), (2, -1), (3, 0)], "unknown"),
    "latest_by_problem": ([(0, -1), (1, -1), (0, 0), (2, 0)], "learning"),
    "expired": ([(0, -1), (1, -1), (2, -1)], "unknown"),
    "hidden": ([(0, 0), (1, 0), (2, 0)], "unknown"),
    "inactive_prerequisite": ([(0, 0)], "unknown"),
    "missing_files": ([], "unknown"),
    "mapping_revoked": ([(0, 0), (1, -1), (2, -1)], "unknown"),
    "outside_band": ([], "unknown"),
    "extreme": ([], "unknown"),
}


def build(user, target, scenario):
    problems = list(Problem.objects.filter(knowledge_mappings__knowledge_point=target).order_by("_id"))
    assert len(problems) == 5
    rows, expected = HISTORIES[scenario]
    now = timezone.now()
    attempts = []
    for n, (index, result, *revision) in enumerate(rows):
        sub = Submission.objects.create(user_id=user.pk, username=user.username, problem=problems[index],
                                        language="Python3", code="# synthetic", result=result)
        days = 31 if scenario == "expired" else 1
        Submission.objects.filter(pk=sub.pk).update(create_time=now - timedelta(days=days, minutes=15-n))
        if revision:
            ratings.replay_user(user.pk)
            sub.result = revision[0]
            sub.save(update_fields=["result"])
        attempts.append(sub)

    def scope():
        return Problem.objects.filter(pk__in=[x.pk for x in problems])
    if scenario == "hidden":
        scope().filter(pk__in=[problems[i].pk for i in (0, 3)]).update(visible=False)
    elif scenario == "inactive_prerequisite":
        KnowledgePoint.objects.filter(code="demo_graph").update(status="deprecated")
    elif scenario == "missing_files":
        scope().update(test_case_id="synthetic_absent")
    elif scenario == "mapping_revoked":
        ProblemKnowledge.objects.filter(knowledge_point=target).exclude(problem=problems[3]).delete()
    elif scenario in ("outside_band", "extreme"):
        ProblemKnowledgeRating.objects.filter(knowledge_point=target).update(rating=1250 if scenario == "outside_band" else 2000)
    ratings.replay_user(user.pk)
    first = list(StudentKnowledgeState.objects.filter(user=user).values_list("rating", "attempt_count", "accepted_count"))
    ratings.replay_user(user.pk)
    assert first == list(StudentKnowledgeState.objects.filter(user=user).values_list("rating", "attempt_count", "accepted_count"))
    valid = {sub.pk for sub in attempts if sub.result not in (-2, 5)}
    histories = list(RatingHistory.objects.filter(user=user).values_list("submission_id", flat=True))
    assert len(histories) == len(valid) and set(histories) == valid
    events = LearningSubmissionEvent.objects.filter(user=user)
    assert all(e.status == "processed" and e.processed_revision == e.revision for e in events)
    if scenario.startswith("regrade"):
        assert events.filter(revision=2).count() == 1
    return expected, {sub.problem_id for sub in attempts if sub.result == 0}, len(valid)


def candidates(user, code, accepted):
    # Independently enumerate public files and recompute Elo, without the recommendation or eligibility helpers.
    state = StudentKnowledgeState.objects.filter(user=user, knowledge_point__code=code).first()
    rating = float(state.rating) if state else 1200
    result = {}
    for row in ProblemKnowledge.objects.filter(knowledge_point__code=code, knowledge_point__status="active", review_status="approved",
                                               problem__visible=True, problem__contest__isnull=True).select_related("problem"):
        problem = row.problem
        if problem.pk in accepted or "Python3" not in problem.languages:
            continue
        folder = Path(settings.TEST_CASE_DIR)/problem.test_case_id
        if not (folder/"info").is_file():
            continue
        files = json.loads((folder/"info").read_bytes())["test_cases"]
        assert len(files) == len(problem.test_case_score) > 0
        for case in files.values():
            for key in ("input", "output"):
                assert (folder/case[key + "_name"]).stat().st_size == case[key + "_size"] > 0
        item = ProblemKnowledgeRating.objects.get(problem=problem, knowledge_point=row.knowledge_point)
        result[problem._id] = 1 / (1 + 10 ** ((float(item.rating)-rating) / 400))
    return result


@transaction.atomic
def check(topic, scenario, counts):
    user = User.objects.create(username="qa_frozen_history")
    target = KnowledgePoint.objects.get(code=topic)
    level, accepted, credits = build(user, target, scenario)
    response = services.refresh_path(user.pk, topic, "fixture")
    assert response == services.current_path(user.pk) == services.refresh_path(user.pk, topic, "fixture")
    steps = response["steps"]
    order = [x["knowledge_code"] for x in steps]
    required = ["demo_graph"] if scenario != "inactive_prerequisite" else []
    if topic == "demo_bfs":
        required += ["demo_programming_basic", "demo_array", "demo_queue"]
    assert set(order) == set(required + [topic]) and order[-1] == topic and len(order) == len(required) + 1, (topic, scenario, order)
    if topic == "demo_bfs":
        assert order.index("demo_programming_basic") < order.index("demo_array") < order.index("demo_queue")
    assert steps[-1]["mastery_level"] == level, (topic, scenario, steps[-1])
    counts["scored_submissions"] += credits
    chosen = []
    for row in steps:
        counts["steps"] += 1
        pool = candidates(user, row["knowledge_code"], accepted)
        preferred = [key for key, p in pool.items() if .5 <= p <= .8]
        usable = [key for key, p in pool.items() if .4 <= p <= .9]
        counts["with_public_unaccepted"] += bool(pool)
        counts["with_in_band_candidate"] += bool(preferred)
        counts["with_suitable_candidate"] += bool(usable)
        key = row["problem_id"]
        if key:
            assert key in usable and key not in chosen
            assert abs(pool[key] - row["estimated_pass_rate"]) <= .000051
            expected = min(preferred or usable, key=lambda k: (abs(pool[k]-.65), k))
            assert key == expected
            counts["in_band" if key in preferred else "margin"] += 1
        else:
            assert not usable and not row["title"] and row["estimated_pass_rate"] is None
            counts["review"] += 1
        chosen.append(key)
    transaction.set_rollback(True)
    return {"target": topic, "case": scenario, "level": level, "selected": chosen}


def main():
    size = Problem.objects.count()
    assert size in (20, 25)
    if size == 25:
        from expand import inventory
        inventory()
    before = (Submission.objects.count(), AgentRun.objects.count(), ProviderAttempt.objects.count())
    counts = Counter()
    results = [check(topic, case, counts) for topic in ("demo_bfs", "demo_dfs") for case in HISTORIES]
    assert before == (Submission.objects.count(), AgentRun.objects.count(), ProviderAttempt.objects.count())
    assert counts["in_band"] >= .9 * counts["with_suitable_candidate"]
    report = {"scenarios": len(results), "starter_sha256": sha256((HERE/"starter-20.zip").read_bytes()).hexdigest(),
              "counts": dict(counts), "invalid": 0, "duplicate_grades": 0, "prerequisite_errors": 0,
              "in_band_per_suitable": round(counts["in_band"]/counts["with_suitable_candidate"], 4),
              "in_band_per_public_unaccepted": round(counts["in_band"]/counts["with_public_unaccepted"], 4),
              "missing_per_step": round(counts["review"]/counts["steps"], 4),
              "provider_calls": 0, "cases": results}
    if size == 25:
        report["supplement_sha256"] = sha256((HERE/"prerequisites-5.zip").read_bytes()).hexdigest()
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
