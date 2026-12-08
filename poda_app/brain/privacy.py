"""Explicit source removal, including linked derived copies.

Unrelated original events are retained; backups and externally exported artifacts
are outside this transaction and must be removed separately by their owner.
"""
from datetime import datetime,timezone
VERSION="single-brain-forget-v1"

def install(db):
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
    return bool(db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(VERSION,datetime.now(timezone.utc).isoformat())).rowcount)

def forget_event(db,event_id):
    row=db.execute("SELECT state,role FROM brain_events WHERE id=?",(event_id,)).fetchone()
    if not row:raise KeyError("Experience not found")
    if row[1] in ("tool_request","tool_result"):
        raise ValueError("Use receipt retention to delete operational evidence")
    from .experiences import forget
    forget(db,event_id)
    db.execute("DELETE FROM messages WHERE id=?",(event_id,))
    return {"id":event_id,"state":"deleted","external_copies_removed":False}
