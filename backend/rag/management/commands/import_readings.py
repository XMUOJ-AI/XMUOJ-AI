"""Publish a small, instructor-reviewed set of original notes, resolved by public topic code."""
import json
from pathlib import Path
import re

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.html import strip_tags

from account.models import User
from knowledge.models import KnowledgePoint
from knowledge.services import knowledge_write
from rag.models import RagDocument
from rag.services import ingest_document
from utils.contract_api import ContractError


class Command(BaseCommand):
    help = "Validate student readings. --commit publishes only new, approved notes and never changes existing sources."

    def add_arguments(self, parser):
        parser.add_argument("file")
        parser.add_argument("--actor", type=int, required=True, help="Active super administrator ID")
        parser.add_argument("--commit", action="store_true", help="Publish all new notes for students after review")

    def handle(self, *args, **options):
        try:
            path = Path(options["file"])
            if not path.is_file() or path.stat().st_size > 1024 * 1024:
                raise CommandError("请提供不超过 1 MiB 的复习资料文件")
            rows = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            raise CommandError("无法读取复习资料 JSON") from None
        if not isinstance(rows, list) or not 1 <= len(rows) <= 100:
            raise CommandError("请一次提供 1 至 100 条复习资料")
        try:
            result = self.publish(rows, options["actor"], options["commit"])
        except ContractError as exc:
            raise CommandError(f"{exc.code} {exc.message}") from None
        self.stdout.write(json.dumps(result))

    @knowledge_write()
    def publish(self, rows, actor_id, commit):
        actor = User.objects.select_for_update().filter(pk=actor_id, is_disabled=False).first()
        if not actor or not actor.is_super_admin():
            raise CommandError("仅有效超级管理员能发布复习资料")
        seen = set()
        created = 0
        for i, row in enumerate(rows, 1):
            if (not isinstance(row, dict) or set(row) != {"id", "knowledge_code", "title", "content"}
                    or not all(isinstance(x, str) and x == x.strip() and x and strip_tags(x) == x for x in row.values())
                    or not re.fullmatch(r"[a-z][a-z0-9_-]{0,79}", row["id"]) or row["id"] in seen
                    or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", row["knowledge_code"])):
                raise CommandError(f"第 {i} 条资料的字段或编号无效，请核对格式和重复编号")
            seen.add(row["id"])
            point = KnowledgePoint.objects.filter(code=row["knowledge_code"], status="active").first()
            if not point:
                raise CommandError(f"第 {i} 条资料缺少启用的知识点")
            source = {"source_type": "lecture", "source_id": "reading-" + row["id"]}
            metadata = {"knowledge_id": point.pk}
            old = list(RagDocument.objects.select_for_update().filter(**source)[:2])
            if old:
                doc = old[0]
                # No upsert here. An edited, re-bound or withdrawn document must go through review again.
                if (len(old) != 1 or doc.status != "active" or doc.access_scope != "student" or doc.source_url
                        or doc.metadata != metadata or doc.title != row["title"] or doc.content != row["content"]):
                    raise CommandError(f"第 {i} 条资料的内容、绑定或权限有变动，已停止导入，请重新审核")
                continue
            ingest_document(actor, {**source, "title": row["title"], "content": row["content"], "metadata": metadata,
                                    "status": "active", "access_scope": "student"})
            created += 1
        if not commit:
            transaction.set_rollback(True)
        return {"commit": commit, "new": created, "unchanged": len(rows)-created}
