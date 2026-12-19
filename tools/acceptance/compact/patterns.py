"""Exercise student-requested self-checks against each deliberately wrong program."""
from io import StringIO
import json

from common import HERE, User, api, student, wait
from functional import OPTIONS, finalized, request
from submissions import PROGRAMS, wrong
from agent_service.models import AgentRun, AgentToolCall, ErrorPattern, ProviderAttempt
from agent_service.policy import available
from conf.models import JudgeServer
from django.core.management import call_command
from problem.models import Problem


def install():
    assert not available()
    path = HERE/"starter-errors.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    assert len(rows) == len({r["code"] for r in rows}) == len(PROGRAMS) == 20
    assert {r["problem_id"] for r in rows} == {"XMUOJ-"+code for code in PROGRAMS}
    call_command("import_error_patterns", str(path), author=User.objects.get(username="demo_reviewer").pk,
                 reviewer=User.objects.get(username="demo_approver").pk, stdout=StringIO())
    return rows


def check(row):
    problem = Problem.objects.get(_id=row["problem_id"], visible=True)
    pattern = ErrorPattern.objects.get(code=row["code"], problem=problem, review_status="approved", verdict="WA")
    user, client = student("qa_rules")
    with client:
        sid = api(client, "submission", {"problem_id": problem.pk, "language": "Python3",
                                         "code": wrong(problem._id.removeprefix("XMUOJ-"))})["submission_id"]
        finalized(sid, 1, -1)
        assert not AgentRun.objects.filter(user=user).exists()
        for service, tool in (("code_explanation", "search_error_patterns"), ("submission_feedback", "get_error_patterns")):
            action = request(client, {**OPTIONS, "service_type": service, "submission_id": sid})
            log = AgentToolCall.objects.get(run_id=action["run_id"], tool_name=tool)
            assert [p["id"] for p in log.result_summary["references"]["patterns"]] == [pattern.pk]
            result = action["result"]
            if service == "code_explanation":
                assert "本地规则" in result["summary"] and result["improvement_directions"] == [row["fix_direction"]]
            else:
                assert "本地规则" in result["verdict_summary"]
                assert result["likely_causes"] == [{"cause": "待验证：" + row["cause_short"], "confidence": 0, "check_first": row["fix_direction"]}]


if __name__ == "__main__":
    wait(lambda: JudgeServer.objects.count() == 1 and JudgeServer.objects.get().status == "normal", "judge heartbeat")
    initial = ProviderAttempt.objects.count()
    rows = install()
    for row in rows:
        check(row)
    assert ProviderAttempt.objects.count() == initial
    print(json.dumps({"synthetic_wrong_submissions": len(rows), "matched_explanations": len(rows),
                      "matched_feedback": len(rows), "automatic_runs": 0, "provider_calls": 0}, indent=2))
