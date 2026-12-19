"""Synthetic-only PostgreSQL clock markers. No application code, source or user content is logged."""
from contextlib import contextmanager
from django.db import connection, transaction
from common import settings


@contextmanager
def markers():
    assert settings.DATABASES["default"]["NAME"] == "xmuoj_disposable"
    with transaction.atomic(), connection.cursor() as cur:
        cur.execute("SHOW track_commit_timestamp")
        assert cur.fetchone()[0] == "on"
        cur.execute("""
            CREATE TABLE qa_timing (sid text NOT NULL, result int NOT NULL, stamp timestamptz DEFAULT statement_timestamp());
            CREATE FUNCTION qa_record_time() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                INSERT INTO qa_timing(sid, result) VALUES (NEW.id, NEW.result);
                RETURN NEW;
            END $$;
            CREATE TRIGGER qa_verdict_timing BEFORE UPDATE OF result ON submission FOR EACH ROW
                WHEN (OLD.result IS DISTINCT FROM NEW.result) EXECUTE FUNCTION qa_record_time();
        """)
    try:
        yield
    finally:
        with transaction.atomic(), connection.cursor() as cur:
            cur.execute("""DROP TRIGGER qa_verdict_timing ON submission;
                           DROP FUNCTION qa_record_time();
                           DROP TABLE qa_timing;""")


def intervals(ids):
    # A new submission produces one JUDGING commit and one terminal verdict. The learning event is
    # committed again by rating replay. Use the same PostgreSQL clock for the three commit times.
    with connection.cursor() as cur:
        cur.execute("""
            SELECT s.id, pg_xact_commit_timestamp(a.xmin) - s.create_time,
                   b.stamp - pg_xact_commit_timestamp(a.xmin),
                   pg_xact_commit_timestamp(b.xmin) - b.stamp,
                   pg_xact_commit_timestamp(e.xmin) - pg_xact_commit_timestamp(b.xmin),
                   pg_xact_commit_timestamp(e.xmin) - s.create_time
              FROM submission s JOIN qa_timing a ON s.id = a.sid AND a.result = 7
              JOIN qa_timing b ON s.id = b.sid AND b.result NOT IN (6,7)
              JOIN learning_submission_event e ON s.id = e.submission_id
             WHERE s.id = ANY(%s) AND e.status = 'processed' AND e.processed_revision = e.revision
        """, [list(ids)])
        rows = cur.fetchall()
    assert len(rows) == len(ids) and {row[0] for row in rows} == set(ids)
    assert all(t is not None and t.total_seconds() >= 0 for row in rows for t in row[1:])
    labels = ("submit_to_judging", "judging_to_verdict_statement", "terminal_write_to_commit", "commit_to_profile", "submit_to_profile")
    return {label: [row[n].total_seconds()*1000 for row in rows] for n, label in enumerate(labels, 1)}
