"""Optional schema-constrained inference for servers without function calling."""
from copy import deepcopy

from knowledge.models import ProblemKnowledge
from rag.safety import normalize_text
from utils.contract_api import ContractError
from .contracts import result_schema
from .tools import dispatch


def diagnostic_checks(ctx, problem_id, submission):
    if submission["verdict"] not in ("WA", "TLE", "MLE", "RE", "CE") or not submission["code"].strip():
        return []
    args = {"problem_id": problem_id, "verdict": submission["verdict"], "code_snippet": submission["code"]}
    found = dispatch(ctx, "search_error_patterns", args)
    ctx.run.tool_call_count += 1
    if not found["ok"]:
        return []
    # Lexical overlap is a retrieval signal, never a probability of a particular defect.
    return [{"possible_cause": row["cause_short"], "check": row["fix_direction"]}
            for row in found["data"]["patterns"] if row["confidence"] > 0 and 0 < len(row["fix_direction"]) <= 500][:3]


def constrain(ctx, initial):
    """Constrain known fields before inference. Runtime still validates every result."""
    run = ctx.run
    schema = result_schema(run.service_type)
    properties = schema["properties"]
    initial.pop("user_id", None)
    instruction = "只根据所附资料用简洁中文回答。没有工具可调用，不复述字段名或输出格式。"
    if run.service_type == "learning_path_explanation":
        path = initial["path"]
        properties["path_id"] = {"enum": [path["path_id"]]}
        steps = []
        for step in path["steps"]:
            item = deepcopy(properties["steps"]["items"])
            for key in ("order", "knowledge_code"):
                item["properties"][key] = {"enum": [step[key]]}
            steps.append(item)
        # Draft 7 tuple validation binds every reason to its existing path position.
        properties["steps"] = {"type": "array", "items": steps, "minItems": len(steps), "additionalItems": False}
        initial["path"] = {"target": path["target"], "steps": [
            {key: row[key] for key in ("order", "knowledge_code", "knowledge_name", "title", "reason_text")} for row in path["steps"]]}
        instruction += ("每一步用一句话说明该知识如何帮助完成目标，不能只重复名称。缺少题目时只建议复习，不要虚构练习或声称学生没有掌握。"
                        "next_action 只给起始步骤的一个具体操作，避免复述 overview。")
    elif run.service_type in ("socratic_hint", "code_explanation"):
        # The same allowlist, audit and reference-revocation checks apply to prefetched context.
        problem_id = run.problem._id if run.problem_id else run.submission.problem._id
        info = dispatch(ctx, "get_problem_info", {"problem_id": problem_id})
        run.tool_call_count += 1
        if not info["ok"]:
            raise ContractError("AGENT_DEPENDENCY_NOT_READY", "当前题面无法读取，请稍后重试", 503, retryable=True)
        initial["problem"] = {k: info["data"][k] for k in ("title", "description", "input_description", "output_description")}
        if run.service_type == "socratic_hint":
            level = run.input_payload["expected_hint_level"]
            properties["hint_level"] = {"enum": [level]}
            properties["next_hint_available_at"] = {"type": "null"}
            focus = ("理解题意与目标", "识别知识点和关键条件", "思考算法方向与边界情况")[level-1]
            if level == 1:
                properties["focus"] = {"enum": ["理解题意", "明确需要求出的量", "检查输入与输出"]}
                instruction += "此时不透露算法名、数据结构、搜索方法或缩写，问题只涉及题目中的对象和要求。"
            instruction += f"这次只引导学生{focus}。结合学生的想法提出一个小问题，不能直接作答。"
        else:
            submission = initial["submission"]
            lines = submission["code"].splitlines()
            initial["submission"] = {"language": submission["language"], "verdict": submission["verdict"],
                                     "code": "\n".join(f"L{i} {line}" for i, line in enumerate(lines, 1))}
            if submission["verdict"] != "AC":
                # The first diagnostic for a failed run should not present unverified bounds as facts.
                complexity = properties["complexity"]["properties"]
                for key in ("time", "space"):
                    complexity[key] = {"enum": ["待验证"]}
                complexity["assumptions"] = {"type": "array", "maxItems": 0, "items": {"type": "string"}}
                instruction += "这次提交未通过，暂不估计复杂度。对照题意，聚焦一到两处最值得检查的逻辑，不能假定看过评测输入。"
                initial["problem"]["samples"] = info["data"]["samples"][:2]
                initial["checks"] = diagnostic_checks(ctx, problem_id, submission)
                if initial["checks"]:
                    directions = [row["check"] for row in initial["checks"]]
                    properties["improvement_directions"] = {"type": "array", "minItems": 1, "maxItems": 1,
                                                            "items": {"enum": directions}}
                    properties["sections"]["items"]["properties"]["title"] = {"enum": ["请先验证这一点"]}
                    instruction += ("checks 是审核过的排查线索，不是错误结论。只按其中一条解释为什么要检查这个位置。"
                                    "结合具体行号，说明如何手算验证。不要给与该线索无关的猜测。")
                else:
                    instruction += "没有可引用的错误模式。只解释提交中可见的行为并提出一个核对问题，不断言具体哪一行有错。"
            sections = properties["sections"]
            sections["maxItems"] = 1 if initial.get("checks") else 3
            refs = sections["items"]["properties"]["code_refs"]
            refs["maxItems"] = 3
            refs["items"] = {"type": "string", "pattern": "^L[1-9][0-9]*$"}
            instruction += "先看判题结果，结合题意检查这份代码的边界情况。指出可自行验证的输入，引用真实行号，不提供修改后的代码。"
    elif run.service_type == "learning_review":
        instruction += "结合已通过次数与题数给出一句观察，再给出一个具体操作。引文只选资料中的一个完整短句。"
    return schema, instruction


def check_grounding(run, output, initial):
    """Reject out-of-range line references and first-stage disclosures of the target concept."""
    if run.service_type == "code_explanation":
        line_count = len(initial["submission"]["code"].splitlines())
        for section in output["sections"]:
            for ref in section["code_refs"]:
                if any(len(number) > 8 or int(number) > line_count for number in ref[1:].split("-L")):
                    raise ContractError("AGENT_OUTPUT_BLOCKED", "解读引用了不存在的行号", 422)
    if run.service_type == "socratic_hint" and run.input_payload["expected_hint_level"] == 1:
        text = "".join(normalize_text(output["question"] + output["focus"]).casefold().split())
        points = ProblemKnowledge.objects.filter(problem_id=run.problem_id, review_status="approved",
                                                 knowledge_point__status="active", role="primary")
        for name, aliases in points.values_list("knowledge_point__name", "knowledge_point__aliases"):
            for label in [name, *aliases]:
                normalized = "".join(normalize_text(label).casefold().split())
                if len(normalized) >= 2 and normalized in text:
                    raise ContractError("AGENT_OUTPUT_BLOCKED", "第一级提示直接给出了知识点，请重试", 422)
