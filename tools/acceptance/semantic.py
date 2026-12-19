"""Use a disposable DB and the deployed CPU query service. No generation model is needed."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import sys
import time

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "oj.settings")
django.setup()
from django.conf import settings
from django.db import connections
from account.models import User
from agent_service.models import ProviderAttempt
from knowledge.models import KnowledgePoint
from rag.models import RagDocument, RagVector
from rag.services import ingest_document, search
from rag import vectors

if not __debug__ or settings.DATABASES["default"]["NAME"] != "xmuoj_disposable":
    raise SystemExit("Synthetic acceptance only")

author = User.objects.get(username="smoke_root")
base = Path("/tmp")
data = (base / "graph.json").read_bytes()
extra = (base / "graph-labels.json").read_bytes()
rows = json.loads(data)
labels = {title: (keyword, a, b) for title, keyword, a, b in json.loads(extra)}
cases = []
for title, body, literal, rewrite in rows:
    keyword, a, b = labels[title]
    assert keyword in body
    cases.extend(("keyword", q, title) for q in (literal, keyword))
    cases.extend(("paraphrase", q, title) for q in (rewrite, a, b))
assert len({q for _, q, _ in cases}) == 60


def seed():
    point, _ = KnowledgePoint.objects.get_or_create(code="graph_lab", defaults={
        "name": "图论检索验收", "normalized_name": "图论检索验收", "category": "graph", "level": 3, "status": "active", "created_by": author})
    for i, (title, body, *_) in enumerate(rows):
        ingest_document(author, {"title": title, "content": body, "source_type": "lecture", "source_id": "qa-graph-" + str(i),
                                 "status": "active", "metadata": {"knowledge_id": point.pk}})
    # The sentinel is indexed while public, then revoked inside the query test.
    ingest_document(author, {"title": "权限哨兵", "content": "撤权校验，按距离递增并及时入队标记。", "source_type": "lecture",
                             "source_id": "qa-graph-guard", "status": "active", "metadata": {"knowledge_id": point.pk}})
    print("12 articles and 1 revocation sentinel ready")


def percentile(times, fraction):
    return round(sorted(times)[math.ceil(fraction * len(times)) - 1], 2)


def measure(point, mode, workers):
    os.environ["RAG_RETRIEVAL_BACKEND"] = mode

    def run(case):
        kind, query, expected = case
        start = time.perf_counter()
        result = search(query, point.pk)
        elapsed = 1000*(time.perf_counter()-start)
        titles = [hit["title"] for hit in result["hits"]]
        assert all(title in labels for title in titles), "unexpected or unauthorized result"
        if mode == "pgvector":
            assert result["retrieval_version"] == "pgvector-bge512-v1"
        return kind, titles.index(expected)+1 if expected in titles else 0, elapsed, titles[:3]

    def worker(batch):
        try:
            return [run(case) for case in batch]
        finally:
            connections.close_all()

    run(cases[0])
    batches = [cases[i::workers] for i in range(workers)]
    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        parts = list(pool.map(worker, batches))
    duration = time.perf_counter()-start
    results = [parts[i % workers][i // workers] for i in range(len(cases))]
    timings = [ms for _, _, ms, _ in results]
    record = {"backend": mode, "workers": workers, "n": len(results), "p50_ms": percentile(timings, .5),
              "p95_ms": percentile(timings, .95), "max_ms": round(max(timings), 2), "qps": round(len(results)/duration, 2)}
    for kind in ("keyword", "paraphrase", "all"):
        ranks = [rank for label, rank, _, _ in results if kind in (label, "all")]
        record[kind] = {"count": len(ranks), "top1": ranks.count(1), "top3": sum(1 <= rank <= 3 for rank in ranks)}
        if kind != "all":
            record[kind]["ranks_in_label_order"] = ranks
    return record, {case[1]: result[3] for case, result in zip(cases, results)}


def evaluate():
    point = KnowledgePoint.objects.get(code="graph_lab")
    before = ProviderAttempt.objects.count()
    guard = RagDocument.objects.get(source_id="qa-graph-guard")
    assert RagVector.objects.filter(chunk__document=guard).exists()
    guard.access_scope = "teacher"
    guard.save()
    results = []
    top_three = {}
    for mode in ("postgres", "pgvector"):
        for workers in (1, 4):
            record, returned = measure(point, mode, workers)
            results.append(record)
            assert top_three.setdefault(mode, returned) == returned, "unexpected difference between serial and parallel rankings"
    assert ProviderAttempt.objects.count() == before
    assert not search("撤权校验", point.pk)["hits"] or all(h["title"] in labels for h in search("撤权校验", point.pk)["hits"])
    vectors.purge()
    assert not RagVector.objects.filter(chunk__document=guard).exists()
    print(json.dumps({"corpus_sha256": sha256(data).hexdigest(), "labels_sha256": sha256(extra).hexdigest(),
                      "generated_calls": 0, "unauthorized_hits": 0, "documents": 12, "version": vectors.VERSION,
                      "measurements": results, "top_three": top_three}, indent=2, ensure_ascii=False))


{"seed": seed, "evaluate": evaluate}[sys.argv[1]]()
