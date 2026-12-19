"""Create a self-contained minute report. Only allowlisted numeric measurements leave the QA directory."""
import argparse
import json
import math
from pathlib import Path

if __package__:
    from .assess import check, GOALS, render, require, SCENARIOS
else:
    from assess import check, GOALS, render, require, SCENARIOS


def metric(value, *, count=False):
    require(type(value) in (float, int) and math.isfinite(value) and value >= 0, "invalid measurement")
    require(not count or type(value) is int, "expected a count")
    return value


def summary(name, data):
    values, exceeded = check(name, data)
    machine = data["machine"]
    result = {"sessions": data["sessions"], "requests": data["requests"], "submitted": data.get("judged", 0),
              "peak": metric(machine["peak_used_MiB"]), "exceeded": exceeded,
              "p95": {k: metric(values[k]) for k in ("ordinary_reads", "refresh", "readings", "submit_to_judging",
                      "judging_to_verdict_statement", "terminal_write_to_commit", "commit_to_profile", "submit_to_profile") if k in values}}
    if name not in ("base", "mixed"):
        return result
    result["minutes"] = rows = []
    result["cpu"] = [metric(row["busy_pct"]) for row in machine["minutes_including_setup"]]
    require(len(result["cpu"]) >= len(data["minutes"]) and max(result["cpu"]) <= 100, "missing or invalid CPU samples")
    result["setup"] = metric(data["setup_s"])
    result["readingCount"] = metric(data["ms"]["readings"]["n"], count=True)
    for item in data["minutes"]:
        row = {k: metric(item[k], count=True) for k in ("n_ordinary", "n_refresh", "ordinary_over_500ms", "refresh_over_1s")}
        require(0 <= row["ordinary_over_500ms"] <= row["n_ordinary"] and
                0 <= row["refresh_over_1s"] <= row["n_refresh"], "invalid count above threshold")
        row.update({k: metric(item["p95_ms"][k]) for k in ("ordinary", "refresh", "readings")})
        rows.append(row)
    return result


def page(template, reports, other_base=None):
    render(reports)  # Also enforce the same configuration across the four inputs.
    summaries = {name: summary(name, reports[name]) for name in SCENARIOS}
    mixed = reports["mixed"]
    size = metric(mixed.get("exercise_pool", 20), count=True)
    if other_base is not None:
        require(other_base.get("exercise_pool", 20) == size, "baseline exercise pools differ")
        summaries["comparison"] = summary("base", other_base)
    payload = {"size": size, "ceiling": mixed.get("judge_slot_ceiling", 0), "goals": GOALS, "reports": summaries}
    text = template.decode("utf-8")
    require(text.count("__LOAD_RESULTS__") == 1, "invalid template")
    return text.replace("__LOAD_RESULTS__", json.dumps(payload, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--compare-base", type=Path)
    args = parser.parse_args()
    report = page(Path(__file__).with_name("timeline.html").read_bytes(),
                  {key: json.loads((args.directory/(key+".json")).read_bytes()) for key in SCENARIOS},
                  json.loads(args.compare_base.read_bytes()) if args.compare_base else None)
    with args.output.open("x", encoding="utf-8") as handle:
        handle.write(report)
