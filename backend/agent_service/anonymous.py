"""Construct a new external task using server-owned vocabulary. Never redact a raw transcript."""
import json
import re

from jsonschema import Draft7Validator
from knowledge.models import ProblemKnowledge
from utils.contract_api import ContractError
from .structured import check_grounding
from .tools import VERDICTS, dispatch


# These are teaching categories, not strings copied from a class, document or user profile.
TOPICS = {
    "bfs": "广度优先搜索", "bfs_basic": "广度优先搜索", "dfs": "深度优先搜索", "dfs_basic": "深度优先搜索",
    "graph": "图的表示", "graph_basic": "图的表示", "graph_basics": "图的表示", "queue": "队列", "queue_basic": "队列",
    "demo_programming_basic": "编程基础", "demo_array": "数组", "demo_stack": "栈", "demo_queue": "队列",
    "demo_graph": "图的表示", "demo_bfs": "广度优先搜索", "demo_dfs": "深度优先搜索",
    "stack": "栈", "stack_basic": "栈", "recursion": "递归", "array": "数组", "simulation": "模拟",
}
REASONS = {"prerequisite_review": "必要前置", "target_practice": "目标练习", "weakness_practice": "巩固练习",
           "initial_practice": "初次尝试", "continued_practice": "继续练习"}
INSTRUCTION = ("你是中文编程学习助手。仅有匿名类别和练习统计，未见任何题面、代码、讲义、原始提问或测试点。"
               "不要假称已读，不推测个人特征，不诊断具体错误，不断言掌握。只给简短自然语言引导，"
               "不直接作答，不给程序、完整解法、链接或工具调用。返回符合下列 JSON Schema 的 JSON 对象。")


def intent(text):
    folded = text.casefold()
    for terms, category in ((("边界", "极端", "越界", "空集"), "边界情况"), (("复杂度", "超时", "效率"), "规模分析"),
                            (("输入", "输出", "题意"), "理解题意"), (("访问", "遍历", "重复"), "状态变化"),
                            (("调试", "错误", "不通过"), "手动验证")):
        if any(word in folded for word in terms):
            return category
    return "梳理思路"


def number(value, maximum):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ContractError("AGENT_INPUT_INVALID", "统计或步骤超出支持范围", 400)
    return value


def build(run, path, topic):
    service = run.service_type
    if service == "learning_path_explanation":
        if not 1 <= len(path["steps"]) <= 100:
            raise ContractError("AGENT_INPUT_INVALID", "学习路径长度不合法", 400)
        data = {"任务": "说明每一步的练习理由，依序对应 step_1 到最后一步", "步骤": [
            {"类别": TOPICS.get(step["knowledge_code"], "基础知识"), "用途": REASONS.get(step["reason_code"], "复习"),
             "方式": "练习" if step["problem_id"] else "回顾概念"} for step in path["steps"]]}
        fields = {"overview": 300, "next_action": 180, **{f"step_{i + 1}": 160 for i in range(len(path["steps"]))}}
    elif service == "learning_review":
        data = {"任务": "结合近七天记录，说明下一次如何验证思路", "类别": TOPICS.get(topic["code"], "基础知识"),
                "提交次数": number(topic["attempts"], 50), "通过次数": number(topic["accepted"], 50), "题数": number(topic["problems"], 50)}
        fields = {"overview": 400, "next_action": 300}
    elif service == "socratic_hint":
        level = number(run.input_payload["expected_hint_level"], 3)
        tasks = {1: "只提问输入输出或目标，禁止透露算法与数据结构名称", 2: "引导辨认关键条件，提出一个问题", 3: "追问算法方向或一个边界情况"}
        if not level:
            raise ContractError("AGENT_INPUT_INVALID", "提示级别无效", 400)
        data = {"任务": tasks[level], "关注": intent(run.input_payload["student_explanation"]), "层级": level}
        if level > 1:
            code = ProblemKnowledge.objects.filter(problem_id=run.problem_id, role="primary", review_status="approved",
                                                   knowledge_point__status="active").values_list("knowledge_point__code", flat=True).first()
            data["类别"] = TOPICS.get(code, "基础知识")
        fields = {"question": 300, "focus": 120}
    else:
        raise ContractError("AGENT_TOOL_NOT_ALLOWED", "此任务不允许外部生成", 403)
    schema = {"type": "object", "additionalProperties": False, "required": list(fields), "properties": {
        key: {"type": "string", "minLength": 1, "maxLength": length} for key, length in fields.items()}}
    messages = [{"role": "system", "content": INSTRUCTION + json.dumps(schema, ensure_ascii=False)},
                {"role": "user", "content": json.dumps(data, ensure_ascii=False)}]
    return messages, schema


