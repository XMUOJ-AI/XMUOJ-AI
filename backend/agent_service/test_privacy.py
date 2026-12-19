import json
import threading
import time
from contextlib import contextmanager
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from django.test import TestCase, override_settings
from django.utils import timezone
from knowledge.models import ProblemKnowledge
from knowledge.tests import make_problem, make_point
from learning.models import LearningPath, LearningPathStep
from learning.ratings import replay_user
from learning.review import recent_review
from rag.models import RagDocument
from rag.services import ingest_document
from utils.contract_api import ContractError
from . import policy, provider, runtime, services, tools
from .models import AgentRun, AgentMessage, ErrorPattern, ProviderAttempt
from .tests import CODE, Fixture


@contextmanager
def capture(replies, **settings):
    packets = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            packets.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            reply = replies.pop(0) if replies else 503
            if isinstance(reply, int):
                self.send_response(reply)
                self.send_header("Location", "/never")
                self.end_headers()
                self.wfile.write(b"SYNTHETIC_PROVIDER_SECRET")
                return
            self.send_response(200)
            self.end_headers()
            message = reply if "tool_calls" in reply else {"content": json.dumps(reply)}
            self.wfile.write(json.dumps({"choices": [{"message": message, "finish_reason": "stop"}],
                                         "usage": {"prompt_tokens": 31, "completion_tokens": 9}}).encode())

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .02}, daemon=True)
        thread.start()
        try:
            with override_settings(AGENT_MODEL_URL=f"http://127.0.0.1:{server.server_port}/v1/chat/completions", **settings):
                yield packets
        finally:
            server.shutdown()
            thread.join()


HINT = {"question": "题目要求输出哪个量？", "focus": "核对目标"}
PATH = {"overview": "先确认练习目标。", "step_1": "手推小样例。", "next_action": "记录预期结果。"}


@override_settings(AGENT_MODEL_SCOPE="capture", AGENT_MODEL_API_KEY="synthetic-fixture", AGENT_MODEL_NAME="capture",
                   AGENT_DAILY_CALL_LIMIT=10, AGENT_THINK_SECONDS=0)
