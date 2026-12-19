"""End-to-end synthetic student, judge, rejudge, CSRF-protected tutor actions and restart checks.

Run "capture" once with capture.yaml and a fresh daily ledger. Remove that overlay, restart the
stack, then run "recover". Never print user inputs, provider messages, IDs or passwords.
"""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from secrets import token_hex
import sys
import threading
import time
from uuid import uuid4

from common import BASE, HERE, api, session, student, wait
from submissions import PROGRAMS, wrong
from suites import verify_suites
from agent_service import policy
from agent_service.models import AgentConversation, AgentRun, ProviderAttempt
from conf.models import JudgeServer
from django.conf import settings
from django.utils import timezone
from learning.eligibility import judgeable
from learning.models import LearningSubmissionEvent, RatingHistory
from problem.models import Problem
from submission.models import Submission

RUNS = "agent/v1/runs"
OPTIONS = {"options": {"language": "zh-CN"}}
TARGET = {"target_knowledge_code": "demo_bfs"}
PROBLEM = "XMUOJ-BFS"


def progress(line):
    print(line, file=sys.stderr, flush=True)


def rejected(client, expected, code, *, body=None, endpoint=RUNS):
    headers = {"Referer": BASE + "/", "X-CSRFToken": client.cookies["csrftoken"], "Idempotency-Key": str(uuid4())}
    res = client.request("GET" if body is None else "POST", BASE+"/api/"+endpoint, json=body,
                         headers=headers, timeout=15, allow_redirects=False)
    assert res.status_code == expected and res.json()["error"] == "AGENT_" + code, (expected, res.status_code, res.json().get("error"))


def request(client, body, *, error=None):
    key = str(uuid4())
    run = api(client, RUNS, body, key=key)
    repeated = api(client, RUNS, body, key=key)
    assert run["run_id"] == repeated["run_id"]
    uid = run["run_id"]
    wait(lambda: AgentRun.objects.filter(pk=uid).exclude(status__in=("queued", "running")).exists(), "worker")
    latest = api(client, RUNS + "/" + uid)
    if error is not None:
        assert latest["status"] == "failed" and latest["error_detail"]["code"] == "AGENT_" + error
    else:
        assert latest["status"] == "succeeded", (latest["status"], (latest["error_detail"] or {}).get("code"))
        assert not latest["result"]["contains_full_solution"]
    return latest


def answer_for(packet):
    data = json.loads(packet["messages"][1]["content"])
    if "层级" in data:
        return {"question": "题目要求输出哪个量？", "focus": "核对目标"}
    answer = {"overview": "先用小样例核对理解。", "next_action": "记下每一步的预期结果。"}
    for i, _ in enumerate(data.get("步骤", []), 1):
        answer["step_"+str(i)] = "手推一组边界输入，比较结果。"
    return answer


@contextmanager
def sink():
    packets = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            assert self.path == "/v1/chat/completions"
            assert self.headers["Authorization"] == "Bearer synthetic-fixture"
            packets.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            content = json.dumps(answer_for(packets[-1]))
            result = {"choices": [{"message": {"content": content}, "finish_reason": "stop"}],
                      "usage": {"prompt_tokens": 31, "completion_tokens": 9}}
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(result).encode())

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 18093), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield packets
        finally:
            server.shutdown()
            thread.join()


def finalized(sid, min_revision, verdict):
    def done():
        event = LearningSubmissionEvent.objects.filter(submission_id=sid, status="processed", revision__gte=min_revision).first()
        if event and event.revision == event.processed_revision and event.submission.result not in (6, 7):
            return event

    event = wait(done, "learning after judge")
    assert event.submission.result == verdict, (verdict, event.submission.result)
    assert RatingHistory.objects.filter(submission_id=sid).count() == 1
    return event


def practice(client, problem, verdict):
    src = wrong("BFS") if verdict == -1 else PROGRAMS["BFS"]
    data = {"problem_id": problem.pk, "language": "Python3", "code": src + "\n# SYNTHETIC_CODE\n"}
    sid = api(client, "submission", data)["submission_id"]
    event = finalized(sid, 1, verdict)
    assert api(client, "submission", id=sid)["result"] == verdict
    return event


def snapshot(client):
    review = api(client, "learning/review")
    assert (review["attempts"], review["accepted"], len(review["topics"])) == (4, 1, 1)
    topic = review["topics"][0]
    assert topic["code"] == "demo_bfs" and topic["source"]
    assert (topic["mastery"]["level"], topic["mastery"]["problems"], topic["mastery"]["accepted"]) == ("unknown", 1, 1)
    state, = api(client, "learning/profile")["knowledge_states"]
    assert (state["attempt_count"], state["accepted_count"]) == (4, 1)
    assert not api(client, "learning/weakness")["weak_points"]
    return review, state["rating"]


