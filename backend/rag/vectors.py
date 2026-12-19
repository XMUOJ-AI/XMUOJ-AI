"""Exact cosine over the currently eligible SQL subset. No document encoding in web workers."""
import hashlib
import json
import math
from uuid import UUID

from django.db import connection, transaction
from django.db.models import F, FloatField, CharField, Func
from django.db.models.expressions import RawSQL
from utils.contract_api import ContractError, transaction_lock
from .adapters import config, local_encoder, post_json, unavailable
from .models import RagVector
from .safety import unsafe_content
from .services import visible_chunks

MODEL = "bge-small-zh-v1.5"
VERSION = "bge-zh-v1.5-int8-15b717c3-48cea5d4-cls512"
SPLIT = "chunk1200-step1000-window360-stride300-v1"


def ready(install=False):
    if connection.vendor != "postgresql":
        return False
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_extension WHERE extname='vector'")
        if not cursor.fetchone():
            return False
        if install:
            cursor.execute("ALTER TABLE rag_vector ADD COLUMN IF NOT EXISTS embedding vector(512)")
        cursor.execute("SELECT 1 FROM pg_attribute WHERE attrelid='rag_vector'::regclass AND attname='embedding' AND NOT attisdropped")
        return bool(cursor.fetchone())


def permitted():
    return visible_chunks().filter(document__metadata__has_any_keys=["knowledge_id", "problem_id"])


def current(candidates):
    title_digest = Func(F("chunk__document__title"), template="encode(sha256(convert_to(%(expressions)s, 'UTF8')), 'hex')", output_field=CharField())
    return RagVector.objects.filter(chunk_id__in=candidates.order_by().values("pk"), model_version=VERSION, split_version=SPLIT,
                                    content_hash=F("chunk__content_hash"), title_hash=title_digest)


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def source(chunk):
    text = chunk.document.title + "。" + chunk.content
    return {"id": str(chunk.pk), "version": VERSION, "split": SPLIT, "fingerprint": sha("\n".join((VERSION, SPLIT, text))), "text": text}


def changes():
    valid = permitted()
    for chunk in valid.exclude(pk__in=current(valid).values("chunk_id")).order_by("id").iterator(chunk_size=128):
        if not unsafe_content((chunk.content, chunk.document.title, chunk.document.metadata)):
            yield source(chunk)


def checked_vector(value):
    if (not isinstance(value, list) or len(value) != 512 or any(type(x) not in (int, float) or abs(x) > 1.0001 or not math.isfinite(x) for x in value)
            or not math.isclose(math.fsum(x*x for x in value), 1, abs_tol=.001)):
        raise ValueError("Invalid normalized embedding")
    return json.dumps(value, allow_nan=False, separators=(",", ":"))


@transaction.atomic
def install(rows):
    transaction_lock("rag-vector", "sync")
    if not ready():
        raise ValueError("No vector column")
    changed = 0
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"id", "version", "split", "fingerprint", "embedding"}:
            raise ValueError()
        chunk = permitted().select_for_update(of=("self", "document")).filter(pk=UUID(row["id"])).first()
        if not chunk or unsafe_content((chunk.content, chunk.document.title, chunk.document.metadata)):
            raise ValueError()
        expected = source(chunk)
        if any(row[key] != expected[key] for key in ("id", "version", "split", "fingerprint")):
            raise ValueError()
        vector = checked_vector(row["embedding"])
        # The same manifest is replayable. A prior or mismatched vector cannot overwrite a current projection.
        with connection.cursor() as cursor:
            cursor.execute("""
                INSERT INTO rag_vector(chunk_id, model_version, split_version, content_hash, title_hash, fingerprint, embedding)
                VALUES (%s, %s, %s, %s, %s, %s, %s::vector) ON CONFLICT (chunk_id) DO UPDATE SET
                    model_version=EXCLUDED.model_version, split_version=EXCLUDED.split_version,
                    content_hash=EXCLUDED.content_hash, title_hash=EXCLUDED.title_hash,
                    fingerprint=EXCLUDED.fingerprint, embedding=EXCLUDED.embedding
                WHERE rag_vector.fingerprint <> EXCLUDED.fingerprint OR rag_vector.embedding IS NULL
            """, [chunk.pk, VERSION, SPLIT, chunk.content_hash, sha(chunk.document.title), row["fingerprint"], vector])
            changed += cursor.rowcount
    return changed


@transaction.atomic
def purge(limit=500):
    transaction_lock("rag-vector", "sync")
    stale = RagVector.objects.exclude(chunk_id__in=current(permitted()).values("chunk_id"))
    ids = list(stale.order_by("chunk_id").values_list("chunk_id", flat=True)[:limit])
    return stale.filter(chunk_id__in=ids).delete()[0]


def query_vector(query, timeout):
    url = local_encoder(config("RAG_QUERY_ENCODER"))
    response = post_json(url, {"model": MODEL, "version": VERSION, "input": query}, timeout=min(timeout, 1.5), attempts=1)
    if response.get("version") != VERSION:
        raise unavailable()
    return checked_vector(response.get("embedding"))


def ranked(query, candidates, timeout):
    try:
        if not 2 <= len(query) <= 500 or not ready():
            return []
        vectors = current(candidates)
        if not vectors.exists():
            return []
        vector = query_vector(query, timeout())
        distance = RawSQL("rag_vector.embedding <=> %s::vector", [vector], output_field=FloatField())
        # Evaluate with the original SQL permissions after the network request, never on an unrestricted top-k.
        matches = (vectors.annotate(distance=distance).order_by("distance", "chunk_id")
                   .select_related("chunk__document")[:5])
        return [(row.chunk, max(0.0, min(1.0, 1 - row.distance))) for row in matches if row.distance is not None]
    except (ContractError, ValueError, TypeError, OverflowError):
        return []
