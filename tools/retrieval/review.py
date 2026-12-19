"""Build an offline blind review or re-score previously collected retrieval results."""
import argparse
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent
FLAG = "?"
PLACEHOLDER = "__BLIND_ITEMS__"


def dataset(graph, labels):
    corpus = json.loads(graph)
    extras = {title: (k, p, q) for title, k, p, q in json.loads(labels)}
    articles, queries = {}, {}
    for title, content, keyword, rewrite in corpus:
        literal, a, b = extras[title]
        articles[title] = content
        for question in (literal, keyword):
            queries[question] = "keyword"
        for question in (rewrite, a, b):
            queries[question] = "paraphrase"
    if len(corpus) != 12 or set(articles) != set(extras) or len(queries) != 60 or FLAG in articles:
        raise ValueError("Expected twelve articles and sixty unique questions")
    return {"corpus_sha256": sha256(graph).hexdigest(), "labels_sha256": sha256(labels).hexdigest()}, articles, queries


def form(template, graph, labels):
    version, articles, queries = dataset(graph, labels)
    # Shuffle the questions independently of their intended article. No answer key or search rank in the HTML.
    items = {"version": version, "articles": dict(sorted(articles.items())),
             "questions": sorted(queries, key=lambda q: sha256(q.encode()).digest())}
    html = template.decode("utf-8")
    if html.count(PLACEHOLDER) != 1:
        raise ValueError("Missing review template placeholder")
    return html.replace(PLACEHOLDER, json.dumps(items, ensure_ascii=False).replace("<", "\\u003c"))


def score(graph, labels, saved, report):
    version, articles, queries = dataset(graph, labels)
    if saved.get("version") != version or any(report.get(k) != v for k, v in version.items()):
        raise ValueError("复核文件、讲义或检索报告的版本不同")
    answers = saved.get("answers", {})
    if (not isinstance(answers, dict) or set(answers) != set(queries)
            or not all(isinstance(title, str) and (title in articles or title == FLAG) for title in answers.values())):
        raise ValueError("请先处理全部 60 条，可将没有合适材料的问题标为存疑")
    rankings = report.get("top_three", {})
    if set(rankings) != {"postgres", "pgvector"}:
        raise ValueError("报告中缺少两种检索方式的前三条结果")
    output = {"review_sha256": sha256(json.dumps(answers, sort_keys=True).encode()).hexdigest(),
              "flagged": [q for q, title in answers.items() if title == FLAG], "results": {}}
    for mode, hits in rankings.items():
        if not isinstance(hits, dict) or set(hits) != set(queries) or any(
                not isinstance(titles, list) or len(titles) > 3 or not all(isinstance(t, str) and t in articles for t in titles)
                for titles in hits.values()):
            raise ValueError("检索记录不完整或包含未授权的讲义")
        output["results"][mode] = summary = {}
        for group in ("keyword", "paraphrase", "all"):
            cases = [q for q, kind in queries.items() if group in (kind, "all")]
            misses = [q for q in cases if answers[q] not in hits[q]]
            summary[group] = {"count": len(cases), "top1": sum(answers[q] in hits[q][:1] for q in cases),
                              "top3": len(cases)-len(misses), "top3_fraction": round(1-len(misses)/len(cases), 4)}
            if group == "all":
                summary[group]["misses"] = misses
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("form").add_argument("output", type=Path)
    check = sub.add_parser("score")
    check.add_argument("answers", type=Path)
    check.add_argument("report", nargs="?", type=Path, default=ROOT.parents[1]/"docs/reviews/phase2/retrieval.json")
    args = parser.parse_args()
    graph, labels = (ROOT/"graph.json").read_bytes(), (ROOT/"graph-labels.json").read_bytes()
    if args.action == "form":
        document = form((ROOT/"review.html").read_bytes(), graph, labels)
        with args.output.open("x", encoding="utf-8") as handle:
            handle.write(document)
    else:
        result = score(graph, labels, json.loads(args.answers.read_bytes()), json.loads(args.report.read_bytes()))
        print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
