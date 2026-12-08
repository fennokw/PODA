"""Source-linked revisions and bounded, deterministic episode projections."""
from datetime import datetime, timezone
from .graph import query_rows
VERSION="single-brain-lineage-v1"

def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS brain_event_versions(
      event_id TEXT NOT NULL REFERENCES brain_events(id), revision INTEGER NOT NULL,
      content TEXT NOT NULL, recorded_at TEXT NOT NULL, PRIMARY KEY(event_id,revision))""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_event_revision BEFORE UPDATE OF content ON messages
      WHEN OLD.content!=NEW.content AND EXISTS(SELECT 1 FROM brain_events WHERE id=OLD.id AND state!='deleted')
      BEGIN INSERT INTO brain_event_versions SELECT OLD.id,
       COALESCE((SELECT MAX(revision)+1 FROM brain_event_versions WHERE event_id=OLD.id),1),
       OLD.content,strftime('%Y-%m-%dT%H:%M:%fZ','now'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_lineage_forget AFTER UPDATE OF state ON brain_events
      WHEN NEW.state='deleted' BEGIN DELETE FROM brain_event_versions WHERE event_id=NEW.id; END""")
    # Episode boundaries are inferred only from retained order and timestamps.
    # No inferred timestamp or subject label is presented as observed history.
    db.execute("""CREATE VIEW IF NOT EXISTS brain_episode_view AS
      WITH boundaries AS (SELECT id,stream_id,sequence_no,occurred_at,state,
        CASE WHEN LAG(id) OVER w IS NULL THEN 1
             WHEN (julianday(occurred_at)-julianday(LAG(occurred_at) OVER w))*1440>=90 THEN 1
             ELSE 0 END AS boundary FROM brain_events
        WINDOW w AS (PARTITION BY stream_id ORDER BY sequence_no)),
      numbered AS (SELECT *,SUM(boundary) OVER(PARTITION BY stream_id ORDER BY sequence_no) AS episode_no FROM boundaries)
      SELECT stream_id,episode_no,MIN(sequence_no) AS first_sequence,MAX(sequence_no) AS last_sequence,
       MIN(occurred_at) AS started_at,MAX(occurred_at) AS ended_at,COUNT(*) AS slots,
       SUM(CASE WHEN state!='deleted' THEN 1 ELSE 0 END) AS retained
       FROM numbered GROUP BY stream_id,episode_no""")
    return bool(db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(VERSION,datetime.now(timezone.utc).isoformat())).rowcount)

def revisions(db,event_id):
    return query_rows(db,"SELECT revision,content,recorded_at FROM brain_event_versions WHERE event_id=? ORDER BY revision DESC LIMIT 100",(event_id,))

def episodes(db,session_id,limit=40):
    return query_rows(db,"SELECT * FROM brain_episode_view WHERE stream_id=? ORDER BY first_sequence DESC LIMIT ?",("session:"+session_id,max(1,min(100,limit))))
