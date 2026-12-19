"""Check the four compact load reports for completeness and compare them with the proposed pilot goals."""
import argparse
import json
import math
from pathlib import Path


# sessions, requests, judge submissions, expected AC, one-minute buckets
SCENARIOS = {"base": (30, 720, 0, 0, 2), "readings": (4, 60, 0, 0, 0),
             "burst": (60, 240, 60, 40, 0), "mixed": (30, 10800, 360, 240, 30)}
REQUESTS = {
    "base": {"problem": 240, "profile": 120, "readings": 60, "refresh": 60, "review": 240},
    "readings": {"readings": 60},
    "burst": {"problem": 60, "refresh": 60, "review": 60, "submit": 60},
    "mixed": {"problem": 1820, "profile": 1740, "readings": 870, "refresh": 870, "review": 3480, "submit": 360, "verdict": 1660},
}
GOALS = {"ordinary_reads": 500, "refresh": 1000, "terminal_write_to_commit": 1000}


def require(condition, label):
    if not condition:
        raise ValueError(label)


def check(name, data):
    students, requests, submissions, accepted, minutes = SCENARIOS[name]
    require(not data.get("audit_failed"), name+" incomplete audit")
    require((data["mode"], data["sessions"], data["requests"]) == (name, students, requests), name+" workload")
    require(data["attempts"] == REQUESTS[name], name+" request mix")
    require(not any(data[key] for key in ("failed", "errors", "automatic_runs", "automatic_provider_attempts")), name+" request integrity")
    counts = dict(data["attempts"])
    reads = sum(counts.get(label, 0) for label in ("problem", "profile", "review", "verdict"))
    if reads:
        counts["ordinary_reads"] = reads
    require({k: v["n"] for k, v in data["ms"].items()} == counts, name+" latency coverage")
    machine = data["machine"]
    require(machine["cpus"] == 2 and 0 < machine["memory_MiB"] <= 4096 and machine["samples"] > 0, name+" machine")
    require(not machine["vm_delta"]["oom_kill"] and not any(machine["container_restart_counts"].values()), name+" restarts or OOM")
    services = {"backend", "oj-postgres", "oj-redis", "encoder"}
    if name != "base":
        services.add("judge")
    require(services == set(machine["cgroup_events_delta"]) == set(machine["container_restart_counts"]), name+" container coverage")
    require(all(not v["oom"] and not v["oom_kill"] for v in machine["cgroup_events_delta"].values()), name+" container OOM")
    if minutes:
        buckets = data["minutes"]
        require([m["minute"] for m in buckets] == list(range(1, minutes+1)), name+" minutes")
        require(data["active_seconds"] >= minutes*60 and machine["samples"] >= minutes*55, name+" sampling duration")
        require(sum(m["n_ordinary"] for m in buckets) == reads and
                sum(m["n_refresh"] for m in buckets) == counts["refresh"], name+" bucket totals")
    if submissions:
        # Earlier measurements predate practice request keys.
        if "receipts" in data:
            require(data["receipts"] == {"requested": submissions, "stored": submissions,
                                         "acknowledged": submissions, "stored_without_response": 0,
                                         "missing_or_different": 0}, name+" practice receipts")
        ceiling = data.get("judge_slot_ceiling", 0)
        require(type(ceiling) is int and ceiling >= 0, name+" invalid slot limit")
        if ceiling:
            require(0 <= data["queue_peaks"]["judge_slots"] <= ceiling, name+" judge slots exceeded")
        require((data["judged"], data["accepted"]) == (submissions, accepted), name+" verdict totals")
        require(not any(data[k] for k in ("unprocessed", "duplicate_grades", "lost", "verdict_errors")), name+" verdict integrity")
        for key in ("submit_to_judging", "judging_to_verdict_statement", "terminal_write_to_commit", "commit_to_profile", "submit_to_profile"):
            require(data["judge_ms"][key]["n"] == submissions, name+" judge coverage")
    values = {k: v["p95"] for k, v in {**data["ms"], **data.get("judge_ms", {})}.items()}
    require(all(math.isfinite(x) and x >= 0 for x in values.values()), name+" latency values")
    goals = {"readings": 250} if name == "readings" else GOALS
    exceeded = [k for k, target in goals.items() if k in values and values[k] > target]
    if machine["peak_swap_MiB"] or machine["vm_delta"]["pswpout"] or machine["vm_delta"]["pswpin"]:
        exceeded.append("swap")
    return values, exceeded


def render(reports):
    top = ["| 负载 | 会话 | 请求 | 常规读取 | 路径刷新 | 资料检索 | 整机峰值 MiB |",
           "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    judge = ["| 判题负载 | 提交 | 通过 | 排队 | 判题段 | 终态写入 | 画像更新 | 提交至画像 |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    notices = []
    require(len({reports[n].get("exercise_pool", 20) for n in SCENARIOS}) == 1, "mixed exercise pools")
    require(len({reports[n].get("judge_slot_ceiling", 0) for n in SCENARIOS}) == 1, "mixed judge slot ceilings")
    for name in SCENARIOS:
        data = reports[name]
        values, exceeded = check(name, data)
        notices.extend(name+" / "+k for k in exceeded)
        row = [name, data["sessions"], data["requests"], *(values.get(k, "—") for k in ("ordinary_reads", "refresh", "readings")),
               data["machine"]["peak_used_MiB"]]
        top.append("| "+" | ".join(map(str, row))+" |")
        if "judged" in data:
            row = [name, data["judged"], data["accepted"], *(values[k] for k in ("submit_to_judging", "judging_to_verdict_statement",
                   "terminal_write_to_commit", "commit_to_profile", "submit_to_profile"))]
            judge.append("| "+" | ".join(map(str, row))+" |")
    summary = "建议目标中仍待检查的项目有 " + "、".join(notices) + "。" if notices else "在这四组样本中，各项建议时延目标均达到，未观察到交换。"
    return "\n".join(["时延为毫秒，取 P95。各段分位数不能相加。", "", *top, "", *judge, "", summary, ""])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(render({key: json.loads((args.directory/(key+".json")).read_bytes()) for key in SCENARIOS}))
