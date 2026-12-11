"""Transactional source-linked events for new tool dispatch and outcomes.

Existing receipts remain canonical. Historical receipts are not inserted into
invented conversation positions. New recorded operations acquire sequence
numbers at their actual commit order.
"""
from datetime import datetime, timezone
VERSION="single-brain-operations-v1"

def _insert(source,event_id,role,at,body,condition):
    stream="COALESCE('session:'||NULLIF(NEW.session_id,''),'operation:'||NEW.id)"
    return f"""INSERT OR IGNORE INTO brain_events(id,stream_id,sequence_no,previous_event_id,occurred_at,recorded_at,role,provenance,completion_state,state,archived_content)
       SELECT {event_id},{stream},
       COALESCE((SELECT sequence_no+1 FROM brain_events WHERE stream_id={stream} ORDER BY sequence_no DESC LIMIT 1),1),
       (SELECT id FROM brain_events WHERE stream_id={stream} ORDER BY sequence_no DESC LIMIT 1),
       {at},strftime('%Y-%m-%dT%H:%M:%fZ','now'),'{role}','action_receipt','complete','archived',{body}
       WHERE {condition};
       INSERT OR IGNORE INTO brain_operation_sources(event_id,receipt_id,phase)
       SELECT {event_id},NEW.id,'{role}' WHERE {condition} AND EXISTS(SELECT 1 FROM brain_events WHERE id={event_id});"""

def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS brain_operation_sources(
        event_id TEXT PRIMARY KEY REFERENCES brain_events(id),receipt_id TEXT NOT NULL REFERENCES action_receipts(id) ON DELETE CASCADE,
        phase TEXT NOT NULL,UNIQUE(receipt_id,phase))""")
    db.execute("CREATE INDEX IF NOT EXISTS brain_operations_receipt ON brain_operation_sources(receipt_id)")
    start=_insert("action_receipts","'receipt:'||NEW.id||':dispatch'","tool_request","NEW.started_at","'Tool dispatched: '||NEW.tool","NEW.outcome='running'")
    finish=_insert("action_receipts","'receipt:'||NEW.id||':result'","tool_result","NEW.finished_at","'Tool outcome: '||NEW.tool||' / '||NEW.outcome","NEW.finished_at IS NOT NULL AND NEW.outcome!='running'")
    db.execute("CREATE TRIGGER IF NOT EXISTS brain_receipt_start AFTER INSERT ON action_receipts BEGIN "+start+" END")
    db.execute("CREATE TRIGGER IF NOT EXISTS brain_receipt_finish AFTER UPDATE OF finished_at ON action_receipts BEGIN "+finish+" END")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_receipt_delete BEFORE DELETE ON action_receipts BEGIN
        UPDATE brain_events SET state='deleted',archived_content=NULL,provenance=NULL WHERE id IN
           (SELECT event_id FROM brain_operation_sources WHERE receipt_id=OLD.id);
        END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_archive_insert AFTER INSERT ON brain_events WHEN NEW.state='archived' BEGIN
        INSERT OR IGNORE INTO brain_fts_keys(event_id) VALUES(NEW.id);
        INSERT INTO brain_experience_fts(rowid,event_id,content) SELECT search_id,NEW.id,NEW.archived_content FROM brain_fts_keys WHERE event_id=NEW.id; END""")
    return bool(db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(VERSION,datetime.now(timezone.utc).isoformat())).rowcount)
