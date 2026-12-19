"""Run inside an empty, disposable application container via run.sh only."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
import sys
import time

import django
import requests

if os.getenv("XMUOJ_ACCEPTANCE") != "judge" or not __debug__:
    raise SystemExit("Use tools/acceptance/run.sh judge")
os.environ["DJANGO_SETTINGS_MODULE"] = "oj.settings"
django.setup()

from django.conf import settings
from django.core.management import call_command
from account.models import User
from conf.models import JudgeServer
from knowledge.management.commands.seed_knowledge_demo import Command
from knowledge.models import KnowledgePoint
from learning.management.commands.audit_learning import summarize
from learning.models import LearningSubmissionEvent, RatingHistory
from problem.models import Problem
from rag.services import ingest_document
from submission.models import Submission

assert settings.DATABASES["default"]["NAME"] == "xmuoj_disposable"
assert User.objects.count() == 1 and User.objects.get().username == "smoke_root"
assert not Problem.objects.exists() and not Submission.objects.exists()

BASE = "https://127.0.0.1:1443"
GRAPH = """n,m=map(int,input().split())
adj=[[] for _ in range(n+1)]
for _ in range(m):
    a,b=map(int,input().split())
    adj[a].append(b)
    adj[b].append(a)
"""
BFS = GRAPH + """dist=[-1]*(n+1)
dist[1]=0
queue=[1]
for v in queue:
    for w in adj[v]:
        if dist[w]==-1:
            dist[w]=dist[v]+1
            queue.append(w)
print(dist[n])
"""
DFS = GRAPH + """seen=set()
def visit(u):
    seen.add(u)
    for v in adj[u]:
        if v not in seen:
            visit(v)
count=0
for start in range(1,n+1):
    if start not in seen:
        visit(start)
        count+=1
print(count)
"""


def api(client, path, body=None, **query):
    headers = {"Referer": BASE + "/", "X-CSRFToken": client.cookies.get("csrftoken", "")}
    response = client.request("GET" if body is None else "POST", BASE + "/api/" + path, json=body,
                              params=query, headers=headers, allow_redirects=False, timeout=20)
    assert 200 <= response.status_code < 300, (path, response.status_code)
    result = response.json()
    assert result.get("error") is None, (path, result.get("error"))
    return result["data"]


def login(name):
    client = requests.Session()
    client.trust_env = False
    client.verify = "/data/ssl/server.crt"
    response = client.get(BASE + "/api/profile", timeout=10)
    assert "csrftoken" in response.cookies
    api(client, "login", {"username": name, "password": passwords[name]})
    return client


def wait_for(condition, label, seconds=90):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(.3)
    raise RuntimeError("Timed out waiting for " + label)


def check_verdict(submission_id, expected, minimum=1):
    def done():
        result = api(student, "submission", id=submission_id)["result"]
        if result in (6, 7):
            return False
        assert result == expected, ("verdict", result, expected)
        if expected == -2:
            return True
        current = LearningSubmissionEvent.objects.get(submission_id=submission_id)
        return current.status == "processed" and current.revision == current.processed_revision >= minimum

    wait_for(done, "judge and rating workers")
    row = Submission.objects.get(pk=submission_id)
    assert row.result == expected
    cases = row.info.get("data", [])
    if expected != -2:
        assert len(cases) == 10 and {int(c["test_case"]) for c in cases} == set(range(1, 11))
        assert set(c["result"] for c in cases) <= {0, -1}
        assert bool(expected == 0) == all(c["result"] == 0 for c in cases)
    return {"result": row.result, "cases": len(cases), "passed": sum(c["result"] == 0 for c in cases)}


def submit(kind, code, expected):
    start = time.monotonic()
    result = api(student, "submission", {"problem_id": problems[kind].pk, "language": "Python3", "code": code})
    sid = result["submission_id"]
    verdict = check_verdict(sid, expected)
    verdict.update(problem=kind, seconds_to_observe=round(time.monotonic() - start, 3))
    report["submissions"].append(verdict)
    print(kind, verdict, file=sys.stderr)
    return sid


cmd = Command()
users, passwords = cmd.accounts(False)
author = users["demo_reviewer"]
cmd.points(author)
with redirect_stdout(StringIO()):
    call_command("import_collected_problems", "/tmp/graph-demo.zip", "--commit", "--uploaded-by", author.username,
                 "--batch-id", "xmuoj-graph-demo-1.0.1", "--acknowledge-warning", "IMPORT_TAG_UNRESOLVED",
                 "--acknowledge-warning", "IMPORT_TAG_MAPPING_PENDING", "--acknowledge-warning",
                 "IMPORT_KNOWLEDGE_CANDIDATE_INCOMPLETE", "--acknowledge-warning", "IMPORT_REVIEW_REQUIRED")
problems = {}
for kind, lesson in (("BFS", "无权图按距离递增逐层扩展，起点到自身的距离为零。"),
                     ("DFS", "遍历所有顶点，检查孤立点是否需要另行启动一次搜索。")):
    problem = Problem.objects.get(_id="XMUOJ-" + kind, visible=False)
    problem.visible = True
    problem.save(update_fields=["visible"])
    point = KnowledgePoint.objects.get(code="demo_" + kind.lower())
    mapping = cmd.submit_mapping(users, problem, [{"knowledge_code": point.code, "role": "primary", "weight": "1.000"}])
    cmd.review(users, "problem_mapping", mapping, True)
    problems[kind] = problem
    ingest_document(author, {"title": "练习回顾 " + kind, "source_type": "lecture", "source_id": "real-" + kind,
                             "content": lesson, "metadata": {"knowledge_id": point.pk}, "status": "active"})

student = login("demo_student")
admin = login("demo_reviewer")
wait_for(lambda: JudgeServer.objects.count() == 1 and JudgeServer.objects.get().status == "normal", "heartbeat")
report = {"judger_version": JudgeServer.objects.get().judger_version, "submissions": []}
submit("BFS", BFS.replace("dist[1]=0", "dist[1]=1"), -1)
passed = submit("BFS", BFS, 0)
submit("DFS", DFS.replace("range(1,n+1)", "range(1,n)"), -1)
submit("DFS", DFS, 0)
submit("DFS", "def broken(\n", -2)
before = api(student, "learning/review")
assert (before["attempts"], before["accepted"]) == (4, 2)
assert {t["code"] for t in before["topics"]} == {"demo_bfs", "demo_dfs"}
assert all(t["attempts"] == 2 and t["accepted"] == 1 and t["source"] for t in before["topics"])
old = LearningSubmissionEvent.objects.get(submission_id=passed).revision
api(admin, "admin/submission/rejudge", {"id": passed})
report["rejudge"] = check_verdict(passed, 0, minimum=old + 1)
after = api(student, "learning/review")
assert before["version"] != after["version"]
for key in ("attempts", "accepted", "topics"):
    assert before[key] == after[key]
report["review"] = {item["code"]: [item["attempts"], item["accepted"]] for item in after["topics"]}
report["audit"] = summarize()
assert all(report["audit"][key] == 4 for key in ("candidates", "with_current_history", "processed_revision"))
assert report["audit"]["excluded"] == 1 and RatingHistory.objects.count() == 4
path = api(student, "recommendation/refresh", {"target_knowledge_code": "demo_bfs"})
assert path["path_id"]
report["path_created"] = True
report["tasks_left"] = JudgeServer.objects.get().task_number
assert report["tasks_left"] == 0
print(json.dumps(report, indent=2))