def check_packets(packets, private):
    assert len(packets) == 5
    for i, packet in enumerate(packets):
        assert set(packet) == {"model", "messages", "response_format", "max_tokens", "temperature"}
        assert packet["response_format"]["type"] == "json_schema"
        assert [m["role"] for m in packet["messages"]] == ["system", "user"]
        assert all(set(m) == {"role", "content"} for m in packet["messages"])
        data = json.loads(packet["messages"][1]["content"])
        raw = json.dumps(packet, ensure_ascii=False)
        assert all(val not in raw for val in private)
        if i == 0:
            assert set(data) == {"任务", "步骤"}
            assert all(set(item) == {"用途", "类别", "方式"} for item in data["步骤"])
        elif i == 1:
            assert set(data) == {"任务", "类别", "提交次数", "通过次数", "题数"}
            assert (data["提交次数"], data["通过次数"], data["题数"]) == (4, 1, 1)
        else:
            assert set(data) == {"任务", "关注", "层级"} | ({"类别"} if i > 2 else set())
            assert data["关注"] == "边界情况" and data["层级"] == i-1
            if i > 2:
                assert data["类别"] == "广度优先搜索"


def capture():
    endpoint = policy.endpoint()
    assert endpoint.scope == "capture" and endpoint.url == "http://127.0.0.1:18093/v1/chat/completions"
    assert policy.think_seconds() == 180
    now = timezone.localtime()
    used = ProviderAttempt.objects.filter(external=True, started_time__gte=now.replace(hour=0, minute=0, second=0, microsecond=0)).count()
    assert endpoint.daily - used == 5, "Use a fresh stack, or set QA_CAPTURE_LIMIT to today's synthetic attempts plus five"
    initial = ProviderAttempt.objects.count()
    runs = AgentRun.objects.count()
    with sink() as packets:
        user, client = student("qa_capture")
        assert api(client, "website")["generation"] == "anonymous"
        assert api(client, "problem", problem_id=PROBLEM)["_id"] == PROBLEM
        problem = Problem.objects.get(_id=PROBLEM)
        opened = {"problem_id": PROBLEM, "service_type": "socratic_hint"}
        conversation = api(client, "agent/v1/conversations", opened)
        assert api(client, "agent/v1/conversations", opened) == conversation
        cid = conversation["conversation_id"]
        hint = {**OPTIONS, **opened, "conversation_id": cid, "student_explanation": "我想先检查边界能否到达 SYNTHETIC_PRIVATE"}
        rejected(client, 409, "HINT_NOT_AVAILABLE", body=hint)
        for _ in range(3):
            wrong_event = practice(client, problem, -1)
        assert api(client, "learning/review")["attempts"] == 3
        event = practice(client, problem, 0)
        sid = event.submission_id
        original, rating = snapshot(client)
        with session("smoke_root", os.environ["DJANGO_SUPERUSER_PASSWORD"]) as admin:
            api(admin, "admin/submission/rejudge", {"id": sid})
        new = finalized(sid, event.revision+1, 0)
        review, updated = snapshot(client)
        assert rating == updated and review["version"] != original["version"]
        assert RatingHistory.objects.filter(user=user).count() == 4
        assert api(client, "learning/readings", {"knowledge_code": "demo_bfs", "query": "如何区分相邻的层？"})["articles"]
        path = api(client, "recommendation/refresh", TARGET)
        assert path["steps"][-1]["knowledge_code"] == "demo_bfs"
        assert not any(s["problem_id"] == PROBLEM for s in path["steps"])
        assert api(client, "recommendation/path")["path_id"] == path["path_id"]
        assert not packets and ProviderAttempt.objects.count() == initial and AgentRun.objects.count() == runs
        progress("login, open, three WA, one AC, rejudge, review, path and readings produced no runs")
        local = request(client, {**OPTIONS, "service_type": "code_explanation", "submission_id": wrong_event.submission_id})
        assert "本地规则" in local["result"]["summary"] and not packets
        path_body = {**OPTIONS, "service_type": "learning_path_explanation", "path_id": path["path_id"]}
        detail = request(client, path_body)
        assert len(detail["result"]["steps"]) == len(path["steps"])
        assert request(client, path_body)["cached"] and len(packets) == 1
        summary = request(client, {**OPTIONS, "service_type": "learning_review", "knowledge_code": "demo_bfs",
                                   "review_version": review["version"]})
        excerpt = review["topics"][0]["source"]["excerpt"]
        assert summary["result"]["quote"] in excerpt and len(packets) == 2
        elapsed = []
        for level in range(1, 4):
            current = AgentConversation.objects.get(pk=cid)
            remaining = (current.hint_available_time-timezone.now()).total_seconds()
            assert 0 < remaining <= 180
            if level == 1:
                assert (current.hint_available_time-current.first_opened_time).total_seconds() >= 179
            rejected(client, 409, "HINT_NOT_AVAILABLE", body=hint)
            before = AgentRun.objects.count()
            progress(f"waiting for level {level} ({remaining:.1f} s)")
            start = time.monotonic()
            time.sleep(remaining+1)
            elapsed.append(round(time.monotonic()-start, 2))
            rejected(client, 400, "INPUT_INVALID", body={**hint, "student_explanation": " "})
            assert len(packets) == level+1 and AgentRun.objects.count() == before
            result = request(client, hint)["result"]
            assert result["hint_level"] == level and bool(result["next_hint_available_at"]) == (level < 3)
        rejected(client, 409, "HINT_LEVEL_CONFLICT", body=hint)
        _, other = student("qa_budget")
        other_path = api(other, "recommendation/refresh", TARGET)
        request(other, {**path_body, "path_id": other_path["path_id"]}, error="BUDGET_EXCEEDED")
        private = ("SYNTHETIC", user.username, PROBLEM, problem.title, "demo_bfs", sid, wrong_event.submission_id,
                   path["path_id"], review["version"], cid, excerpt[:12], "student_explanation", "tool_calls")
        check_packets(packets, private)
        assert ProviderAttempt.objects.count() == initial+5
        assert ProviderAttempt.objects.filter(run__user=user, status="received", external=True, input_tokens=31, output_tokens=9).count() == 5
        assert snapshot(client)[1] == rating
        return {"automatic_runs": 0, "automatic_calls": 0, "submissions": 4, "accepted": 1,
                "accepted_revision": [event.revision, new.revision], "history_after_rejudge": 4, "rating_changed": False,
                "calls": {"code": 0, "path": 1, "cached_path": 0, "review": 1, "hints": 3, "over_budget": 0},
                "hint_interval_s": 180, "wall_wait_s": elapsed, "fourth_hint_status": 409, "empty_explanation_status": 400,
                "idempotent_repeats": True, "mode": endpoint.mode, "loopback_packets": len(packets),
                "private_canaries_found": 0, "simulated_usage": {"prompt": 155, "completion": 45}}


