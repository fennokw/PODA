"""Source-linked revisions and bounded, deterministic episode projections."""
from datetime import datetime, timezone
from .graph import query_rows
VERSION="single-brain-lineage-v1"
BRANCH_VERSION="single-brain-cross-stream-branches-v5"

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
    db.execute("""CREATE TABLE IF NOT EXISTS brain_stream_branches(
        session_id TEXT PRIMARY KEY, source_event_id TEXT NOT NULL REFERENCES brain_events(id) ON DELETE CASCADE,
        created_at TEXT NOT NULL, source_revision INTEGER NOT NULL CHECK(source_revision>=1))""")
    db.execute("CREATE INDEX IF NOT EXISTS brain_branch_origin ON brain_stream_branches(source_event_id)")
    branch_migrated=db.execute("SELECT 1 FROM schema_migrations WHERE version=?",(BRANCH_VERSION,)).fetchone()
    if not branch_migrated:
        db.execute("DROP TRIGGER IF EXISTS brain_relation_insert")
        db.execute("DROP TRIGGER IF EXISTS brain_relation_metadata")
    # Only explicitly recorded source IDs, not proximity, establish reply/branch lineage.
    relation_sql=[]
    branch_constraints=""" AND c.stream_id LIKE 'session:%' AND p.stream_id LIKE 'session:%'
        AND (c.stream_id!=p.stream_id OR p.sequence_no<c.sequence_no)
        AND NOT EXISTS(WITH RECURSIVE ancestors(stream_id,sequence_no) AS (
            SELECT p.stream_id,p.sequence_no
            UNION SELECT a.stream_id,a.sequence_no FROM ancestors q
            JOIN brain_events child ON child.stream_id=q.stream_id AND child.sequence_no<=q.sequence_no
            JOIN brain_event_relations x ON x.child_id=child.id AND x.kind='BRANCHED_FROM'
            JOIN brain_events a ON a.id=x.parent_id)
            SELECT 1 FROM ancestors WHERE stream_id=c.stream_id AND sequence_no>=c.sequence_no)"""
    for kind,path in (("REPLY_TO","reply_to_event_id"),("BRANCHED_FROM","branched_from_event_id")):
        parent="json_extract(CASE WHEN json_valid(m.metadata_json) THEN m.metadata_json ELSE '{}' END,'$."+path+"')"
        if kind=="REPLY_TO":
            parent="COALESCE("+parent+",json_extract(CASE WHEN json_valid(m.metadata_json) THEN m.metadata_json ELSE '{}' END,'$.brain_context.request_id'))"
        sql="""INSERT OR IGNORE INTO brain_event_relations(child_id,parent_id,kind)
             SELECT c.id,p.id,'"""+kind+"""' FROM brain_events c JOIN messages m ON m.id=c.id
             JOIN brain_events p ON p.id="""+parent+"""
             WHERE c.id!=p.id AND c.state!='deleted' AND p.state!='deleted'"""
        if kind=="REPLY_TO":
            sql+=" AND c.stream_id=p.stream_id AND p.sequence_no<c.sequence_no AND c.role='assistant' AND p.role='user'"
        else:
            # Different streams have independent sequence numbers. Validate
            # explicit source identity and reject cycles instead of comparing
            # unrelated stream sequences or inferring chronology from clocks.
            sql+=branch_constraints
        relation_sql.append(sql)
    # A UI-created branch owns its origin, even if the source has subsequently
    # been forgotten. A deleted source is a content-free lineage slot only.
    branch_root="""INSERT OR IGNORE INTO brain_event_relations(child_id,parent_id,kind)
        SELECT NEW.id,b.source_event_id,'BRANCHED_FROM' FROM brain_stream_branches b
        WHERE NEW.stream_id LIKE 'session:%' AND b.session_id=substr(NEW.stream_id,9) AND NEW.role='user'
        AND NOT EXISTS(SELECT 1 FROM brain_events e WHERE e.stream_id=NEW.stream_id
                       AND e.role='user' AND e.sequence_no<NEW.sequence_no)"""
    db.execute("CREATE TRIGGER IF NOT EXISTS brain_relation_insert AFTER INSERT ON brain_events BEGIN "+
               branch_root+"; "+"; ".join(sql+" AND c.id=NEW.id" for sql in relation_sql)+"; END")
    db.execute("CREATE TRIGGER IF NOT EXISTS brain_relation_metadata AFTER UPDATE OF metadata_json ON messages "+
               "WHEN OLD.metadata_json IS NOT NEW.metadata_json BEGIN "+
               "; ".join(sql+" AND c.id=NEW.id" for sql in relation_sql)+"; END")
    if not db.execute("SELECT 1 FROM schema_migrations WHERE version='single-brain-lineage-relations-v2'").fetchone():
        db.execute("DELETE FROM brain_event_versions WHERE event_id IN (SELECT id FROM brain_events WHERE redacted=1 OR state='deleted')")
        db.execute(relation_sql[0])
        db.execute("INSERT INTO schema_migrations VALUES (?,?)",("single-brain-lineage-relations-v2",datetime.now(timezone.utc).isoformat()))
    if not branch_migrated:
        # Preserve valid recorded links, including archived source metadata
        # that no longer exists in messages. Revalidate early developer
        # builds which could have accepted indirect cycles. Explicit
        # user-created branch origins have precedence over metadata links.
        db.execute("""CREATE TABLE IF NOT EXISTS brain_lineage_rejections(
            child_id TEXT NOT NULL,parent_id TEXT NOT NULL,kind TEXT NOT NULL,
            reason TEXT NOT NULL,recorded_at TEXT NOT NULL,PRIMARY KEY(child_id,parent_id,kind))""")
        existing=list(db.execute("""SELECT r.child_id,r.parent_id FROM brain_event_relations r
            JOIN brain_events c ON c.id=r.child_id
            WHERE r.kind='BRANCHED_FROM' ORDER BY
            EXISTS(SELECT 1 FROM brain_stream_branches b WHERE b.session_id=substr(c.stream_id,9)
                AND b.source_event_id=r.parent_id) DESC,c.rowid"""))
        db.execute("DELETE FROM brain_event_relations WHERE kind='BRANCHED_FROM'")
        for child,parent in existing:
            changed=db.execute("""INSERT OR IGNORE INTO brain_event_relations(child_id,parent_id,kind)
                SELECT c.id,p.id,'BRANCHED_FROM' FROM brain_events c JOIN brain_events p ON p.id=?
                WHERE c.id=? AND c.id!=p.id"""+branch_constraints,(parent,child)).rowcount
            if not changed:
                db.execute("INSERT OR IGNORE INTO brain_lineage_rejections VALUES(?,?,?,?,?)",
                           (child,parent,"BRANCHED_FROM","invalid or cyclic source ancestry",datetime.now(timezone.utc).isoformat()))
        # Reconsider previously rejected cross-stream links on upgrade.
        # Insert one explicit source at a time so cycle checks see prior links.
        db.execute(relation_sql[0])
        for child in list(db.execute("""SELECT id FROM messages WHERE json_type(
            CASE WHEN json_valid(metadata_json) THEN metadata_json ELSE '{}' END,'$.branched_from_event_id')='text'
            ORDER BY rowid""")):
            db.execute(relation_sql[1]+" AND c.id=?",(child[0],))
        db.execute("INSERT INTO schema_migrations VALUES (?,?)",(BRANCH_VERSION,datetime.now(timezone.utc).isoformat()))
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
    initial=bool(db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(VERSION,datetime.now(timezone.utc).isoformat())).rowcount)
    return initial or not bool(branch_migrated)


