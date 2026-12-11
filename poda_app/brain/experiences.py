"""Transactional experience lineage in the existing PODA database.

Message bodies remain in messages while live; only compaction transfers them
into the experience archive. Deleted events retain content-free sequence slots.
No tool permissions, executable instructions or external transport live here.
"""
from __future__ import annotations

from datetime import datetime, timezone

SCHEMA_VERSION = 'single-brain-experiences-v1'

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS brain_events (
        id TEXT PRIMARY KEY, stream_id TEXT NOT NULL, sequence_no INTEGER NOT NULL CHECK(sequence_no > 0),
        previous_event_id TEXT REFERENCES brain_events(id), occurred_at TEXT NOT NULL,
        recorded_at TEXT NOT NULL, role TEXT NOT NULL, provenance TEXT,
        completion_state TEXT NOT NULL CHECK(completion_state IN ('unknown','complete','partial')),
        state TEXT NOT NULL DEFAULT 'live' CHECK(state IN ('live','archived','deleted')),
        archived_content TEXT, redacted INTEGER NOT NULL DEFAULT 0 CHECK(redacted IN (0,1)),
        UNIQUE(stream_id,sequence_no),
        CHECK((state='archived' AND archived_content IS NOT NULL) OR
              (state!='archived' AND archived_content IS NULL)))""",
    "CREATE INDEX IF NOT EXISTS brain_event_time ON brain_events(occurred_at)",
    "CREATE INDEX IF NOT EXISTS brain_event_previous ON brain_events(previous_event_id)",
    """CREATE TRIGGER IF NOT EXISTS brain_message_insert AFTER INSERT ON messages BEGIN
        INSERT INTO brain_events(id,stream_id,sequence_no,previous_event_id,occurred_at,recorded_at,role,provenance,completion_state)
        SELECT NEW.id, COALESCE('session:' || NULLIF(NEW.session_id,''),'orphan:' || NEW.id),
               COALESCE((SELECT sequence_no+1 FROM brain_events WHERE stream_id=COALESCE('session:' || NULLIF(NEW.session_id,''),'orphan:' || NEW.id) ORDER BY sequence_no DESC LIMIT 1),1),
               (SELECT id FROM brain_events WHERE stream_id=COALESCE('session:' || NULLIF(NEW.session_id,''),'orphan:' || NEW.id) ORDER BY sequence_no DESC LIMIT 1),
               NEW.created_at, strftime('%Y-%m-%dT%H:%M:%fZ','now'), NEW.role, NEW.provenance,
               CASE WHEN NEW.role='user' THEN 'complete' WHEN json_valid(NEW.metadata_json) THEN
                    CASE json_extract(NEW.metadata_json,'$.completed') WHEN 0 THEN 'partial' WHEN 1 THEN 'complete' ELSE 'unknown' END
                    ELSE 'unknown' END;
    END""",
    """CREATE TRIGGER IF NOT EXISTS brain_message_delete AFTER DELETE ON messages BEGIN
        UPDATE brain_events SET state='deleted',archived_content=NULL,redacted=0,provenance=NULL
        WHERE id=OLD.id AND state='live';
    END""",
    """CREATE TRIGGER IF NOT EXISTS brain_message_metadata AFTER UPDATE OF provenance,metadata_json ON messages BEGIN
        UPDATE brain_events SET provenance=NEW.provenance, completion_state=
          CASE WHEN NEW.role='user' THEN 'complete' WHEN json_valid(NEW.metadata_json) THEN
               CASE json_extract(NEW.metadata_json,'$.completed') WHEN 0 THEN 'partial' WHEN 1 THEN 'complete' ELSE 'unknown' END
               ELSE 'unknown' END WHERE id=NEW.id AND state='live';
    END""",
)


def install(conn) -> bool:
    """Additive migration; caller controls the transaction. Never infer missing history."""
    for statement in SCHEMA:
        conn.execute(statement)
    if conn.execute('SELECT 1 FROM schema_migrations WHERE version=?', (SCHEMA_VERSION,)).fetchone():
        return False
    if conn.execute("SELECT 1 FROM brain_events LIMIT 1").fetchone():
        raise RuntimeError("Experience migration is missing its version marker; refusing to guess sequence")
    # Original SQLite insertion order is evidence of sequence, unlike timestamp ties.
    # Orphan rows are isolated rather than linked across unknown conversations.
    conn.execute("""INSERT INTO brain_events(id,stream_id,sequence_no,previous_event_id,occurred_at,recorded_at,role,provenance,completion_state)
        SELECT id,stream_id,ROW_NUMBER() OVER (PARTITION BY stream_id ORDER BY original_order),
               LAG(id) OVER (PARTITION BY stream_id ORDER BY original_order), created_at, ?, role, provenance,
               CASE WHEN role='user' THEN 'complete' WHEN json_valid(metadata_json) THEN
                    CASE json_extract(metadata_json,'$.completed') WHEN 0 THEN 'partial' WHEN 1 THEN 'complete' ELSE 'unknown' END
                    ELSE 'unknown' END
        FROM (SELECT id,COALESCE('session:' || NULLIF(session_id,''),'orphan:' || id) AS stream_id,
                     rowid AS original_order,created_at,role,provenance,metadata_json FROM messages) AS retained
        """,
        (datetime.now(timezone.utc).isoformat(),))
    conn.execute('INSERT INTO schema_migrations(version,applied_at) VALUES (?,?)',
                 (SCHEMA_VERSION, datetime.now(timezone.utc).isoformat()))
    return True


def archive_before_prune(conn, message_ids, redact):
    """Transfer original source text before compaction; caller MUST delete in same transaction.

    Recognized secrets are redacted using the existing application redactor.
    This is deliberately not used for explicit deletion or retention.
    """
    for mid in message_ids:
        row = conn.execute('SELECT content FROM messages WHERE id=?', (mid,)).fetchone()
        if row is None:
            raise RuntimeError('Cannot archive missing message')
        original = row[0]
        safe = redact(original)
        changed = conn.execute("UPDATE brain_events SET state='archived',archived_content=?,redacted=? WHERE id=? AND state='live'",
                               (safe, int(safe != original), mid)).rowcount
        if changed != 1:
            raise RuntimeError('Missing or inconsistent experience lineage; compaction aborted')


def forget(conn, *message_ids):
    """Remove archived payloads; retain only a non-content lineage slot."""
    conn.executemany("UPDATE brain_events SET state='deleted',archived_content=NULL,redacted=0,provenance=NULL WHERE id=?",
                     [(mid,) for mid in message_ids if mid])


def stream(conn, session_id: str, *, before: int | None = None, limit: int = 100):
    """Return one chronological page, including explicit deletion gaps."""
    limit = max(1, min(int(limit), 200))
    result = conn.execute("""SELECT b.id,b.sequence_no,b.previous_event_id,b.occurred_at,b.recorded_at,
               b.role,b.provenance,b.completion_state,b.state,b.redacted,
               CASE b.state WHEN 'archived' THEN b.archived_content WHEN 'live' THEN m.content END AS content,
               (SELECT id FROM brain_events n WHERE n.stream_id=b.stream_id AND n.sequence_no=b.sequence_no+1) AS next_event_id
        FROM brain_events b LEFT JOIN messages m ON b.id=m.id
        WHERE b.stream_id=? AND b.sequence_no<?
        ORDER BY b.sequence_no DESC LIMIT ?""", ('session:' + session_id, before if before is not None else 9223372036854775807, limit)).fetchall()
    return [dict(row) for row in reversed(result)]


def status(conn):
    counts = dict(conn.execute('SELECT state,COUNT(*) FROM brain_events GROUP BY state').fetchall())
    # Legacy compaction predating migration has no authoritative individual times/order.
    missing = conn.execute("""SELECT COUNT(*) FROM memory_nodes n WHERE
        (n.source_message_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM brain_events b WHERE b.id=n.source_message_id))
        OR (n.response_message_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM brain_events b WHERE b.id=n.response_message_id))""").fetchone()[0]
    return {'schema': SCHEMA_VERSION, 'counts': counts, 'legacy_nodes_with_unavailable_lineage': missing,
            'coverage': 'Retained and newly ingested messages; unavailable legacy history is not reconstructed.'}
