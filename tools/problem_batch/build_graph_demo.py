"""Build two original, deterministic, pending-review QDUOJ exercises for local acceptance."""
import argparse
import hashlib
import json
import tempfile
from collections import deque
from pathlib import Path

from build_qduoj_batch import build_package, content_hash, write_zip

STAMP = "2026-12-19T00:00:00Z"
EXERCISES = {
    "BFS": ("校园接驳站", "广度优先搜索", "每条双向线路乘坐一次算一站。从 1 号站出发，最少乘坐几站能到达 n 号站？",
            "输出最少站数。若无法到达，输出 -1。"),
    "DFS": ("相连的展厅", "深度优先搜索", "双向通道将一些展厅连接起来。只通过通道可以互相到达的展厅属于同一个区域。共有几个区域？",
            "输出区域总数，单独的展厅也算一个区域。"),
}
CASES = [
    (5, [(1, 2), (2, 5), (2, 3), (4, 5)]),
    (1, []), (6, []), (4, [(1, 4)]),
    (6, [(1, 2), (2, 3), (1, 3), (4, 5)]),
    (7, [(1, 2), (2, 3), (3, 4), (4, 7), (1, 5), (5, 7)]),
    (8, [(8, 7), (6, 5), (4, 3), (2, 1)]),
    (100, [(i, i + 1) for i in range(1, 100)]),
    (100, [(1, i) for i in range(2, 101)]),
    (100, [(i, j) for i in range(1, 101) for j in range(i + 1, 101)]),
]


def answer(kind, n, edges):
    graph = [[] for _ in range(n+1)]
    for a, b in edges:
        graph[a].append(b)
        graph[b].append(a)
    distance = {}
    components = 0
    for start in range(1, n+1):
        if start in distance:
            continue
        components += 1
        distance[start] = 0
        todo = deque([start])
        while todo:
            u = todo.popleft() if kind == "BFS" else todo.pop()
            for v in graph[u]:
                if v not in distance:
                    distance[v] = distance[u] + 1
                    todo.append(v)
        if kind == "BFS":
            return distance.get(n, -1)
    return components


def exercise(root, kind):
    title, topic, description, output = EXERCISES[kind]
    key = "xmuoj_" + kind
    folder = root / "testcases" / key
    folder.mkdir(parents=True)
    cases = []
    for i, (n, edges) in enumerate(CASES, 1):
        text = f"{n} {len(edges)}\n" + "".join(f"{a} {b}\n" for a, b in edges)
        expected = str(answer(kind, n, edges)) + "\n"
        if i == 1:
            samples = [{"input": text, "output": expected}]
        case = {"id": str(i), "score": None}
        for field, ext, body in [("input", "in", text), ("output", "out", expected)]:
            path = folder / f"{i}.{ext}"
            path.write_bytes(body.encode())
            case[field+"_path"] = path.relative_to(root).as_posix()
            case[field+"_sha256"] = hashlib.sha256(body.encode()).hexdigest()
        cases.append(case)
    manifest = {"schema_version": "1.0.0", "rule_type": "ACM", "spj": False, "total_score": None, "cases": cases}
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    record = {
        "schema_version": "1.0.0", "problem_key": key, "source_platform": "xmuoj", "source_id": kind,
        "source_url": "https://github.com/XMUOJ-AI/XMUOJ-AI", "title": title, "title_cn": title,
        "description_html": f"<p>{description}</p>",
        "input_description_html": "<p>第一行给出点数 n 和边数 m。点从 1 编号到 n，1 ≤ n ≤ 100。随后 m 行各给出一条边的两个端点。无自环、无重边。</p>",
        "output_description_html": f"<p>{output}</p>", "hint_html": None, "samples": samples,
        "time_limit_ms": 1000, "memory_limit_mb": 128, "rule_type": "ACM",
        "difficulty_original": "基础", "duplicate_of": None, "difficulty_unified": 2, "initial_problem_rating": 1200, "tags_original": [kind], "tags_unified": [topic],
        "knowledge_candidates": [topic], "allowed_languages": ["C", "C++", "Python3"], "assets": [],
        "judge_data": {"status": "ready", "testcase_manifest_path": f"testcases/{key}/manifest.json"},
        "review_status": "pending", "collected_at": STAMP,
        "provenance": {"collector": "build_graph_demo.py", "license": "project-demo", "attribution_required": False,
                       "permission_note": "本地验收原创样例，项目地址仅标识归属。公开使用前需人工审核。"}}
    record["content_hash"] = content_hash(record)
    return record


def build(destination):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        records = [exercise(root, kind) for kind in EXERCISES]
        (root / "problems.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False)+"\n" for r in records), encoding="utf-8", newline="\n")
        tags = "source_platform,source_tag,unified_tag,knowledge_code,confidence\n"
        tags += "".join(f"xmuoj,{k},{v[1]},demo_{k.lower()},1.0\n" for k, v in EXERCISES.items())
        (root / "tag_mapping.csv").write_bytes(tags.encode())
        files, _ = build_package(root, batch_id="xmuoj-graph-demo-1.0.1", generated_at=STAMP)
        write_zip(files, destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    build(parser.parse_args().destination)