def create_branch(db,source_event_id,session_id,created_at=None):
    """Record an explicit new stream, without cloning events or execution state.
    Caller owns the encrypted DB write transaction and creates the discussion.
    """
    if not isinstance(session_id,str) or not session_id or len(session_id)>128:
        raise ValueError("Invalid branch session")
    source=db.execute("""SELECT id,stream_id,role,state,content FROM brain_experience_view WHERE id=?""",(source_event_id,)).fetchone()
    if not source or source["state"]=="deleted" or source["content"] is None:
        raise KeyError("Retained branch source not found")
    if not source["stream_id"].startswith("session:") or source["role"] not in ("user","assistant"):
        raise ValueError("Choose a retained user or assistant message as the branch source")
    if source["stream_id"]=="session:"+session_id or db.execute("SELECT 1 FROM brain_events WHERE stream_id=?",("session:"+session_id,)).fetchone():
        raise ValueError("A branch requires a fresh conversation stream")
    if db.execute("SELECT 1 FROM brain_stream_branches WHERE session_id=?",(session_id,)).fetchone():
        raise ValueError("Branch already exists")
    revision=db.execute("SELECT COALESCE(MAX(revision),0)+1 FROM brain_event_versions WHERE event_id=?",(source_event_id,)).fetchone()[0]
    db.execute("INSERT INTO brain_stream_branches VALUES(?,?,?,?)",
               (session_id,source_event_id,created_at or datetime.now(timezone.utc).isoformat(),revision))
    return branch_origin(db,session_id)


