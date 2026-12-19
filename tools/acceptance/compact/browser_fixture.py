"""Pipe disposable login data to the browser process. Never send it to the terminal or reports."""
import json
import os
from secrets import token_hex
import stat
import sys

from common import User, UserProfile, wait
from submissions import PROGRAMS, SUPPLEMENT, wrong
from agent_service import policy
from agent_service.models import AgentRun, ProviderAttempt
from conf.models import JudgeServer
from django.db import transaction
from judge.models import JudgeDispatch
from learning.models import RatingHistory
from problem.models import Problem
from submission.models import PracticeReceipt, Submission


def check(mode):
    assert mode in ("browser", "reminder")
    if mode == "reminder":
        assert policy.endpoint().scope == "capture"
    else:
        assert not policy.available()
    visible = set(Problem.objects.filter(visible=True).values_list("_id", flat=True))
    original = {"XMUOJ-"+key for key in PROGRAMS}
    assert visible in (original, original | {"XMUOJ-"+key for key in SUPPLEMENT})
    wait(lambda: JudgeServer.objects.count() == 1 and JudgeServer.objects.get().status == "normal", "judge heartbeat")


def prepare(mode):
    if not stat.S_ISFIFO(os.fstat(sys.stdout.fileno()).st_mode):
        raise SystemExit("Use qa.sh with a private browser pipe")
    check(mode)
    password = token_hex(16)
    with transaction.atomic():
        user = User(username="qa_web_"+token_hex(5))
        user.set_password(password)
        user.save()
        UserProfile.objects.create(user=user)
    return {"user": user.username, "original": password, "changed": token_hex(14), "correct": PROGRAMS["BFS"],
            "mutant": wrong("BFS"), "mode": mode}


def verify(mode):
    check(mode)
    # The browser sends back only its synthetic account name and aggregate observations.
    result = json.load(sys.stdin)
    name = result.pop("user")
    assert name.startswith("qa_web_")
    user = User.objects.get(username=name)
    assert not user.is_admin_role() and not ProviderAttempt.objects.filter(run__user=user).exists()
    expected = 3 if mode == "reminder" else 2
    ratings = RatingHistory.objects.filter(user=user)
    wait(lambda: ratings.count() == expected, "student history")
    submissions = set(Submission.objects.filter(user_id=user.pk).values_list("pk", flat=True))
    assert len(submissions) == expected and submissions == set(ratings.values_list("submission_id", flat=True))
    assert PracticeReceipt.objects.filter(submission_id__in=submissions).count() == expected
    assert JudgeDispatch.objects.filter(submission_id__in=submissions, status="done").count() == expected
    runs = AgentRun.objects.filter(user=user)
    assert runs.count() == (0 if mode == "reminder" else 1)
    if mode == "browser":
        assert runs.get().provider == "rules" and runs.get().status == "succeeded"
    return {**result, "stored_submissions": len(submissions), "grades": ratings.count(), "provider_calls": 0}


if __name__ == "__main__":
    print(json.dumps({"prepare": prepare, "verify": verify}[sys.argv[1]](sys.argv[2]), ensure_ascii=False, indent=2))
