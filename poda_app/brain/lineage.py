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
    db.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS brain_event_version_fts USING fts5(event_id UNINDEXED,content)""")
    stable=db.execute("SELECT 1 FROM schema_migrations WHERE version='single-brain-version-fts-stable-v3'").fetchone()
    db.execute("""CREATE TABLE IF NOT EXISTS brain_version_fts_keys(search_id INTEGER PRIMARY KEY,event_id TEXT NOT NULL,revision INTEGER NOT NULL,UNIQUE(event_id,revision))""")
    if not stable:
        db.execute("DROP TRIGGER IF EXISTS brain_version_fts_insert")
        db.execute("DROP TRIGGER IF EXISTS brain_version_fts_delete")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_version_fts_insert AFTER INSERT ON brain_event_versions BEGIN
        INSERT OR IGNORE INTO brain_version_fts_keys(event_id,revision) VALUES(NEW.event_id,NEW.revision);
        INSERT INTO brain_event_version_fts(rowid,event_id,content) SELECT search_id,NEW.event_id,NEW.content FROM brain_version_fts_keys WHERE event_id=NEW.event_id AND revision=NEW.revision; END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_version_fts_delete AFTER DELETE ON brain_event_versions BEGIN
        DELETE FROM brain_event_version_fts WHERE rowid=(SELECT search_id FROM brain_version_fts_keys WHERE event_id=OLD.event_id AND revision=OLD.revision);
        DELETE FROM brain_version_fts_keys WHERE event_id=OLD.event_id AND revision=OLD.revision; END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_lineage_redaction AFTER UPDATE OF redacted ON brain_events
        WHEN NEW.redacted=1 BEGIN DELETE FROM brain_event_versions WHERE event_id=NEW.id; END""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_event_relations(
        child_id TEXT NOT NULL REFERENCES brain_events(id), parent_id TEXT NOT NULL REFERENCES brain_events(id),
        kind TEXT NOT NULL CHECK(kind IN ('REPLY_TO','BRANCHED_FROM')),
        PRIMARY KEY(child_id,kind), CHECK(child_id!=parent_id))""")
    db.execute("CREATE INDEX IF NOT EXISTS brain_relation_parent ON brain_event_relations(parent_id)")
    # Only explicitly recorded source IDs, not proximity, establish reply/branch lineage.
    relation_sql=[]
    for kind,path in (("REPLY_TO","reply_to_event_id"),("BRANCHED_FROM","branched_from_event_id")):
        parent="json_extract(CASE WHEN json_valid(m.metadata_json) THEN m.metadata_json ELSE '{}' END,'$."+path+"')"
        if kind=="REPLY_TO":
            parent="COALESCE("+parent+",json_extract(CASE WHEN json_valid(m.metadata_json) THEN m.metadata_json ELSE '{}' END,'$.brain_context.request_id'))"
        sql="""INSERT OR IGNORE INTO brain_event_relations(child_id,parent_id,kind)
             SELECT c.id,p.id,'"""+kind+"""' FROM brain_events c JOIN messages m ON m.id=c.id
             JOIN brain_events p ON p.id="""+parent+"""
             WHERE c.stream_id=p.stream_id AND p.sequence_no<c.sequence_no AND c.state!='deleted' AND p.state!='deleted'"""
        if kind=="REPLY_TO":
            sql+=" AND c.role='assistant' AND p.role='user'"
        relation_sql.append(sql)
    db.execute("CREATE TRIGGER IF NOT EXISTS brain_relation_insert AFTER INSERT ON brain_events BEGIN "+
               "; ".join(sql+" AND c.id=NEW.id" for sql in relation_sql)+"; END")
    if not db.execute("SELECT 1 FROM schema_migrations WHERE version='single-brain-lineage-relations-v2'").fetchone():
        db.execute("DELETE FROM brain_event_versions WHERE event_id IN (SELECT id FROM brain_events WHERE redacted=1 OR state='deleted')")
        for sql in relation_sql:db.execute(sql)
        db.execute("INSERT INTO schema_migrations VALUES (?,?)",("single-brain-lineage-relations-v2",datetime.now(timezone.utc).isoformat()))
    if not stable:
        db.execute("DELETE FROM brain_event_version_fts")
        db.execute("INSERT OR IGNORE INTO brain_version_fts_keys(event_id,revision) SELECT event_id,revision FROM brain_event_versions")
        db.execute("""INSERT INTO brain_event_version_fts(rowid,event_id,content)
            SELECT k.search_id,v.event_id,v.content FROM brain_event_versions v JOIN brain_version_fts_keys k ON k.event_id=v.event_id AND k.revision=v.revision""")
        db.execute("INSERT INTO schema_migrations VALUES (?,?)",("single-brain-version-fts-stable-v3",datetime.now(timezone.utc).isoformat()))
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
    """Bounded, inferred segmentation. Original chronological order is unchanged."""
    import re,json
    records=query_rows(db,"""SELECT * FROM (SELECT e.id,e.stream_id,e.sequence_no,e.occurred_at,e.role,e.content,e.state
       FROM brain_experience_view e WHERE e.stream_id=? ORDER BY e.sequence_no DESC LIMIT 500)
       ORDER BY sequence_no""",("session:"+session_id,))
    if not records:return []
    links={}
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='brain_objective_events'").fetchone():
        for l in db.execute("""SELECT event_id,objective_id FROM brain_objective_events
          WHERE event_id IN (SELECT value FROM json_each(?))""",(json.dumps([r["id"] for r in records]),)):
            links.setdefault(l[0],set()).add(l[1])
    stop={"what","with","that","this","from","your","please","would","could","have","about","then","also","when","which","were","doing","just"}
    def terms(r):return {x for x in re.findall(r"[a-z0-9_]{4,}",(r["content"] or "").casefold()) if x not in stop}
    result=[];prev=None;prior_user=set();prior_goal=set()
    for r in records:
        goals=links.get(r["id"],set());reason=None
        words=terms(r) if r["role"]=="user" else set()
        if prev is None:reason="retained_window_start"
        else:
            try:gap=(datetime.fromisoformat(r["occurred_at"].replace("Z","+00:00"))-datetime.fromisoformat(prev["occurred_at"].replace("Z","+00:00"))).total_seconds()/60
            except (TypeError,ValueError):gap=0
            if goals and prior_goal and goals.isdisjoint(prior_goal):reason="objective_transition"
            elif gap>=90:reason="time_gap"
            elif r["role"]=="user" and len(words)>=4 and len(prior_user)>=4 and not (goals&prior_goal) and len(words&prior_user)/len(words|prior_user)<.1:
                reason="possible_subject_shift"
        if reason:
            result.append({"episode_id":r["id"],"stream_id":r["stream_id"],"episode_no":len(result)+1,"first_sequence":r["sequence_no"],"last_sequence":r["sequence_no"],
                           "started_at":r["occurred_at"],"ended_at":r["occurred_at"],"slots":0,"retained":0,"boundary_reason":reason,"objective_ids":[],"event_ids":[],
                           "inferred":True,"window_clipped":bool(prev is None and r["sequence_no"]>1)})
        ep=result[-1]
        ep["last_sequence"]=r["sequence_no"];ep["ended_at"]=r["occurred_at"];ep["slots"]+=1
        if r["state"]!="deleted":ep["retained"]+=1;ep["event_ids"].append(r["id"])
        ep["objective_ids"]=sorted(set(ep["objective_ids"])|goals)
        if r["role"]=="user":
            prior_user=words;prior_goal=goals
        elif goals:prior_goal=goals
        prev=r
    return list(reversed(result))[:max(1,min(100,limit))]