class PrivacyTests(Fixture, TestCase):
    def execute(self, payload):
        run = self.create(payload)
        runtime.execute(run.pk)
        run.refresh_from_db()
        return run

    def path(self):
        path = LearningPath.objects.create(user=self.user, target_knowledge=self.point)
        LearningPathStep.objects.create(learning_path=path, step_order=1, knowledge_point=self.point, problem=self.problem,
                                        reason_code="target_practice", reason_text="SYNTHETIC_REASON")
        return {"service_type": "learning_path_explanation", "options": {"language": "zh-CN"}, "path_id": str(path.pk)}

    def hint(self):
        conversation, _ = services.start_conversation(self.user, {"problem_id": self.problem._id, "service_type": "socratic_hint"})
        return {"service_type": "socratic_hint", "problem_id": self.problem._id, "conversation_id": str(conversation.pk),
                "student_explanation": "边界 SYNTHETIC_PRIVATE 学生输入 18900000000", "options": {"language": "zh-CN"}}

    def test_egress_and_local_restoration_in_both_modes(self):
        self.point.code = "demo_bfs"
        self.point.name = "SYNTHETIC_TOPIC_NAME"
        self.point.save()
        self.sub.code = "SYNTHETIC_CODE"
        self.sub.save()
        self.problem.description = "SYNTHETIC_HIDDEN"
        self.problem.title = "SYNTHETIC_TITLE"
        self.problem.save()
        replay_user(self.user.pk)
        excerpt = "SYNTHETIC_LECTURE 请画一张小图，标记访问顺序。"
        ingest_document(self.author, {"title": "SYNTHETIC_DOCUMENT", "source_type": "lecture", "source_id": "lecture",
                                      "content": excerpt, "metadata": {"knowledge_id": self.point.pk}, "status": "active"})
        review = {"service_type": "learning_review", "options": {"language": "zh-CN"}, "knowledge_code": self.point.code,
                  "review_version": recent_review(self.user.pk)["version"]}
        path, hint = self.path(), self.hint()
        AgentMessage.objects.create(conversation_id=hint["conversation_id"], sequence=1, role="assistant", content="SYNTHETIC_HISTORY")
        for mode in ("tools", "json_schema"):
            with self.subTest(mode=mode), capture([PATH, {"overview": "手推练习", "next_action": "尝试一个边界输入。"}, HINT],
                                                  AGENT_MODEL_MODE=mode) as packets:
                explanation, summary, question = (self.execute(data) for data in (path, review, hint))
                for run in (explanation, summary, question):
                    self.assertEqual((run.status, run.tool_call_count, run.input_tokens, run.output_tokens), ("succeeded", 0, 31, 9), run.error_code)
                self.assertEqual(explanation.output_payload["path_id"], path["path_id"])
                self.assertEqual(explanation.output_payload["steps"][0]["knowledge_code"], self.point.code)
                self.assertEqual(summary.output_payload["quote"], excerpt)
                self.assertEqual(question.output_payload["hint_level"], 1 if mode == "tools" else 2)
                self.assertEqual(len(packets), 3)
                wire = json.dumps(packets, ensure_ascii=False)
                for private in ("SYNTHETIC", "18900000000", self.user.username, self.problem._id, self.point.code, hint["conversation_id"],
                                path["path_id"], review["review_version"], "user_id", "tool_calls", "student_explanation", self.sub.pk):
                    self.assertNotIn(private, wire)
                for packet in packets:
                    self.assertNotIn("tools", packet)
                    self.assertEqual(packet["response_format"]["type"], "json_object" if mode == "tools" else "json_schema")
                self.assertEqual(json.loads(packets[0]["messages"][1]["content"])["步骤"][0]["类别"], "广度优先搜索")
                self.assertEqual(json.loads(packets[1]["messages"][1]["content"])["类别"], "广度优先搜索")
                self.assertEqual(json.loads(packets[2]["messages"][1]["content"])["关注"], "边界情况")
                cached = self.create(review)
                self.assertEqual(cached.cached_from_id, summary.pk)
                self.assertEqual(len(packets), 3)
                AgentRun.objects.update(created_time=timezone.now()-timedelta(minutes=2))
                if mode == "json_schema":
                    services.authorize_run(self.user, cached.pk)
                    RagDocument.objects.filter(source_id="lecture").update(access_scope="teacher")
                    with self.assertRaises(ContractError):
                        services.authorize_run(self.user, cached.pk)
        self.assertEqual(ProviderAttempt.objects.count(), 6)

    def test_rules_without_credentials_and_pattern_revocation(self):
        with capture([], AGENT_MODEL_API_KEY="", AGENT_DAILY_CALL_LIMIT=0) as packets:
            run = self.execute(self.payload("code_explanation"))
            self.assertEqual(run.status, "succeeded", run.error_code)
            self.assertIn("未匹配", run.output_payload["summary"])
            pattern = ErrorPattern.objects.create(code="check", problem=self.problem, verdict="WA", cause_short="单点", fix_direction="手推单点输入。",
                                                  retrieval_text="print", review_status="approved")
            feedback = self.execute(self.payload())
            self.assertEqual(feedback.output_payload["likely_causes"][0]["check_first"], pattern.fix_direction)
            pattern.review_status = "pending"
            pattern.save()
            with self.assertRaises(ContractError):
                services.authorize_run(self.user, feedback.pk)
            self.assertEqual(packets, [])
            self.assertNotIn(self.sub.code, str(feedback.tool_calls.get().arguments))

    def test_joint_error_pattern_requires_both_scopes_on_generation_and_replay(self):
        other = make_problem(self.author, "PRIVATE2", visible=False)
        inactive = make_point("archived", self.author, status="draft")
        rows = [("other", other, self.point), ("archived", self.problem, inactive), ("both", self.problem, self.point),
                ("topic", None, self.point), ("problem", self.problem, None)]
        for code, problem, point in rows:
            ErrorPattern.objects.create(code=code, problem=problem, knowledge_point=point, verdict="WA", cause_short="边界",
                                        fix_direction="手推一个小样例。", retrieval_text="print", review_status="approved")
        run = self.execute(self.payload())
        self.assertEqual(run.status, "succeeded", run.error_code)
        refs = run.tool_calls.get().result_summary["references"]
        included = ErrorPattern.objects.filter(pk__in=[r["id"] for r in refs["patterns"]]).values_list("code", flat=True)
        self.assertEqual(set(included), {"topic", "problem", "both"})
        tools.check_references(refs)
        ProblemKnowledge.objects.filter(problem=self.problem).delete()
        with self.assertRaises(ContractError):
            tools.check_references(refs)
        with self.assertRaises(ContractError):
            services.authorize_run(self.user, run.pk)
        self.assertEqual(list(tools.permitted_patterns(self.problem).values_list("code", flat=True)), ["problem"])

    def test_no_automatic_retry_or_tool_followup_and_real_admission(self):
        calls = {"tool_calls": [{"function": {"name": "get_submission", "arguments": "SYNTHETIC_PRIVATE"}}]}
        with capture([503, 307, calls, HINT], AGENT_DAILY_CALL_LIMIT=4) as packets:
            hint = self.hint()
            for expected in ("AGENT_PROVIDER_UNAVAILABLE", "AGENT_PROVIDER_UNAVAILABLE", "AGENT_TOOL_NOT_ALLOWED"):
                run = self.execute(hint)
                self.assertEqual(run.error_code, expected)
                self.assertNotIn("SYNTHETIC", run.error_message)
                self.assertFalse(run.tool_calls.exists())
            self.assertEqual(len(packets), 3)
            run = self.execute(hint)
            self.assertEqual(run.status, "succeeded")
            self.assertEqual(self.execute(hint).error_code, "AGENT_BUDGET_EXCEEDED")
            self.assertEqual(len(packets), 4)
            self.assertNotIn("SYNTHETIC", str(packets))
            self.assertEqual(list(ProviderAttempt.objects.order_by("pk").values_list("input_tokens", flat=True)), [None, None, 31, 31])

    def test_parallel_admission_and_stale_lease(self):
        with capture([PATH], AGENT_MAX_CONCURRENT=1) as packets:
            path = self.path()
            busy = ProviderAttempt.objects.create(run=self.create(self.hint()), external=True)
            self.assertEqual(self.execute(path).error_code, "AGENT_RATE_LIMITED")
            self.assertFalse(packets)
            ProviderAttempt.objects.filter(pk=busy.pk).update(started_time=timezone.now()-timedelta(seconds=90))
            self.assertEqual(self.execute(path).status, "succeeded")
            busy.refresh_from_db()
            self.assertEqual(busy.status, "unknown")
            self.assertEqual(len(packets), 1)

    def test_untrusted_transport_and_configuration_drift(self):
        with capture([]) as packets:
            path = self.path()
            run = self.create(path)
            with self.assertRaises(ContractError):
                provider.complete([{"role": "user", "content": "SYNTHETIC_CODE"}], [], time.monotonic()+5, run)
            with override_settings(AGENT_MODEL_SCOPE="local"):
                runtime.execute(run.pk)
                run.refresh_from_db()
                self.assertEqual(run.error_code, "AGENT_DEPENDENCY_NOT_READY")
            for changes in ({"AGENT_MODEL_SCOPE": "external"}, {"AGENT_DAILY_CALL_LIMIT": "invalid"}, {"AGENT_MODEL_API_KEY": ""},
                            {"AGENT_TIMEOUT_SECONDS": 0}, {"AGENT_DAILY_CALL_LIMIT": 0}, {"AGENT_MAX_CONCURRENT": 0},
                            {"AGENT_MODEL_URL": "https://example.org/api", "AGENT_MODEL_SCOPE": "local"},
                            {"AGENT_MODEL_URL": "https://127.0.0.1@example.org/api"}, {"AGENT_MODEL_URL": "https://127.0.0.1%2F@example.org/api"}):
                with override_settings(**changes):
                    self.assertFalse(policy.available())
            self.assertEqual(packets, [])
        with override_settings(AGENT_MODEL_SCOPE="external", AGENT_MODEL_URL="https://model.example.org/api"):
            self.assertTrue(policy.available())

    def test_local_multi_round_is_billed_per_http_attempt(self):
        tool = {"tool_calls": [{"id": "a", "function": {"name": "get_submission", "arguments": json.dumps({"submission_id": self.sub.pk})}}]}
        with capture([tool, CODE], AGENT_MODEL_SCOPE="local") as packets:
            run = self.execute(self.payload("code_explanation"))
            self.assertEqual((run.status, run.input_tokens, run.output_tokens), ("succeeded", 62, 18))
            self.assertEqual(run.provider_attempts.filter(status="received", external=False).count(), len(packets))
            self.assertEqual(len(packets), 2)
