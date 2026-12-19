from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier
from unittest import mock

from django.db import connections
from django.test import TransactionTestCase
from django.urls import reverse
from rest_framework.test import APIClient

from account.models import User, UserProfile
from problem.models import Problem, ProblemTag
from judge.models import JudgeDispatch
from judge.services import recover_dispatches
from utils.api.tests import APITestCase
from .models import Submission

DEFAULT_PROBLEM_DATA = {"_id": "A-110", "title": "test", "description": "<p>test</p>", "input_description": "test",
                        "output_description": "test", "time_limit": 1000, "memory_limit": 256, "difficulty": "Low",
                        "visible": True, "tags": ["test"], "languages": ["C", "C++", "Java", "Python2"], "template": {},
                        "samples": [{"input": "test", "output": "test"}], "spj": False, "spj_language": "C",
                        "spj_code": "", "test_case_id": "499b26290cc7994e0b497212e842ea85",
                        "test_case_score": [{"output_name": "1.out", "input_name": "1.in", "output_size": 0,
                                             "stripped_output_md5": "d41d8cd98f00b204e9800998ecf8427e",
                                             "input_size": 0, "score": 0}],
                        "rule_type": "ACM", "hint": "<p>test</p>", "source": "test"}

DEFAULT_SUBMISSION_DATA = {
    "problem_id": "1",
    "user_id": 1,
    "username": "test",
    "code": "xxxxxxxxxxxxxx",
    "result": -2,
    "info": {},
    "language": "C",
    "statistic_info": {}
}


# todo contest submission


class SubmissionPrepare(APITestCase):
    def _create_problem_and_submission(self):
        user = self.create_admin("test", "test123", login=False)
        problem_data = deepcopy(DEFAULT_PROBLEM_DATA)
        tags = problem_data.pop("tags")
        problem_data["created_by"] = user
        self.problem = Problem.objects.create(**problem_data)
        for tag in tags:
            tag = ProblemTag.objects.create(name=tag, normalized_name=tag.lower())
            self.problem.tags.add(tag)
        self.problem.save()
        self.submission_data = deepcopy(DEFAULT_SUBMISSION_DATA)
        self.submission_data["problem_id"] = self.problem.id
        self.submission = Submission.objects.create(**self.submission_data)


class SubmissionListTest(SubmissionPrepare):
    def setUp(self):
        self._create_problem_and_submission()
        self.create_user("123", "345")
        self.url = self.reverse("submission_list_api")

    def test_get_submission_list(self):
        resp = self.client.get(self.url, data={"limit": "10"})
        self.assertSuccess(resp)


