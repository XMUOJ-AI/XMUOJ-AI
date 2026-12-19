"""Read-only aggregate checks before attempting any Elo calibration."""
import json

from django.core.management.base import BaseCommand
from django.db import connection, transaction
from django.db.models import Count, Exists, F, OuterRef, Q

from knowledge.models import ProblemKnowledge
from learning.models import LearningSubmissionEvent, RatingHistory
from submission.models import JudgeStatus, Submission


def summarize():
    # Do not load student code, account names, answers or individual histories into the report.
    submissions = Submission.objects.filter(contest__isnull=True, problem__contest__isnull=True, problem__visible=True)
    judged = submissions.filter(result__in=[
        JudgeStatus.ACCEPTED, JudgeStatus.WRONG_ANSWER, JudgeStatus.CPU_TIME_LIMIT_EXCEEDED,
        JudgeStatus.REAL_TIME_LIMIT_EXCEEDED, JudgeStatus.MEMORY_LIMIT_EXCEEDED,
        JudgeStatus.RUNTIME_ERROR, JudgeStatus.PARTIALLY_ACCEPTED,
    ])
    mapping = ProblemKnowledge.objects.filter(problem_id=OuterRef("problem_id"), review_status="approved", knowledge_point__status="active")
    processed = LearningSubmissionEvent.objects.filter(submission_id=OuterRef("pk"), user_id=OuterRef("user_id"),
                                                       status="processed", processed_revision=F("revision"))
    history = RatingHistory.objects.filter(submission_id=OuterRef("pk"), user_id=OuterRef("user_id"), result=OuterRef("result"),
                                           problem_id=OuterRef("problem_id"), algorithm_version="elo-v1", knowledge_point__status="active")
    counts = judged.annotate(mapped=Exists(mapping), processed=Exists(processed), history=Exists(history)).aggregate(
        candidates=Count("pk"), distinct_students=Count("user_id", distinct=True), distinct_problems=Count("problem_id", distinct=True),
        with_current_mapping=Count("pk", filter=Q(mapped=True)), processed_revision=Count("pk", filter=Q(processed=True)),
        with_current_history=Count("pk", filter=Q(history=True, processed=True)),
        accepted=Count("pk", filter=Q(result=JudgeStatus.ACCEPTED)))
    counts["visible_practice"] = submissions.count()
    counts["excluded"] = counts["visible_practice"] - counts["candidates"]
    counts["repeated_attempts"] = counts["candidates"] - judged.order_by().values("user_id", "problem_id").distinct().count()
    by_verdict = submissions.order_by("result").values("result").annotate(n=Count("pk"))
    counts["verdict_counts"] = {str(row["result"]): row["n"] for row in by_verdict}
    return counts


class Command(BaseCommand):
    help = "Count public non-contest submissions, mappings and processed Elo history. No student identifiers or source code."

    def handle(self, *args, **options):
        # Keep the independent aggregate statements on a single snapshot, even during rejudges.
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            self.stdout.write(json.dumps(summarize(), sort_keys=True))
