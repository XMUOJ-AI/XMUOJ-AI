import json
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase, override_settings
from knowledge.tests import make_user, make_point, make_problem
from utils.contract_api import ContractError
from . import vectors
from .adapters import embeddings
from .models import RagVector
from .services import ingest_document, search


def embedding(row, component=0):
    value = [0] * 512
    value[component] = 1
    return {**{k: v for k, v in row.items() if k != "text"}, "embedding": value}


@override_settings(RAG_RETRIEVAL_BACKEND="pgvector", RAG_QUERY_ENCODER="http://encoder:8080/v1/embeddings")
class VectorTests(TestCase):
    def setUp(self):
        self.admin = make_user("vector_admin")
        self.point = make_point("bfs", self.admin)
        self.problem = make_problem(self.admin)
        self.doc = self.create_doc("bfs", "按距离一层一层地向外扩展。")
        self.other = self.create_doc("dfs", "走到尽头后沿调用栈回退。", problem_id=self.problem._id)

    def create_doc(self, name, content, **bindings):
        return ingest_document(self.admin, {"title": name, "source_id": name, "source_type": "lecture", "status": "active",
                                            "metadata": {"knowledge_id": self.point.pk, **bindings}, "content": content})[0]

    def test_no_extension_or_empty_index_skips_network_and_preserves_visible_fallback(self):
        with patch("rag.vectors.post_json") as encoder:
            result = search("调用栈", self.point.pk)
            self.assertEqual([h["title"] for h in result["hits"]], ["dfs"])
            self.assertEqual(result["retrieval_version"], "postgres-fts-lexical-v1")
            self.other.access_scope = "admin"
            self.other.save()
            result = search("栈上回溯", self.point.pk)
            self.assertEqual(result["retrieval_version"], "postgres-topic-fallback-v1")
            self.assertEqual([h["title"] for h in result["hits"]], ["bfs"])
            encoder.assert_not_called()
        stream = StringIO()
        call_command("rag_vectors", "export", stdout=stream)
        self.assertEqual(json.loads(stream.getvalue()), vectors.source(self.doc.chunks.get()))
        self.assertEqual(vectors.purge(), 0)

    @override_settings(RAG_EMBEDDING_URL="https://provider.example.org/v1/embeddings", RAG_EMBEDDING_MODEL="example")
    def test_no_forwarding_of_raw_queries_to_external_encoders(self):
        with patch("rag.adapters.post_json") as remote, self.assertRaises(ContractError):
            embeddings(["私人内容"])
        remote.assert_not_called()

    def test_exact_cosine_filters_permissions_before_ranking_and_cleans_up(self):
        if not vectors.ready():
            self.skipTest("Second regression suite runs with vector extension")
        rows = [embedding(vectors.source(doc.chunks.get()), i) for i, doc in enumerate([self.doc, self.other])]
        self.assertEqual(vectors.install(rows), 2)
        self.assertEqual(vectors.install(rows), 0)
        self.assertEqual(list(vectors.changes()), [])
        response = {"version": vectors.VERSION, "embedding": rows[1]["embedding"]}
        with patch("rag.vectors.post_json", return_value=response):
            result = search("回到路口", self.point.pk)
            self.assertEqual(result["retrieval_version"], "pgvector-bge512-v1")
            self.assertEqual([h["title"] for h in result["hits"]], ["dfs", "bfs"])
            self.problem.visible = False
            self.problem.save()
            self.assertEqual([h["title"] for h in search("回到路口", self.point.pk)["hits"]], ["bfs"])
        self.assertEqual(RagVector.objects.count(), 2)
        self.assertEqual(vectors.purge(), 1)
        self.assertEqual(vectors.purge(), 0)
        with self.assertRaises(ValueError):
            vectors.install(rows)
        self.doc.title = "按层访问"
        self.doc.save()
        self.assertEqual(len(list(vectors.changes())), 1)
        self.assertEqual(vectors.purge(), 1)

    def test_bad_batch_rolls_back_and_mid_query_revocation_is_enforced(self):
        if not vectors.ready():
            self.skipTest("Second regression suite runs with vector extension")
        first, second = [embedding(row) for row in vectors.changes()]
        for corrupt in ({"version": "previous"}, {"split": "new"}, {"fingerprint": "a"*64},
                        {"embedding": [0]*512}, {"embedding": [True]+[0]*511}, {"embedding": [0.1]}, {"embedding": [float("nan")]*512}):
            with self.assertRaises(ValueError):
                vectors.install([first, dict(second, **corrupt)])
            self.assertFalse(RagVector.objects.exists())
        vectors.install([first, second])
        with patch("rag.vectors.post_json", side_effect=ContractError("DOWN", "unavailable", 503)):
            self.assertEqual(search("调用栈", self.point.pk)["retrieval_version"], "postgres-fts-lexical-v1")

        def revoke(*args, **kwargs):
            self.doc.access_scope = "teacher"
            self.doc.save()
            self.other.status = "disabled"
            self.other.save()
            return {"version": vectors.VERSION, "embedding": first["embedding"]}

        with patch("rag.vectors.post_json", side_effect=revoke):
            self.assertFalse(search("调用栈", self.point.pk)["hits"])
        self.assertEqual(vectors.purge(), 2)
