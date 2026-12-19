"""Create the instructor import file. No reference submissions are included in the archive."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from build_graph_demo import exercise, EXERCISES, STAMP
from build_qduoj_batch import build_package, content_hash, write_zip
from starter.catalog import TOPICS, CATALOG, PREREQUISITES
from starter.cases import cases, prerequisite_cases

BATCH = "xmuoj-starter-1.0.0"


def new_record(root, code, spec, generator=cases):
    key = "xmuoj_" + code
    folder = root / "testcases" / key
    folder.mkdir(parents=True)
    all_cases = []
    used = set()
    for question, correct in generator(code):
        if question in used:
            continue
        used.add(question)
        i = len(all_cases)+1
        row = {"id": str(i), "score": None}
        if i == 1:
            sample = {"input": question, "output": correct}
        for field, ext, data in [("input", "in", question), ("output", "out", correct)]:
            path = folder / f"{i}.{ext}"
            path.write_bytes(data.encode())
            row[field+"_path"] = path.relative_to(root).as_posix()
            row[field+"_sha256"] = sha256(data.encode()).hexdigest()
        all_cases.append(row)
    (folder / "manifest.json").write_bytes(json.dumps({"schema_version": "1.0.0", "rule_type": "ACM",
                                                      "spj": False, "total_score": None, "cases": all_cases}).encode())
    name = TOPICS[spec.topic]
    proposal = 1 if spec.rating < 1050 else 2 if spec.rating < 1200 else 3
    record = {
        "schema_version": "1.0.0", "problem_key": key, "source_platform": "xmuoj", "source_id": code,
        "source_url": "https://github.com/XMUOJ-AI/XMUOJ-AI", "title": spec.title, "title_cn": spec.title,
        "description_html": f"<p>{spec.task}</p>", "input_description_html": f"<p>{spec.inputs}</p>",
        "output_description_html": f"<p>{spec.outputs}</p>", "hint_html": None, "samples": [sample],
        "time_limit_ms": 1000, "memory_limit_mb": 128, "rule_type": "ACM", "difficulty_original": "基础练习",
        "duplicate_of": None, "difficulty_unified": proposal, "initial_problem_rating": spec.rating,
        "tags_original": [spec.topic.upper()], "tags_unified": [name], "knowledge_candidates": [name],
        "allowed_languages": ["C", "C++", "Python3"], "assets": [],
        "judge_data": {"status": "ready", "testcase_manifest_path": f"testcases/{key}/manifest.json"},
        "review_status": "pending", "collected_at": STAMP,
        "provenance": {"collector": "tools/problem_batch/starter/catalog.py", "license": "project-original",
                       "attribution_required": False, "permission_note": "大创自编练习，项目地址仅标识归属。校内发布前需人工审核。"}}
    record["content_hash"] = content_hash(record)
    return record


def build(target, prerequisites=False):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        if prerequisites:
            records = [new_record(root, code, spec, prerequisite_cases) for code, spec in PREREQUISITES.items()]
        else:
            records = [exercise(root, kind) for kind in EXERCISES] + [new_record(root, code, spec) for code, spec in CATALOG.items()]
        (root / "problems.jsonl").write_bytes("".join(json.dumps(r, ensure_ascii=False)+"\n" for r in records).encode())
        with (root / "tag_mapping.csv").open("w", encoding="utf8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(["source_platform", "source_tag", "unified_tag", "knowledge_code", "confidence"])
            for code, topic in TOPICS.items():
                writer.writerow(["xmuoj", code.upper(), topic, "demo_"+code, "1.0"])
        batch = "xmuoj-prerequisites-1.0.0" if prerequisites else BATCH
        files, _ = build_package(root, batch_id=batch, generated_at=STAMP)
        write_zip(files, target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--prerequisites", action="store_true", help="Build the five additional prerequisite exercises only")
    args = parser.parse_args()
    build(args.destination, args.prerequisites)
