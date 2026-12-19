from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from account.models import AdminType
from knowledge.tests import make_point, make_user
from learning.review import reading
from .models import RagDocument


class ReadingImportTests(TestCase):
    def setUp(self):
        self.admin = make_user("review_admin")
        self.point = make_point("queue", self.admin)
        self.note = {"id": "order", "knowledge_code": "queue", "title": "进入与离开", "content": "三人先后排队，谁最先离开？"}

    def load(self, *notes, commit=True, actor=None):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "notes.json"
            path.write_text(json.dumps(notes), encoding="utf-8")
            stream = StringIO()
            call_command("import_readings", str(path), actor=(actor or self.admin).pk, commit=commit, stdout=stream)
            return json.loads(stream.getvalue())

    def test_preview_and_import_are_atomic_and_cannot_republish(self):
        self.assertEqual(self.load(self.note, commit=False)["new"], 1)
        self.assertFalse(RagDocument.objects.exists())
        self.assertEqual(self.load(self.note)["new"], 1)
        self.assertEqual(reading(self.point.pk)["excerpt"], self.note["content"])
        self.assertEqual(self.load(self.note)["unchanged"], 1)
        for change in ({"content": "这个内容没有经过审核。"}, {"title": "更换标题"}):
            with self.assertRaises(CommandError):
                self.load(dict(self.note, **change))
        RagDocument.objects.update(status="disabled")
        with self.assertRaises(CommandError):
            self.load(dict(self.note, id="new"), self.note)
        self.assertEqual(RagDocument.objects.count(), 1)
        self.assertIsNone(reading(self.point.pk))

    def test_reject_wrong_actor_inactive_point_duplicate_and_code(self):
        with self.assertRaises(CommandError):
            self.load(self.note, actor=make_user("reader", AdminType.REGULAR_USER))
        make_point("removed", self.admin, status="draft")
        for change in ({}, {"id": "x", "knowledge_code": "removed"}, {"id": "x", "content": "print('answer')"},
                       {"id": "x", "status": "active"}):
            with self.assertRaises(CommandError):
                self.load(self.note, dict(self.note, **change))
        self.assertFalse(RagDocument.objects.exists())
