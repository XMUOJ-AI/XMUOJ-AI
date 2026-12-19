"""Provision one private learner on a clean, seeded rehearsal site. No model, no teacher data."""
import json
import re
import sys

from common import User, UserProfile, api, session, wait
from functional import finalized
from patterns import install
from submissions import PROGRAMS, wrong
from agent_service.models import AgentRun, ErrorPattern, ProviderAttempt
from agent_service.policy import available
from conf.models import JudgeServer
from django.db import transaction
from knowledge.management.commands.seed_knowledge_demo import ACCOUNTS
from django.utils import timezone
from learning.models import LearningPath, RatingHistory
from options.options import SysOptions
from problem.models import Problem
from rag.models import RagDocument, RagVector
from submission.models import Submission

LEARNER = "demo_learner"
PLAN = [("LIGHTS", 0), ("DFS", 0), ("FERRY", -1), ("BEACON", -1), ("BFS", -1), ("GRID", -1), ("GRID", 0)]


def prepare(password, port):
    assert 1 <= port <= 65535 and not available()
    assert not User.objects.exclude(username__in=[*ACCOUNTS, "smoke_root", LEARNER]).exists()
    assert set(Problem.objects.filter(visible=True).values_list("_id", flat=True)) == {"XMUOJ-"+c for c in PROGRAMS}
    assert RagDocument.objects.count() == RagVector.objects.count() == 21
    assert not AgentRun.objects.exists() and not ProviderAttempt.objects.exists()
    wait(lambda: JudgeServer.objects.count() == 1 and JudgeServer.objects.get().status == "normal", "judge heartbeat")
    with transaction.atomic():
        user = User.objects.filter(username=LEARNER).first()
        if user:
            assert not user.is_admin_role() and not user.is_disabled and user.check_password(password)
            assert not Submission.objects.exclude(user_id=user.pk).exists()
        else:
            assert not Submission.objects.exists() and not ErrorPattern.objects.exists()
            user = User(username=LEARNER)
            user.set_password(password)
            user.save()
            UserProfile.objects.create(user=user)
            install()
        assert ErrorPattern.objects.filter(review_status="approved").count() == 20
    SysOptions.website_name = "厦大软工大创 · 练习演示"
    SysOptions.website_name_shortcut = "XMUOJ"
    SysOptions.website_base_url = f"https://127.0.0.1:{port}"
    SysOptions.allow_register = False
    SysOptions.submission_list_show_all = False
    return user


def practice(client, user):
    # A retry may finish the same interrupted seed, but must never replace a student's work.
    saved = list(Submission.objects.filter(user_id=user.pk).order_by("create_time"))
    assert len(saved) <= len(PLAN)
    for index, (code, verdict) in enumerate(PLAN):
        problem = Problem.objects.get(_id="XMUOJ-"+code)
        source = (PROGRAMS[code] if verdict == 0 else wrong(code)).strip()
        if index < len(saved):
            existing = saved[index]
            assert (existing.problem_id, existing.language, existing.code) == (problem.pk, "Python3", source)
            sid = existing.pk
        else:
            sid = api(client, "submission", {"problem_id": problem.pk, "code": source, "language": "Python3"})["submission_id"]
        finalized(sid, 1, verdict)
    assert RatingHistory.objects.filter(user=user).count() == len(PLAN)
    review = api(client, "learning/review")
    assert (review["accepted"], review["attempts"]) == (3, 7)
    topic = review["topics"][0]
    assert topic["code"] == "demo_bfs" and topic["mastery"]["level"] == "weak"
    if LearningPath.objects.filter(user=user, status="active", expires_time__gt=timezone.now()).exists():
        path = api(client, "recommendation/path")
    else:
        path = api(client, "recommendation/refresh", {"target_knowledge_code": "demo_bfs"})
    assert path["steps"][-1]["knowledge_code"] == "demo_bfs"
    assert all(s["problem_id"] not in ("XMUOJ-GRID", "XMUOJ-LIGHTS", "XMUOJ-DFS") for s in path["steps"])
    assert api(client, "learning/readings", {"knowledge_code": "demo_bfs", "query": "最短步数怎么数"})["method"] == "semantic"
    assert not AgentRun.objects.exists() and not ProviderAttempt.objects.exists()
    return {"attempts": 7, "accepted": 3, "new_submissions": len(PLAN) - len(saved), "priority": topic["code"],
            "steps": len(path["steps"]), "rules": 20, "readings": 21, "provider_calls": 0}


if __name__ == "__main__":
    credentials = re.fullmatch(r"学生账号 demo_learner\n学生密码 ([a-f0-9]{28})\n", sys.stdin.read(256))
    if not credentials:
        raise SystemExit("Expected a private walkthrough account file on stdin")
    secret = credentials[1]
    learner = prepare(secret, int(sys.argv[1]))
    with session(LEARNER, secret) as client:
        assert api(client, "website")["generation"] == "disabled"
        print(json.dumps(practice(client, learner), indent=2))
