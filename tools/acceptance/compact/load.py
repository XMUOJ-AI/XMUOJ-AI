"""Real authenticated HTTPS sessions on the compact, isolated Compose acceptance instance."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import json
import math
import sys
from threading import Barrier
import time
from uuid import uuid4

from common import api, student, wait
from submissions import PROGRAMS, SUPPLEMENT, wrong
from django.conf import settings
from django.db import connections
from django.db.models import Count, Sum
from agent_service.models import AgentRun, ProviderAttempt
from agent_service.policy import available
from conf.models import JudgeServer
from problem.models import Problem
from submission.models import PracticeReceipt, Submission
from utils.contract_api import request_fingerprint
from judge.models import JudgeDispatch
from learning.models import LearningSubmissionEvent, RatingHistory, StudentKnowledgeState
from markers import intervals, markers

ALL_PROGRAMS = {**PROGRAMS, **SUPPLEMENT}
QUERY = {"knowledge_code": "graph_lab", "query": "每坐一次公交花费相同，怎样让换乘次数最少？"}
TARGET = {"target_knowledge_code": "demo_bfs"}


def distribution(ms):
    if not ms:
        return {"n": 0}
    data = sorted(ms)
    return dict(n=len(data), **{name: round(data[math.ceil(q*len(data))-1], 2)
                                for name, q in (("p50", .50), ("p95", .95), ("p99", .99), ("max", 1))})


def info(message):
    print(message, file=sys.stderr, flush=True)


def prepare(i):
    try:
        user, client = student("qa_load")
        return Participant(i, user.pk, client)
    finally:
        connections.close_all()


class Participant:
    def __init__(self, index, uid, client):
        self.index, self.uid, self.client = index, uid, client
        self.timings = defaultdict(list)
        self.slot = None
        self.by_minute = defaultdict(lambda: defaultdict(list))
        self.errors = Counter()
        self.calls = Counter()
        self.sent = {}
        self.attempts = {}
        self.last = None

    def measure(self, label, endpoint, body=None, **params):
        start = time.perf_counter()
        self.calls[label] += 1
        try:
            data = api(self.client, endpoint, body, **params)
            if label == "problem":
                assert data["_id"] == params["problem_id"]
            elif label == "refresh":
                assert data["steps"][-1]["knowledge_code"] == TARGET["target_knowledge_code"]
            elif label == "review":
                assert data["user_id"] == self.uid and not data["model_available"]
            elif label == "profile":
                assert data["student_id"] == self.uid
            elif label == "readings":
                assert data["method"] == "semantic" and len(data["articles"]) > 0
                assert all(item["title"] != "权限哨兵" for item in data["articles"])
            elif label == "submit":
                assert data["submission_id"] not in self.sent
            duration = (time.perf_counter()-start)*1000
            self.timings[label].append(duration)
            if self.slot is not None:
                self.by_minute[self.slot][label].append(duration)
            return data
        except Exception as exc:
            # Never copy response bodies, credentials or input strings into the shared report.
            self.errors[(label, type(exc).__name__)] += 1
            return None

    def submit(self, choices, cycle):
        code, problem_id = choices[(self.index+cycle) % len(choices)]
        correct = (self.index+cycle) % 3 != 0
        key = str(uuid4())
        data = self.measure("submit", "submission", {"language": "Python3", "problem_id": problem_id,
                                                     "code": ALL_PROGRAMS[code] if correct else wrong(code)}, key=key)
        self.attempts[request_fingerprint([self.uid, key])] = data["submission_id"] if data else None
        if data:
            self.last = data["submission_id"]
            self.sent[self.last] = (self.uid, problem_id, 0 if correct else -1)

    def practice(self, seconds, start, choices, with_judge):
        slot = 0
        while slot * 5 + self.index / 6 < seconds:
            expected = start + 5*slot + self.index / 6
            time.sleep(max(0, expected-time.monotonic()))
            self.slot = slot // 12
            self.by_minute[self.slot]["schedule_lag"].append(max(0, time.monotonic()-expected)*1000)
            # One refresh/session/minute, one submission/session/150 s. Spread arrivals over 30 slots.
            if with_judge and (slot + self.index) % 30 == 0:
                self.submit(choices, (slot+self.index)//30)
            elif slot % 12 == 0:
                self.measure("refresh", "recommendation/refresh", TARGET)
            elif slot % 12 == 4:
                self.measure("readings", "learning/readings", QUERY)
            elif slot % 6 == 1 and self.last:
                self.measure("verdict", "submission", id=self.last)
            elif slot % 6 == 3:
                self.measure("profile", "learning/profile")
            elif slot % 3 == 2:
                self.measure("review", "learning/review")
            else:
                self.measure("problem", "problem", problem_id="XMUOJ-"+choices[(self.index+slot) % len(choices)][0])
            slot += 1


def exercise_burst(p, barrier, choices):
    for label, endpoint, body, query in (
            ("problem", "problem", None, {"problem_id": "XMUOJ-GRID"}),
            ("refresh", "recommendation/refresh", TARGET, {}),
            ("review", "learning/review", None, {})):
        barrier.wait(timeout=45)
        p.measure(label, endpoint, body, **query)
    barrier.wait(timeout=45)
    p.submit(choices, 0)


def receipt_counts(people):
    # Failed HTTP requests can still commit. Never retry during a timed workload.
    attempts = {key: sid for p in people for key, sid in p.attempts.items()}
    stored = dict(PracticeReceipt.objects.filter(pk__in=attempts).values_list("pk", "submission_id"))
    return {
        "requested": sum(p.calls["submit"] for p in people),
        "acknowledged": sum(sid is not None for sid in attempts.values()),
        "stored": len(stored),
        "stored_without_response": sum(attempts[key] is None for key in stored),
        "missing_or_different": sum(sid is not None and stored.get(key) != sid for key, sid in attempts.items()),
    }


def audit(people):
    sent = {sid: values for person in people for sid, values in person.sent.items()}
    ids = list(sent)
    assert len(ids) == sum(len(p.sent) for p in people) > 0
    users = [p.uid for p in people]
    assert Submission.objects.filter(user_id__in=users).count() == len(sent)
    events = LearningSubmissionEvent.objects.filter(submission_id__in=ids)
    dispatch = JudgeDispatch.objects.filter(submission_id__in=ids)
    wait(lambda: events.filter(status="processed", revision=1, processed_revision=1).count() == len(ids), "profile drain", seconds=150)
    assert dispatch.filter(status="done").count() == len(ids)
    actual = {s.pk: (s.user_id, s.problem_id, s.result) for s in Submission.objects.filter(pk__in=ids).only("user_id", "problem_id", "result")}
    if actual != sent:
        # Surface timing-related misjudgements without exposing accounts, submissions, programs or test inputs.
        differences = [(key, row[2]) for key, row in sent.items() if row != actual.get(key)]
        records = []
        for key, expected in differences:
            sub = Submission.objects.filter(pk=key).select_related("problem").first()
            if not sub:
                records.append({"expected": expected, "missing": True})
                continue
            details = (sub.info or {}).get("data") or []
            cases = [case for case in details if isinstance(case, dict)] if isinstance(details, list) else []
            records.append({"problem": sub.problem._id, "expected": expected, "actual": sub.result,
                            "max_cpu_ms": max((case["cpu_time"] for case in cases), default=None),
                            "max_wall_ms": max((case["real_time"] for case in cases), default=None)})
        info(json.dumps({"verdict_mismatches": records}))
        raise AssertionError("Recorded verdicts differ from known programs")
    history = RatingHistory.objects.filter(submission_id__in=ids)
    assert history.count() == len(ids) == history.values("submission_id").distinct().count()
    assert all(sent[key] == (uid, problem, verdict) for key, uid, problem, verdict in
               history.values_list("submission_id", "user_id", "problem_id", "result"))
    expected = Counter(uid for uid, _, _ in sent.values())
    passed = Counter(uid for uid, _, result in sent.values() if result == 0)
    for row in StudentKnowledgeState.objects.filter(user_id__in=users).values("user_id").annotate(n=Sum("attempt_count"), ac=Sum("accepted_count")):
        assert (row["n"], row["ac"]) == (expected.pop(row["user_id"]), passed[row["user_id"]])
    assert not expected
    for problem in Problem.objects.filter(pk__in={p for _, p, _ in actual.values()}):
        statuses = dict(Submission.objects.filter(problem=problem).order_by().values_list("result").annotate(n=Count("pk")))
        assert problem.accepted_number == statuses.get(0, 0) and problem.submission_number == sum(statuses.values())
    latency = intervals(ids)
    # Per-test sandbox real_time is in ms. The sum need not equal the network request duration.
    latency["sandbox_cases_sum"] = [sum(case["real_time"] for case in details["data"])
                                    for details in Submission.objects.filter(pk__in=ids).values_list("info", flat=True)]
    wait(lambda: JudgeServer.objects.get().task_number == 0, "judge slots")
    return {"judged": len(actual), "accepted": sum(passed.values()), "lost": 0, "duplicate_grades": 0,
            "verdict_errors": 0, "unprocessed": 0, "judge_ms": {k: distribution(v) for k, v in latency.items()}}


def queue_depth():
    counts = dict(JudgeDispatch.objects.filter(status__in=("running", "queued")).values_list("status").annotate(n=Count("pk")))
    return {"queued": counts.get("queued", 0), "running": counts.get("running", 0),
            "judge_slots": JudgeServer.objects.values_list("task_number", flat=True).get(),
            "learning_waiting": LearningSubmissionEvent.objects.exclude(status="processed").count()}


def read_batch(person):
    for _ in range(15):
        person.measure("readings", "learning/readings", QUERY)


def workload(people, choices, mode, seconds):
    with ThreadPoolExecutor(max_workers=len(people)) as pool:
        start = time.monotonic() + .10
        if mode == "readings":
            list(pool.map(read_batch, people))
            return {"active_seconds": round(time.monotonic()-start+.10, 2)}
        if mode == "burst":
            barrier = Barrier(len(people))
            start = time.monotonic()
            futures = [pool.submit(exercise_burst, p, barrier, choices) for p in people]
        else:
            futures = [pool.submit(p.practice, seconds, start, choices, mode == "mixed") for p in people]
        peaks = Counter()
        next_progress = 30
        while True:
            elapsed = time.monotonic() - start
            if mode == "burst":
                if all(f.done() for f in futures):
                    break
            elif elapsed >= seconds:
                break
            if mode in ("mixed", "burst"):
                peaks |= Counter(queue_depth())
            if elapsed >= next_progress:
                info("active %d s, %d returned submission IDs, queue maxima %s" % (elapsed, sum(len(p.sent) for p in people), dict(peaks)))
                next_progress += 30
            time.sleep(.25 if mode == "burst" else 1)
        for future in futures:
            future.result()
    active = time.monotonic()-start
    if mode in ("mixed", "burst"):
        for _ in range(600):
            sample = queue_depth()
            peaks |= Counter(sample)
            if not any(sample.values()):
                break
            time.sleep(.25)
    return {"active_seconds": round(active, 2), "drain_seconds": round(time.monotonic()-start-active, 2),
            "queue_peaks": {key: peaks[key] for key in ("queued", "running", "judge_slots", "learning_waiting")}}


def minutes(people):
    """Bucket by scheduled time so late calls do not migrate to the next interval."""
    totals = defaultdict(lambda: defaultdict(list))
    for participant in people:
        for minute, calls in participant.by_minute.items():
            for key, values in calls.items():
                totals[minute][key].extend(values)
    result = []
    for minute, calls in sorted(totals.items()):
        ordinary = [v for k in ("problem", "profile", "review", "verdict") for v in calls[k]]
        result.append({"minute": minute+1, "n_refresh": len(calls["refresh"]), "n_ordinary": len(ordinary),
                       "p95_ms": {k: distribution(values).get("p95") for k, values in (
                           ("refresh", calls["refresh"]), ("ordinary", ordinary), ("submit", calls["submit"]),
                           ("readings", calls["readings"]), ("schedule_lag", calls["schedule_lag"]))},
                       "refresh_over_1s": sum(ms > 1000 for ms in calls["refresh"]),
                       "ordinary_over_500ms": sum(ms > 500 for ms in ordinary)})
    return result


def report(people):
    times, errors, calls = defaultdict(list), Counter(), Counter()
    for p in people:
        for category, entries in p.timings.items():
            times[category].extend(entries)
        errors.update(p.errors)
        calls.update(p.calls)
    times["ordinary_reads"] = [duration for name in ("problem", "profile", "review", "verdict") for duration in times[name]]
    count = sum(calls.values())
    return {"attempts": dict(calls), "requests": count, "failed": sum(errors.values()),
            "failure_rate": round(sum(errors.values())/count, 6),
            "errors": {"/".join(k): v for k, v in errors.items()},
            "ms": {k: distribution(v) for k, v in times.items() if v}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("base", "mixed", "burst", "readings"))
    parser.add_argument("--seconds", type=int, default=1800)
    args = parser.parse_args()
    assert 5 <= args.seconds <= 3600 and not available()
    assert JudgeServer.objects.count() == int(args.mode != "base")
    if args.mode != "base":
        assert JudgeServer.objects.get().status == "normal"
    before = (AgentRun.objects.count(), ProviderAttempt.objects.count())
    known = {k.removeprefix("XMUOJ-"): v for k, v in Problem.objects.filter(visible=True, _id__startswith="XMUOJ-").values_list("_id", "pk")}
    assert set(known) in (set(PROGRAMS), set(ALL_PROGRAMS)) and len(known) == Problem.objects.count()
    choices = sorted(known.items())
    size = {"burst": 60, "readings": 4}.get(args.mode, 30)
    setup = time.monotonic()
    with ThreadPoolExecutor(max_workers=2) as pool:
        people = list(pool.map(prepare, range(size)))
    assert len({p.uid for p in people}) == size
    setup = round(time.monotonic()-setup, 2)
    info(f"{size} sessions ready in {setup}s")
    result = {"mode": args.mode, "sessions": size, "setup_s": setup, "exercise_pool": len(choices),
              "judge_slot_ceiling": settings.JUDGE_SLOTS_PER_SERVER}
    judge = args.mode in ("mixed", "burst")
    with markers() if judge else nullcontext():
        result.update(workload(people, choices, args.mode, args.seconds))
        result.update(report(people))
        if args.mode in ("mixed", "base"):
            result["minutes"] = minutes(people)
        if judge:
            try:
                receipts = result["receipts"] = receipt_counts(people)
                assert receipts["requested"] == receipts["stored"] == receipts["acknowledged"]
                assert not receipts["missing_or_different"] and not receipts["stored_without_response"]
                result.update(audit(people))
                if settings.JUDGE_SLOTS_PER_SERVER:
                    assert result["queue_peaks"]["judge_slots"] <= settings.JUDGE_SLOTS_PER_SERVER
            except Exception as exc:
                # Preserve measured latencies and receipt counts without logging database rows.
                result["audit_failed"] = type(exc).__name__
    for p in people:
        p.client.close()
    result["automatic_runs"] = AgentRun.objects.count() - before[0]
    result["automatic_provider_attempts"] = ProviderAttempt.objects.count() - before[1]
    print(json.dumps(result, indent=2, sort_keys=True))
    if any(result.get(k) for k in ("audit_failed", "failed", "automatic_runs", "automatic_provider_attempts")):
        raise SystemExit("Load check failed. The partial report is diagnostic only.")


if __name__ == "__main__":
    main()
