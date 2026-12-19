"""Seed synthetic practice on a dedicated loopback development DB. No real Judge calls."""
import os
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "oj.settings")
import django

django.setup()
from django.conf import settings
from django.core.management import call_command
from django.db import transaction
from account.models import User
from judge.dispatcher import JudgeDispatcher
from knowledge.management.commands.seed_knowledge_demo import ACCOUNTS, Command as KnowledgeDemo
from knowledge.models import KnowledgePoint, ProblemKnowledge
from learning.ratings import replay_user
from learning.review import recent_review
from problem_import.models import ExternalProblemBinding
from rag.services import ingest_document
from submission.models import Submission

LESSONS = {
    "BFS": ("队列中的距离顺序", "广度优先搜索按距离逐层扩展。想一想：如果在出队时才标记已经访问，"
            "两个相邻站点是否会把同一个站点重复加入队列？试着画一张有两条等长路线的图，逐步记录队列。"),
    "DFS": ("从哪些点继续搜索", "深度优先搜索沿一条分支深入，遇到已访问的邻居就回退。"
            "在不连通的图上，完成一次搜索后还有哪些点没被访问？孤立点也值得单独检查。"),
}
DEMO_WA = """# 本机示例，在第一组样例上会得到 3，正确值为 2
n, m = map(int, input().split())
adj = [[] for _ in range(n + 1)]
for _ in range(m):
    a, b = map(int, input().split())
    adj[a].append(b)
    adj[b].append(a)
queue = [1]
distance = {1: 1}
for station in queue:
    for neighbor in adj[station]:
        if neighbor not in distance:
            distance[neighbor] = distance[station] + 1
            queue.append(neighbor)
print(distance.get(n, -1))"""


def main():
    database = settings.DATABASES["default"]
    if (not settings.DEBUG or database["NAME"] != "xmuoj_phase1_demo" or
            database["HOST"] not in ("localhost", "127.0.0.1", "::1") or
            settings.REDIS_CONF["host"] not in ("localhost", "127.0.0.1", "::1")):
        raise SystemExit("Only use a dedicated local DEBUG database named xmuoj_phase1_demo with local Redis.")
    if User.objects.exclude(username__in=ACCOUNTS).exists():
        raise SystemExit("Non-demo accounts exist. Use an empty dedicated demo database.")
    call_command("seed_knowledge_demo")
    users = {name: User.objects.get(username=name) for name in ACCOUNTS}
    student = users["demo_student"]
    call_command("import_collected_problems", str(ROOT / "docs/examples/graph-demo.zip"), "--commit",
                 "--uploaded-by", "demo_reviewer", "--batch-id", "xmuoj-graph-demo-1.0.1",
                 "--acknowledge-warning", "IMPORT_TAG_UNRESOLVED", "--acknowledge-warning", "IMPORT_TAG_MAPPING_PENDING",
                 "--acknowledge-warning", "IMPORT_KNOWLEDGE_CANDIDATE_INCOMPLETE", "--acknowledge-warning", "IMPORT_REVIEW_REQUIRED")
    with transaction.atomic(), patch("learning.ratings.dispatch_event"):
        for kind, (title, text) in LESSONS.items():
            problem = ExternalProblemBinding.objects.select_related("problem").get(
                source_platform="xmuoj", source_id=kind, problem___id="XMUOJ-" + kind,
                problem__created_by=users["demo_reviewer"], problem__contest__isnull=True).problem
            if len(problem.test_case_score) != 10 or problem.source != "https://github.com/XMUOJ-AI/XMUOJ-AI":
                raise SystemExit("Unexpected demo exercise")
            point = KnowledgePoint.objects.get(code="demo_" + kind.lower(), status="active")
            if not ProblemKnowledge.objects.filter(problem=problem).exists():
                if problem.visible:
                    raise SystemExit("Refusing to map a pre-existing public exercise")
                problem.visible = True
                problem.save(update_fields=["visible"])
                command = KnowledgeDemo()
                batch = command.submit_mapping(users, problem, [{"knowledge_code": point.code, "role": "primary", "weight": "1.000"}])
                command.review(users, "problem_mapping", batch, True)
            ProblemKnowledge.objects.get(problem=problem, knowledge_point=point, review_status="approved")
            ingest_document(users["demo_reviewer"], {"title": title, "source_type": "lecture", "source_id": "demo-review-" + kind,
                                                     "content": text, "metadata": {"knowledge_id": point.pk}, "status": "active"})
            for index, result in enumerate((-1, 1) if kind == "BFS" else (-1, 0)):
                code = DEMO_WA if kind == "BFS" and not index else "# 本地模拟判题记录，仅供复盘演示"
                sub, created = Submission.objects.get_or_create(
                    pk=f"lab_{kind}_{index}", user_id=student.pk, problem=problem,
                    defaults={"username": student.username, "language": "Python3", "code": code, "result": result})
                if created:
                    writer = JudgeDispatcher.__new__(JudgeDispatcher)
                    writer.submission, writer.problem, writer.contest_id = sub, problem, None
                    writer.update_problem_status()
        call_command("import_error_patterns", str(ROOT / "docs/examples/graph-demo-errors.json"),
                     author=users["demo_reviewer"].pk, reviewer=users["demo_approver"].pk)
        replay_user(student.pk)
    report = recent_review(student.pk)
    print("Synthetic demo only. Recent attempts:", report["attempts"], "Accepted:", report["accepted"])


if __name__ == "__main__":
    main()