@mock.patch("judge.tasks.judge_task.send")
class SubmissionAPITest(SubmissionPrepare):
    def setUp(self):
        self._create_problem_and_submission()
        self.user = self.create_user("123", "test123")
        self.url = self.reverse("submission_api")

    def test_create_submission(self, judge_task):
        with self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(self.url, self.submission_data)
        self.assertSuccess(resp)
        judge_task.assert_called()

    def test_retry_recovers_the_receipt_without_a_second_dispatch_or_throttle(self, judge_task):
        headers = {"HTTP_IDEMPOTENCY_KEY": "lost-response"}
        with self.captureOnCommitCallbacks(execute=True):
            first = self.client.post(self.url, self.submission_data, **headers)
            self.assertSuccess(first)
            with mock.patch("submission.views.oj.SubmissionAPI.throttling", return_value="Please wait"):
                retry = self.client.post(self.url, self.submission_data, **headers)
        self.assertEqual(retry.data, first.data)
        judge_task.assert_called_once()
        sid = first.data["data"]["submission_id"]
        detail = self.client.get(self.url, {"id": sid})
        self.assertSuccess(detail)
        self.assertNotIn("lost-response", str(detail.data))
        # Intentionally submitting the same program again remains possible.
        other = self.client.post(self.url, self.submission_data, HTTP_IDEMPOTENCY_KEY="intentional")
        self.assertSuccess(other)
        self.assertNotEqual(other.data, first.data)

    def test_receipt_rejects_changed_input_and_respects_visibility_and_owner(self, judge_task):
        headers = {"HTTP_IDEMPOTENCY_KEY": "one-intent"}
        first = self.client.post(self.url, self.submission_data, **headers)
        self.assertSuccess(first)
        for change in ({"language": "C++"}, {"code": "different"}, {"problem_id": self.problem.pk + 1}):
            self.assertFailed(self.client.post(self.url, {**self.submission_data, **change}, **headers))
        self.problem.visible = False
        self.problem.save(update_fields=["visible"])
        self.assertFailed(self.client.post(self.url, self.submission_data, **headers))
        self.problem.visible = True
        self.problem.save(update_fields=["visible"])
        self.create_user("another", "other-password")
        another = self.client.post(self.url, self.submission_data, **headers)
        self.assertSuccess(another)
        self.assertNotEqual(first.data, another.data)
        self.assertEqual(JudgeDispatch.objects.count(), 2)

    def test_bad_key_or_interrupted_dispatch_never_reserves_an_attempt(self, judge_task):
        for key in ("", "two words", "z" * 101):
            self.assertFailed(self.client.post(self.url, self.submission_data, HTTP_IDEMPOTENCY_KEY=key))
        before = Submission.objects.count()
        with mock.patch("submission.views.oj.request_judge", side_effect=RuntimeError("interrupted")):
            error = self.client.post(self.url, self.submission_data, HTTP_IDEMPOTENCY_KEY="retry")
        self.assertEqual(error.data["error"], "server-error")
        self.assertEqual(Submission.objects.count(), before)
        self.assertSuccess(self.client.post(self.url, self.submission_data, HTTP_IDEMPOTENCY_KEY="retry"))
        self.assertEqual(Submission.objects.count(), before + 1)
        self.assertEqual(JudgeDispatch.objects.count(), 1)

    def test_broker_failure_keeps_one_submission_and_recoverable_dispatch(self, judge_task):
        self._assert_broker_failure_keeps_submission(judge_task, self.url)

    def test_plugin_broker_failure_keeps_one_submission_and_recoverable_dispatch(self, judge_task):
        self._assert_broker_failure_keeps_submission(judge_task, self.reverse("plugin_submission_api"))

    def _assert_broker_failure_keeps_submission(self, judge_task, url):
        before = Submission.objects.count()
        judge_task.side_effect = RuntimeError("broker unavailable")
        with self.assertLogs("judge.services", level="WARNING"), self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(url, self.submission_data)
        self.assertSuccess(response)
        submission_id = response.data["data"]["submission_id"]
        dispatch = JudgeDispatch.objects.get(submission_id=submission_id)
        self.assertEqual((dispatch.status, dispatch.delivered_time), ("queued", None))
        self.assertEqual(Submission.objects.count(), before + 1)
        judge_task.reset_mock(side_effect=True)
        self.assertEqual(recover_dispatches(), 1)
        judge_task.assert_called_once_with(submission_id, self.problem.pk)
        self.assertEqual(Submission.objects.count(), before + 1)

    def test_create_submission_with_wrong_language(self, judge_task):
        self.submission_data.update({"language": "Python3"})
        resp = self.client.post(self.url, self.submission_data)
        self.assertFailed(resp)
        self.assertDictEqual(resp.data, {"error": "error",
                                         "data": "Python3 is not allowed in the problem"})
        judge_task.assert_not_called()

    def test_shared_oi_detail_never_exposes_submission_ip(self, judge_task):
        self.problem.rule_type = "OI"
        self.problem.share_submission = True
        self.problem.save(update_fields=["rule_type", "share_submission"])
        self.submission.ip = "198.51.100.17"
        self.submission.info = {"data": [{"result": 0, "cpu_time": 1}]}
        self.submission.save(update_fields=["ip", "info"])
        response = self.client.get(self.url, {"id": self.submission.pk})
        self.assertSuccess(response)
        self.assertNotIn("ip", response.data["data"])
        self.assertEqual(response.data["data"]["info"], self.submission.info)
        self.assertEqual(response.data["data"]["code"], self.submission.code)


class ConcurrentPracticeSubmissionTest(TransactionTestCase):
    @mock.patch("judge.tasks.judge_task.send")
    @mock.patch("submission.views.oj.SubmissionAPI.throttling", return_value=None)
    def test_two_clients_receive_one_submission_and_one_dispatch(self, throttle, send):
        user = User.objects.create(username="parallel-student")
        UserProfile.objects.create(user=user)
        fields = deepcopy(DEFAULT_PROBLEM_DATA)
        fields.pop("tags")
        problem = Problem.objects.create(created_by=user, **fields)
        clients = [APIClient(), APIClient()]
        for client in clients:
            client.force_login(user)
        gate = Barrier(2, timeout=10)

        def send_attempt(client):
            try:
                gate.wait()
                payload = {"problem_id": problem.pk, "language": "C", "code": "int main(void) { return 0; }"}
                response = client.post(reverse("submission_api"), payload, HTTP_IDEMPOTENCY_KEY="concurrent")
                self.assertIsNone(response.data["error"])
                return response.data["data"]["submission_id"]
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            receipts = list(pool.map(send_attempt, clients))
        self.assertEqual(receipts, [Submission.objects.get().pk] * 2)
        self.assertEqual(JudgeDispatch.objects.get().submission_id, receipts[0])
        send.assert_called_once()
        throttle.assert_called_once()
