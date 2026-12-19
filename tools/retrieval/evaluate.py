"""Offline retrieval microbenchmark. No user data, credentials, or network calls."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import platform
from pathlib import Path
import statistics
from time import perf_counter, process_time

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

FILES = {"model_quantized.onnx": "15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc",
         "tokenizer.json": "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26"}
PREFIX = "为这个句子生成表示以用于检索相关文章："


def grams(text):
    return set(zip(text, text[1:]))


def unit(vector):
    return vector / max(float(np.linalg.norm(vector)), 1e-12)


def quality(search, cases):
    ranks = []
    for query, expected in cases:
        scores = search(query)
        ranked = [int(i) for i in np.argsort(-scores, kind="stable") if scores[i] > 0]
        ranks.append(ranked.index(expected) + 1 if expected in ranked else None)
    return {"n": len(ranks), "hit1": ranks.count(1), "hit3": sum(1 for r in ranks if r and r <= 3),
            "mrr": round(statistics.mean(1/r if r else 0 for r in ranks), 4), "ranks": ranks}


def perf(search, queries, workers):
    def run(query):
        start = perf_counter()
        search(query)
        return 1000 * (perf_counter() - start)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        start = perf_counter()
        cpu_start = process_time()
        times = list(pool.map(run, queries * 4))
        wall = perf_counter() - start
        cpu = process_time() - cpu_start
    return {"workers": workers, "requests": len(times), "p50_ms": round(statistics.median(times), 4),
            "cpu_ms_per_query": round(1000 * cpu / len(times), 4),
            "p95_ms": round(float(np.percentile(times, 95)), 4), "queries_per_second": round(len(times) / wall, 2)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model_dir", type=Path)
    args = parser.parse_args()
    for name, digest in FILES.items():
        if sha256((args.model_dir / name).read_bytes()).hexdigest() != digest:
            raise ValueError("Unexpected model artifact: " + name)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(args.model_dir / "model_quantized.onnx"), options, providers=["CPUExecutionProvider"])
    tokenizer = Tokenizer.from_file(str(args.model_dir / "tokenizer.json"))

    def encode(text):
        ids = np.asarray([tokenizer.encode(text).ids], dtype=np.int64)
        inputs = {"input_ids": ids, "attention_mask": np.ones_like(ids), "token_type_ids": np.zeros_like(ids)}
        return session.run(["last_hidden_state"], inputs)[0][0, 0]

    corpus = Path(__file__).with_name("graph.json").read_bytes()
    rows = json.loads(corpus)
    passages = [title + "。" + body for title, body, *_ in rows]
    vectors = [encode(text) for text in passages]
    tokens = [grams(text) for text in passages]

    def lexical(query):
        keys = grams(query)
        return np.asarray([len(keys & doc) / len(keys | doc) for doc in tokens])

    def dense(dim):
        index = np.stack([unit(v[:dim]) for v in vectors])
        return lambda query: index @ unit(encode(PREFIX + query)[:dim])

    results = {"machine": platform.machine(), "corpus_sha256": sha256(corpus).hexdigest(), "documents": len(rows),
               "model_files": FILES, "benchmarks": {}}
    queries = [r[i] for i in (2, 3) for r in rows]
    for name, search in [("bigram_jaccard", lexical), ("prefix128", dense(128)), ("full512", dense(512))]:
        result = {kind: quality(search, [(r[i], j) for j, r in enumerate(rows)]) for kind, i in [("literal", 2), ("paraphrase", 3)]}
        result["timings"] = [perf(search, queries, workers) for workers in (1, 4)]
        results["benchmarks"][name] = result
    if platform.system() in ("Darwin", "Linux"):
        import resource
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        results["process_peak_rss_mib"] = round(rss / (1024 if platform.system() == "Linux" else 1024 ** 2), 2)
    results["float32_bytes_per_vector"] = {"prefix128": 128 * 4, "full512": 512 * 4}
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