def branch_origin(db,session_id):
    if not session_id or not db.execute("SELECT 1 FROM sqlite_master WHERE name='brain_stream_branches'").fetchone():
        return None
    row=db.execute("""SELECT b.session_id,b.source_event_id,b.created_at,b.source_revision,
        substr(e.stream_id,9) AS source_session_id,e.sequence_no AS source_sequence,
        e.state AS source_state,e.role AS source_role
        FROM brain_stream_branches b JOIN brain_events e ON e.id=b.source_event_id WHERE b.session_id=?""",(session_id,)).fetchone()
    return dict(row) if row else None


def branch_evidence(db,session_id,limit=8):
    """Bounded, read-only parent context at the branch point, never later turns.
    Inherited evidence is not executable history and carries no approvals.
    """
    origin=branch_origin(db,session_id)
    if not origin or origin["source_state"]=="deleted":
        return []
    from .graph import historical_content
    rows=query_rows(db,"""SELECT * FROM brain_experience_view
        WHERE stream_id=? AND sequence_no<=? AND state!='deleted' AND content IS NOT NULL
        AND role IN ('user','assistant') ORDER BY sequence_no DESC LIMIT ?""",
        ("session:"+origin["source_session_id"],origin["source_sequence"],max(1,min(16,int(limit)))))
    source_current=next((dict(row) for row in rows if row["id"]==origin["source_event_id"]),None)
    rows=historical_content(db,rows,["0001-01-01T00:00:00+00:00",origin["created_at"]])
    # Exact selected source version is identified independently of clock ties.
    # If the selected version is still current, ignore any older version that
    # a coarse timestamp comparison might otherwise select.
    for row in rows:
        if row["id"]!=origin["source_event_id"] or row.get("redacted"):continue
        old=db.execute("SELECT content FROM brain_event_versions WHERE event_id=? AND revision=?",
                       (row["id"],origin["source_revision"])).fetchone()
        if old:
            row["content"]=old[0]
            row["historical_revision"]=origin["source_revision"]
            row.pop("revision_replaced_at",None)
        elif source_current:
            row.update(source_current)
            row.pop("historical_revision",None)
            row.pop("revision_replaced_at",None)
    return rows


def parent_relations(db,event_ids):
    if not event_ids or not db.execute("SELECT 1 FROM sqlite_master WHERE name='brain_event_relations'").fetchone():
        return {}
    marks=",".join("?" for _ in event_ids)
    result={}
    for row in query_rows(db,f"""SELECT r.child_id,r.parent_id,r.kind,p.stream_id AS parent_stream_id,
        p.sequence_no AS parent_sequence,p.state AS parent_state,b.source_revision FROM brain_event_relations r
        JOIN brain_events p ON p.id=r.parent_id JOIN brain_events c ON c.id=r.child_id
        LEFT JOIN brain_stream_branches b ON b.session_id=substr(c.stream_id,9)
          AND c.stream_id LIKE 'session:%' AND b.source_event_id=r.parent_id AND r.kind='BRANCHED_FROM'
        WHERE r.child_id IN ({marks}) ORDER BY r.kind,r.parent_id""",tuple(event_ids)):
        result.setdefault(row["child_id"],[]).append(row)
    return result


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
