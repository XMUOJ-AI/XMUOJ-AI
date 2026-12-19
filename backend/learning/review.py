"""A private, rolling review built from current, processed verdicts only."""
from collections import defaultdict
from datetime import timedelta

from django.db.models import F
from django.utils import timezone

from rag.safety import unsafe_content
from rag.services import eligible_chunks
from submission.models import JudgeStatus
from utils.contract_api import request_fingerprint
from .models import RatingHistory
from .services import timestamp


def reading(point_id):
    # Match the reviewed knowledge tag, not free text or a student-supplied query.
    # No provider calls on page load. Keep problem-specific material out of reviews.
    chunks = (eligible_chunks(point_id).filter(document__source_type__in=("lecture", "textbook", "common_error"))
              .exclude(document__metadata__has_key="problem_id").order_by("-document__updated_time", "document_id", "chunk_index"))
    for chunk in chunks[:5]:
        if not unsafe_content((chunk.content, chunk.document.title, chunk.document.metadata)):
            return {"title": chunk.document.title[:160], "excerpt": chunk.content[:500], "chunk_id": str(chunk.pk)}
    return None


def recent_review(user_id):
    now = timezone.now()
    start = now - timedelta(days=7)
    rows = (RatingHistory.objects.filter(
        user_id=user_id, submission__user_id=user_id, submission__contest__isnull=True,
        submission__create_time__range=(start, now), submission__problem_id=F("problem_id"),
        submission__result=F("result"), problem__visible=True, problem__contest__isnull=True,
        submission__learningsubmissionevent__status="processed", submission__learningsubmissionevent__user_id=user_id,
        submission__learningsubmissionevent__processed_revision=F("submission__learningsubmissionevent__revision"),
        knowledge_point__status="active", algorithm_version="elo-v1")
        .order_by("-submission__create_time", "-submission_id", "knowledge_point_id"))
    # Limit by submission, not history row: one attempt may cover many points.
    latest = rows.order_by("-submission__create_time", "-submission_id").values("submission_id").distinct()[:51]
    ids = list(latest.values_list("submission_id", flat=True))
    records = rows.filter(submission_id__in=ids[:50]).values(
        "submission_id", "problem_id", "result", "knowledge_point_id", "knowledge_point__code", "knowledge_point__name",
        "submission__learningsubmissionevent__revision")
    attempts = {}
    groups = defaultdict(list)
    for record in records:
        attempts[record["submission_id"]] = record
        groups[record["knowledge_point_id"]].append(record)

    def priority(group):
        errors = sum(row["result"] != JudgeStatus.ACCEPTED for row in group)
        return -errors, -len(group), group[0]["knowledge_point__code"]

    topics = []
    for group in sorted(groups.values(), key=priority)[:3]:
        first = group[0]
        passed = sum(row["result"] == JudgeStatus.ACCEPTED for row in group)
        problems = len({row["problem_id"] for row in group})
        advice = ("样本较少，换一道同类题再验证思路。" if problems < 2 else
                  "从未通过的练习中选一道，手推边界输入，再比较预期与实际结果。" if passed < len(group) else
                  "尝试解释为什么方法成立，再换一种输入规模验证。")
        topics.append({"code": first["knowledge_point__code"], "name": first["knowledge_point__name"],
                       "attempts": len(group), "accepted": passed, "problems": problems, "advice": advice,
                       "source": reading(first["knowledge_point_id"])})
    summary = {"attempts": len(attempts), "accepted": sum(row["result"] == JudgeStatus.ACCEPTED for row in attempts.values()),
               "truncated": len(ids) > 50, "topics": topics}
    # Exclude the moving clock from the version, include rejudges and reading revocation.
    version = request_fingerprint({"user": user_id, "summary": summary, "records": list(records)})
    return dict(summary, user_id=user_id, start=timestamp(start), end=timestamp(now), version=version)
