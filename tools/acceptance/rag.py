"""Compare the production retrieval adapters in a disposable Docker network."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import math
import os
from pathlib import Path
from statistics import mean, median
import sys
from time import monotonic, sleep

import django

if os.getenv("XMUOJ_ACCEPTANCE") != "rag" or not __debug__:
    raise SystemExit("Use tools/acceptance/run.sh rag")
os.environ.update(DJANGO_SETTINGS_MODULE="oj.settings", RAG_RETRIEVAL_BACKEND="milvus",
                  RAG_EMBEDDING_MODEL="bge-small-zh-v1.5", RAG_EMBEDDING_VERSION="q8-test",
                  RAG_EMBEDDING_URL="http://encoder:8080/v1/embeddings", RAG_MILVUS_URL="http://milvus:19530",
                  RAG_MILVUS_COLLECTION="graph_acceptance")
django.setup()

from django.conf import settings
from django.db import connections
from account.models import User
from knowledge.models import KnowledgePoint
from rag.adapters import MilvusAdapter, embeddings
from rag.models import RagDocument
from rag.services import ingest_document, index_document, search
from utils.contract_api import ContractError

assert settings.DATABASES["default"]["NAME"] == "xmuoj_disposable"
assert User.objects.count() == 1 and not RagDocument.objects.exists() and not KnowledgePoint.objects.exists()
author = User.objects.get(username="smoke_root")
point = KnowledgePoint.objects.create(code="graph_lab", name="图论", normalized_name="图论", category="graph",
                                      level=3, status="active", created_by=author)
corpus = Path("/tmp/graph.json").read_bytes()
rows = json.loads(corpus)
stat = {"corpus_sha256": sha256(corpus).hexdigest(), "documents": len(rows)}
queries = [(row[col], row[0]) for col in (2, 3) for row in rows]
documents = []
for i, (title, body, *_) in enumerate(rows):
    doc, created = ingest_document(author, {"title": title, "content": title + "。" + body, "source_type": "lecture",
                                            "source_id": "graph-" + str(i), "status": "active",
                                            "metadata": {"knowledge_id": point.pk}})
    assert created and doc.chunks.count() == 1
    documents.append(doc)


def measure(work, workers):
    def once(pair):
        query, title = pair
        start = monotonic()
        result = work(query)
        duration = 1000 * (monotonic() - start)
        names = [hit["title"] for hit in result["hits"]]
        assert len(names) <= 5 and len(names) == len(set(names))
        return duration, names.index(title) + 1 if title in names else None

    def group(batch):
        try:
            return [once(pair) for pair in batch]
        finally:
            connections.close_all()

    start = monotonic()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        chunks = list(pool.map(group, [queries[j::workers] * 3 for j in range(workers)]))
    elapsed = monotonic() - start
    assert len(queries) % workers == 0
    measured = [record for cross in zip(*chunks) for record in cross]
    times = sorted(t for t, _ in measured)
    ranks = [r for _, r in measured]
    assert len(ranks) == 3 * len(queries)
    result = {"requests": len(times), "workers": workers, "p50_ms": round(median(times), 2),
              "p95_ms": round(times[math.ceil(.95 * len(times)) - 1], 2),
              "qps": round(len(times) / elapsed, 2)}
    for i, name in enumerate(("literal", "paraphrase")):
        sample = ranks[i * len(rows):(i + 1) * len(rows)]
        result[name] = {"n": len(sample), "hit1": sample.count(1),
                        "hit3": sum(bool(r and r <= 3) for r in sample),
                        "mrr_at_5": round(mean(1 / r if r else 0 for r in sample), 4), "ranks": sample}
    result["identical_repeats"] = ranks == ranks[:len(queries)] * 3
    return result


def exact_ranks(prefix):
    # Control for provider variation by taking the same HTTP embeddings and
    # comparing all pairs, without any call to the vector database.
    titles = [row[0] for row in rows]
    vectors = embeddings([doc.chunks.get().content for doc in documents])
    questions = embeddings([prefix + query for query, _ in queries])

    def dot(a, b):
        return math.fsum(x * y for x, y in zip(a, b, strict=True))

    results = []
    for q, (_, expected) in zip(questions, queries, strict=True):
        scores = [dot(q, v) / math.sqrt(dot(q, q) * dot(v, v)) for v in vectors]
        ranked = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)
        results.append(ranked.index(titles.index(expected)) + 1)
    return {"literal": results[:len(rows)], "paraphrase": results[len(rows):],
            "document_vectors_sha256": sha256(json.dumps(vectors).encode()).hexdigest()}


def run():
    os.environ["RAG_RETRIEVAL_BACKEND"] = "postgres"
    stat["postgres"] = [measure(lambda q: search(q, point.pk), n) for n in (1, 4)]
    os.environ["RAG_RETRIEVAL_BACKEND"] = "milvus"
    start = monotonic()
    for i, doc in enumerate(documents):
        assert index_document(doc.pk, create_collection=i == 0) == 1
    stat["index_seconds"] = round(monotonic() - start, 3)
    assert index_document(documents[0].pk, create_collection=True) == 1
    adapter = MilvusAdapter()
    vector = embeddings([queries[0][0]])[0]
    assert len(vector) == 512
    for _ in range(80):
        ids = [row["id"] for row in adapter.search(vector, point.pk)]
        if len(ids) == len(rows) == len(set(ids)):
            break
        sleep(.25)
    else:
        raise RuntimeError("Index incomplete after repeated upsert")
    stat["indexed"] = len(ids)
    stat["milvus"] = [measure(lambda q: search(q, point.pk), n) for n in (1, 4)]
    prefix = "为这个句子生成表示以用于检索相关文章："
    stat["milvus_prefixed"] = [measure(lambda q: search(prefix + q, point.pk), n) for n in (1, 4)]
    for key, hint in (("milvus", ""), ("milvus_prefixed", prefix)):
        reference = exact_ranks(hint)
        for label in ("literal", "paraphrase"):
            expected = [rank if rank <= 5 else None for rank in reference[label]]
            assert all(sample[label]["ranks"] == expected for sample in stat[key]), (key, label, expected)
        stat[key + "_exact"] = reference
    query = rows[0][0] + "。" + rows[0][1]
    title = rows[0][0]
    assert search(query, point.pk)["hits"][0]["title"] == title
    doc = documents[0]
    doc.access_scope = "teacher"
    doc.save(update_fields=["access_scope"])
    assert title not in {item["title"] for item in search(query, point.pk)["hits"]}
    doc.access_scope, doc.status = "student", "disabled"
    doc.save(update_fields=["access_scope", "status"])
    assert title not in {item["title"] for item in search(query, point.pk)["hits"]}
    assert index_document(doc.pk) == 0
    for _ in range(80):
        ids = {row["id"] for row in adapter.search(vector, point.pk)}
        if str(doc.chunks.get().pk) not in ids:
            break
        sleep(.25)
    assert len(ids) == len(rows) - 1 and str(doc.chunks.get().pk) not in ids
    stat.update(teacher_hidden=True, disabled_hidden=True, indexed_after_delete=len(ids))
    print(json.dumps(stat, indent=2))


try:
    run()
except ContractError as exc:
    print(exc.code, exc.message, file=sys.stderr)
    raise
