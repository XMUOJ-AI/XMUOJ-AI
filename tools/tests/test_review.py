import json
import re
import unittest

from tools.retrieval.review import ROOT, dataset, form, score


class BlindReviewTests(unittest.TestCase):
    def setUp(self):
        self.data = (ROOT/"graph.json").read_bytes(), (ROOT/"graph-labels.json").read_bytes()
        version, titles, self.queries = dataset(*self.data)
        self.title = next(iter(titles))
        self.question = next(iter(self.queries))
        self.review = {"version": version, "answers": dict.fromkeys(self.queries, self.title)}
        self.report = {**version, "top_three": {mode: {q: [self.title] for q in self.queries} for mode in ("postgres", "pgvector")}}

    def test_html_has_unlabelled_questions_and_no_rankings(self):
        html = form((ROOT/"review.html").read_bytes(), *self.data)
        payload = json.loads(re.search('<script id="dataset" type="application/json">(.*?)</script>', html).group(1))
        self.assertEqual(set(payload), {"version", "articles", "questions"})
        self.assertEqual(set(payload["questions"]), set(self.queries))
        self.assertNotEqual(payload["questions"], list(self.queries))
        self.assertEqual(len(payload["articles"]), 12)

    def test_flagged_questions_stay_in_denominator_and_empty_hits_miss(self):
        self.review["answers"][self.question] = "?"
        another = next(q for q, group in self.queries.items() if group == "paraphrase")
        self.report["top_three"]["postgres"][another] = []
        result = score(*self.data, self.review, self.report)
        self.assertEqual(result["flagged"], [self.question])
        self.assertEqual(result["results"]["pgvector"]["all"]["count"], 60)
        self.assertEqual(result["results"]["pgvector"]["all"]["top3"], 59)
        self.assertEqual(result["results"]["postgres"]["all"]["top3"], 58)
        self.assertEqual(result["results"]["postgres"]["paraphrase"]["top3"], 35)

    def test_incomplete_mixed_or_unrecognized_files_are_refused(self):
        with self.assertRaises(ValueError):
            score(*self.data, {**self.review, "answers": {}}, self.report)
        with self.assertRaises(ValueError):
            score(*self.data, self.review, {**self.report, "corpus_sha256": "older"})
        self.report["top_three"]["pgvector"][self.question] = ["unknown"]
        with self.assertRaises(ValueError):
            score(*self.data, self.review, self.report)