def restore(run, path, topic, schema, answer):
    if not Draft7Validator(schema).is_valid(answer) or not all(text.strip() for text in answer.values()):
        raise ContractError("AGENT_OUTPUT_SCHEMA_INVALID", "生成内容与受限任务不符", 422, retryable=True)
    output = {"contains_full_solution": False}
    if run.service_type == "learning_path_explanation":
        output.update(path_id=path["path_id"], overview=answer["overview"], next_action=answer["next_action"],
                      steps=[{"order": row["order"], "knowledge_code": row["knowledge_code"], "reason": answer[f"step_{i + 1}"]}
                             for i, row in enumerate(path["steps"])])
    elif run.service_type == "learning_review":
        # The server, not the model, attaches a visible, verbatim quotation.
        quote = topic["source"]["excerpt"].strip()[:160].strip()
        stop = max(quote.rfind(c) for c in "。！？")
        output.update(**answer, quote=quote[:stop+1] if stop >= 7 else quote)
    else:
        output.update(**answer, hint_level=run.input_payload["expected_hint_level"], next_hint_available_at=None)
        check_grounding(run, output, {})
        if output["hint_level"] == 1 and re.search("bfs|dfs|队列|栈|递归|优先搜索|广搜|深搜|动态规划", output["focus"] + output["question"], re.I):
            raise ContractError("AGENT_OUTPUT_BLOCKED", "第一级提示超出题意范围", 422)
    return output


CHECKS = {"AC": "换一个边界输入，解释每个处理步骤为何成立。", "WA": "用最小输入手推期望输出，再逐项比对。",
          "TLE": "估计最大输入下重复操作的次数，检查是否反复处理相同状态。", "MLE": "估计最坏情况下同时保留的数据量。",
          "RE": "核对下标范围、空容器和递归终止条件。", "CE": "先在本地核对语言版本和首条编译提示。",
          "SE": "本次系统异常无法判断程序表现，请在服务恢复后再试。"}


def local_feedback(ctx, submission):
    """Reviewed lexical matches and line markers are suggestions, never a diagnosis."""
    verdict = VERDICTS.get(submission.result, "未知")
    advice = CHECKS.get(verdict, "选一个小样例手推中间状态，与实际结果比较。")
    matched = []
    if verdict in ("WA", "RE", "MLE", "CE", "TLE") and submission.code.strip():
        name = "search_error_patterns" if ctx.run.service_type == "code_explanation" else "get_error_patterns"
        result = dispatch(ctx, name, {"problem_id": submission.problem._id, "verdict": verdict, "code_snippet": submission.code})
        ctx.run.tool_call_count += 1
        if result["ok"]:
            matched = [row for row in result["data"]["patterns"] if row["confidence"] > 0 and 0 < len(row["fix_direction"]) <= 500
                       and 0 < len(row["cause_short"]) <= 480][:3]
    summary = f"本地规则检查 · 判题结果 {verdict}。未向外部模型发送源码。"
    summary += "以下为关键词匹配到的自查方向，尚未确认原因。" if matched else "未匹配到已审核的错误模式，暂时只能提供通用自查建议。"
    if ctx.run.service_type == "submission_feedback":
        causes = [{"cause": "待验证：" + row["cause_short"], "confidence": 0, "check_first": row["fix_direction"]} for row in matched]
        return {"verdict_summary": summary, "likely_causes": causes or [{"cause": "未定位具体原因", "confidence": 0, "check_first": advice}],
                "next_question": "你能说明最小样例的预期结果和实际结果吗？", "knowledge_refs": [], "contains_full_solution": False}
    sections = [{"title": "判题结果自查", "explanation": advice, "code_refs": []}]
    for pattern, title, check in ((r"\b(for|while)\b", "循环", "手推第一轮和最后一轮，检查何时退出。"),
                                  (r"\b(if|elif|else|switch)\b", "分支", "分别考虑条件成立、不成立和恰好等于边界的情况。")):
        refs = [f"L{i}" for i, line in enumerate(submission.code.splitlines(), 1) if re.search(pattern, line)][:5]
        if refs:
            sections.append({"title": title + "关键词", "explanation": "仅按文本标记行号，可能包含注释。" + check, "code_refs": refs})
    return {"summary": summary, "sections": sections, "complexity": {"time": "待验证", "space": "待验证", "assumptions": []},
            "improvement_directions": [row["fix_direction"] for row in matched], "contains_full_solution": False}
