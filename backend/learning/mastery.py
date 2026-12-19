"""Short-term practice guidance. Elo, course grades and hint use are independent."""
from dataclasses import dataclass
from datetime import timedelta

from django.db.models import Exists, F, OuterRef, Q
from django.utils import timezone

from knowledge.models import ProblemKnowledge
from submission.models import JudgeStatus
from .models import RatingHistory

LABELS = {"unknown": "待观察", "weak": "优先复习", "learning": "练习中", "mastered": "初步掌握"}
SCORED = (JudgeStatus.ACCEPTED, JudgeStatus.WRONG_ANSWER, JudgeStatus.CPU_TIME_LIMIT_EXCEEDED,
          JudgeStatus.REAL_TIME_LIMIT_EXCEEDED, JudgeStatus.MEMORY_LIMIT_EXCEEDED,
          JudgeStatus.RUNTIME_ERROR, JudgeStatus.PARTIALLY_ACCEPTED)


@dataclass(frozen=True)
class Evidence:
    problems: int = 0
    accepted: int = 0

    @property
    def level(self):
        if self.problems < 3:
            return "unknown"
        if self.accepted >= 3 and 5 * self.accepted >= 4 * self.problems:
            return "mastered"
        return "weak" if 2 * self.accepted < self.problems else "learning"

    def data(self):
        return {"level": self.level, "label": LABELS[self.level], "problems": self.problems, "accepted": self.accepted}


EMPTY = Evidence()


def current_history(user_ids, start, end, primary_only=False):
    mapping = ProblemKnowledge.objects.filter(problem_id=OuterRef("problem_id"), knowledge_point_id=OuterRef("knowledge_point_id"),
                                              review_status="approved")
    rows = RatingHistory.objects.filter(
        user_id__in=user_ids, submission__user_id=F("user_id"), submission__contest__isnull=True,
        submission__create_time__range=(start, end), submission__problem_id=F("problem_id"),
        result__in=SCORED, submission__result=F("result"), problem__visible=True, problem__contest__isnull=True,
        submission__learningsubmissionevent__status="processed", submission__learningsubmissionevent__user_id=F("user_id"),
        submission__learningsubmissionevent__processed_revision=F("submission__learningsubmissionevent__revision"),
        knowledge_point__status="active", algorithm_version="elo-v1")
    if primary_only:
        mapping = mapping.filter(role="primary")
        # Legacy snapshots have no role. Even those must still be approved as primary today.
        rows = rows.filter(Q(calculation_detail__role="primary") | ~Q(calculation_detail__has_key="role"))
    return rows.filter(Exists(mapping))


def summaries(user_ids, now=None):
    now = now or timezone.now()
    rows = current_history(user_ids, now - timedelta(days=30), now, primary_only=True)
    # PostgreSQL DISTINCT ON chooses one live verdict per problem before the five-problem cap.
    keys = ("user_id", "knowledge_point_id", "problem_id")
    newest = ("-submission__create_time", "-submission_id")
    ids = rows.order_by(*keys, *newest).distinct(*keys).values("pk")
    attempts = (RatingHistory.objects.filter(pk__in=ids).order_by(*newest)
                .values_list("user_id", "knowledge_point_id", "result"))
    result = {}
    for user, point, verdict in attempts.iterator():
        previous = result.get((user, point), EMPTY)
        if previous.problems < 5:
            result[user, point] = Evidence(previous.problems + 1, previous.accepted + (verdict == JudgeStatus.ACCEPTED))
    return result