def recover(expanded=False):
    assert not policy.available()
    initial = ProviderAttempt.objects.count()
    installed = {}
    for problem in Problem.objects.all():
        assert problem.visible and judgeable(problem) and problem._id not in installed
        installed[problem._id] = (Path(settings.TEST_CASE_DIR) / problem.test_case_id, len(problem.test_case_score))
    cases = verify_suites(HERE, installed, expanded)
    # Rotate only the throwaway account created by this harness. No login secrets travel between runs.
    run = AgentRun.objects.filter(provider="capture", user__username__startswith="qa_capture_",
                                  service_type="socratic_hint", status="succeeded", conversation__current_hint_level=3).latest("created_time")
    user = run.user
    assert user.is_authenticated and not user.is_super_admin() and Submission.objects.filter(user_id=user.pk).count() == 4
    password = token_hex(10)
    user.set_password(password)
    user.save(update_fields=["password"])
    with session(user.username, password) as client:
        assert api(client, "website")["generation"] == "disabled"
        review, _ = snapshot(client)
        assert not review["model_available"]
        rejected(client, 409, "DEPENDENCY_NOT_READY", endpoint=RUNS + "/" + str(run.pk))
        path = api(client, "recommendation/path")
        assert path["steps"][-1]["knowledge_code"] == "demo_bfs"
        rejected(client, 503, "DEPENDENCY_NOT_READY", body={**OPTIONS, "service_type": "learning_path_explanation",
                                                          "path_id": path["path_id"]})
        sid = Submission.objects.get(user_id=user.pk, result=0).pk
        result = request(client, {**OPTIONS, "service_type": "code_explanation", "submission_id": sid})
        assert "本地规则" in result["result"]["summary"]
        assert len(api(client, "recommendation/refresh", TARGET)["steps"]) > 0
        assert ProviderAttempt.objects.count() == initial
    return {"generation": "disabled", "saved_history": 4, "saved_path": True, "saved_test_suites": len(installed),
            "cases_matching_release": cases, "old_run_http": 409,
            "disabled_generation_http": 503, "rules": "succeeded", "new_provider_calls": 0}


if __name__ == "__main__":
    wait(lambda: JudgeServer.objects.count() == 1 and JudgeServer.objects.get().status == "normal", "judge heartbeat")
    if sys.argv[1:] == ["capture"]:
        report = capture()
    elif sys.argv[1:] in (["recover"], ["recover", "--expanded"]):
        report = recover(expanded="--expanded" in sys.argv)
    else:
        raise SystemExit("Expected capture or recover [--expanded]")
    print(json.dumps(report, indent=2))
