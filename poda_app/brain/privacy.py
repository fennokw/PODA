"""Explicit source removal, including linked derived copies.

Unrelated original events are retained; backups and externally exported artifacts
are outside this transaction and must be removed separately by their owner.
"""
from datetime import datetime,timezone
VERSION="single-brain-forget-fts-v2"
LEGACY_VERSION="single-brain-forget-v1"

def compact_search_indexes(db):
    """Purge obsolete FTS5 segment entries, not just their searchable rows.

    Explicit forget/retention operations call this once in the same write
    transaction. Optimize preserves the existing FTS format (unlike the
    newer FTS-specific secure-delete format). Backups, filesystem snapshots
    and physical disk erasure remain outside this guarantee.
    """
    for name in ("memory_fts","brain_experience_fts","brain_event_version_fts","brain_procedure_fts"):
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone():
            db.execute(f"INSERT INTO {name}({name}) VALUES ('optimize')")

def install(db):
    # Version cache ownership on explicit source/receipt removal. Changes
    # invalidate native reuse on the next lease; no personal KV goes to disk.
    for table in ("messages","memory_nodes","action_receipts"):
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='settings'").fetchone() and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS inference_epoch_{table} AFTER DELETE ON {table} BEGIN
              INSERT INTO settings(key,value,updated_at) VALUES ('inference_privacy_epoch','1',strftime('%Y-%m-%dT%H:%M:%fZ','now'))
              ON CONFLICT(key) DO UPDATE SET value=CAST(CAST(value AS INTEGER)+1 AS TEXT),updated_at=excluded.updated_at;
              END""")
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='settings'").fetchone():
        db.execute("""CREATE TRIGGER IF NOT EXISTS inference_epoch_archived_event
          AFTER UPDATE OF state ON brain_events WHEN NEW.state='deleted' AND OLD.state!='deleted' BEGIN
          INSERT INTO settings(key,value,updated_at) VALUES ('inference_privacy_epoch','1',strftime('%Y-%m-%dT%H:%M:%fZ','now'))
          ON CONFLICT(key) DO UPDATE SET value=CAST(CAST(value AS INTEGER)+1 AS TEXT),updated_at=excluded.updated_at;
          END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_memory_purge AFTER DELETE ON memory_nodes BEGIN
      DELETE FROM memory_embeddings WHERE node_id=OLD.id;
      DELETE FROM memory_embedding_jobs WHERE node_id=OLD.id;
      DELETE FROM memory_links WHERE source_id=OLD.id OR target_id=OLD.id;
      DELETE FROM memory_versions WHERE node_id=OLD.id;
      END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_source_purge AFTER UPDATE OF state ON brain_events
      WHEN NEW.state='deleted' AND OLD.state!='deleted' BEGIN
      DELETE FROM memory_versions WHERE json_extract(CASE WHEN json_valid(before_json) THEN before_json ELSE '{}' END,'$.source_message_id')=NEW.id
        OR json_extract(CASE WHEN json_valid(before_json) THEN before_json ELSE '{}' END,'$.response_message_id')=NEW.id
        OR json_extract(CASE WHEN json_valid(after_json) THEN after_json ELSE '{}' END,'$.source_message_id')=NEW.id
        OR json_extract(CASE WHEN json_valid(after_json) THEN after_json ELSE '{}' END,'$.response_message_id')=NEW.id;
      DELETE FROM memory_nodes WHERE id IN (SELECT s.node_id FROM session_summaries s JOIN
        json_each(CASE WHEN json_valid(s.source_message_ids_json) THEN s.source_message_ids_json ELSE '[]' END) j WHERE j.value=NEW.id);
      DELETE FROM session_summaries WHERE EXISTS(SELECT 1 FROM
        json_each(CASE WHEN json_valid(source_message_ids_json) THEN source_message_ids_json ELSE '[]' END) j WHERE j.value=NEW.id);
      DELETE FROM memory_nodes WHERE source_message_id=NEW.id OR response_message_id=NEW.id;
      END""")
    stamp=datetime.now(timezone.utc).isoformat()
    db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(LEGACY_VERSION,stamp))
    if db.execute("SELECT 1 FROM schema_migrations WHERE version=?",(VERSION,)).fetchone():
        return False
    compact_search_indexes(db)
    return bool(db.execute("INSERT INTO schema_migrations VALUES (?,?)",(VERSION,stamp)).rowcount)

def forget_event(db,event_id,*,compact=True):
    row=db.execute("SELECT state,role FROM brain_events WHERE id=?",(event_id,)).fetchone()
    if not row:raise KeyError("Experience not found")
    if row[1] in ("tool_request","tool_result"):
        raise ValueError("Use receipt retention to delete operational evidence")
    from .experiences import forget
    forget(db,event_id)
    db.execute("DELETE FROM messages WHERE id=?",(event_id,))
    if compact and row[0]!="deleted":
        compact_search_indexes(db)
    return {"id":event_id,"state":"deleted","external_copies_removed":False}
