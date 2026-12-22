"""Bounded, local consolidation of explicit user lessons.

Only user-authored experiences can become candidates. A human approval is
required before a candidate enters reasoning; none of these records grants
permissions. Jobs and candidates reference source experiences, not copies.
"""
from datetime import datetime, timezone
from contextlib import closing
import re
import uuid
import json
from threading import Lock
_SLEEP_LOCK=Lock()

VERSION="single-brain-learning-v1"
QUEUE_VERSION="single-brain-sleep-queue-v3"
JOB_VERSION="single-brain-sleep-jobs-v1"
RECALL_VERSION="single-brain-procedure-recall-v1"
INHIBITION_VERSION="single-brain-procedure-inhibition-v2"
CUE=re.compile(r"^\s*(?:please\s+)?(?:remember (?:that|to|how)|next time\b|from now on\b|always\b|never\b|instead of\b|correction:)",re.I)
SCHEMA=(
    """CREATE TABLE IF NOT EXISTS brain_sleep_cursor (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), last_row INTEGER NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS brain_sleep_jobs (
        id TEXT PRIMARY KEY, started_at TEXT NOT NULL, finished_at TEXT NOT NULL,
        scanned INTEGER NOT NULL, candidates INTEGER NOT NULL, last_row INTEGER NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS brain_procedures (
        id TEXT PRIMARY KEY REFERENCES brain_events(id), state TEXT NOT NULL
        CHECK(state IN ('candidate','approved','retired')), version INTEGER NOT NULL DEFAULT 1,
        supersedes TEXT REFERENCES brain_procedures(id) ON DELETE SET NULL, updated_at TEXT NOT NULL)""",
    """CREATE TRIGGER IF NOT EXISTS brain_procedure_forget AFTER UPDATE OF state ON brain_events
        WHEN NEW.state='deleted' BEGIN DELETE FROM brain_procedures WHERE id=NEW.id; END""",
)

def now():
    return datetime.now(timezone.utc).isoformat()

def install(db):
    for stmt in SCHEMA:
        db.execute(stmt)
    db.execute("INSERT OR IGNORE INTO brain_sleep_cursor VALUES(1,0)")
    cols={r[1] for r in db.execute("PRAGMA table_info(brain_sleep_jobs)")}
    for name,definition in (("state","TEXT NOT NULL DEFAULT 'completed'"),("region_json","TEXT"),("error","TEXT"),("mode","TEXT NOT NULL DEFAULT 'manual'")):
        if name not in cols:db.execute("ALTER TABLE brain_sleep_jobs ADD COLUMN "+name+" "+definition)
    db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(JOB_VERSION,now()))
    db.execute("""CREATE TABLE IF NOT EXISTS brain_sleep_queue(
        seq INTEGER PRIMARY KEY AUTOINCREMENT,event_id TEXT UNIQUE NOT NULL REFERENCES brain_events(id) ON DELETE CASCADE)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_sleep_enqueue AFTER INSERT ON brain_events
        WHEN NEW.role='user' AND NEW.state!='deleted' BEGIN
        INSERT OR IGNORE INTO brain_sleep_queue(event_id) VALUES(NEW.id); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_sleep_edit AFTER UPDATE OF content ON messages
        WHEN NEW.content IS NOT OLD.content BEGIN
        UPDATE brain_procedures SET state='retired',version=version+1,updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
        WHERE id=NEW.id AND state!='retired';
        INSERT OR IGNORE INTO brain_sleep_queue(event_id)
        SELECT id FROM brain_events WHERE id=NEW.id AND role='user' AND state!='deleted'; END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_sleep_forget AFTER UPDATE OF state ON brain_events
        WHEN NEW.state='deleted' BEGIN DELETE FROM brain_sleep_queue WHERE event_id=NEW.id; END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_sleep_redact AFTER UPDATE OF redacted ON brain_events
        WHEN NEW.redacted=1 BEGIN UPDATE brain_procedures SET state='retired',version=version+1
        WHERE id=NEW.id AND state!='retired'; DELETE FROM brain_sleep_queue WHERE event_id=NEW.id; END""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_procedure_reviews(
        id TEXT PRIMARY KEY,procedure_id TEXT NOT NULL REFERENCES brain_procedures(id) ON DELETE CASCADE,
        revision INTEGER NOT NULL,state TEXT NOT NULL,source_hash TEXT NOT NULL,
        supersedes TEXT,recorded_at TEXT NOT NULL,details_json TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_procedure_details(
        procedure_id TEXT PRIMARY KEY REFERENCES brain_procedures(id) ON DELETE CASCADE,
        source_hash TEXT NOT NULL,details_json TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_procedure_fts_keys(
        search_id INTEGER PRIMARY KEY,procedure_id TEXT UNIQUE NOT NULL REFERENCES brain_procedures(id) ON DELETE CASCADE)""")
    db.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS brain_procedure_fts USING fts5(procedure_id UNINDEXED,body)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_procedure_fts_insert AFTER INSERT ON brain_procedure_details BEGIN
        INSERT OR IGNORE INTO brain_procedure_fts_keys(procedure_id) VALUES(NEW.procedure_id);
        DELETE FROM brain_procedure_fts WHERE rowid=(SELECT search_id FROM brain_procedure_fts_keys WHERE procedure_id=NEW.procedure_id);
        INSERT INTO brain_procedure_fts(rowid,procedure_id,body)
        SELECT search_id,NEW.procedure_id,NEW.details_json FROM brain_procedure_fts_keys WHERE procedure_id=NEW.procedure_id; END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_procedure_fts_delete BEFORE DELETE ON brain_procedure_details BEGIN
        DELETE FROM brain_procedure_fts WHERE rowid=(SELECT search_id FROM brain_procedure_fts_keys WHERE procedure_id=OLD.procedure_id); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_procedure_fts_purge BEFORE DELETE ON brain_procedures BEGIN
        DELETE FROM brain_procedure_fts WHERE rowid=(SELECT search_id FROM brain_procedure_fts_keys WHERE procedure_id=OLD.id); END""")
    if not db.execute("SELECT 1 FROM schema_migrations WHERE version=?",(RECALL_VERSION,)).fetchone():
        db.execute("DELETE FROM brain_procedure_fts")
        db.execute("INSERT OR IGNORE INTO brain_procedure_fts_keys(procedure_id) SELECT procedure_id FROM brain_procedure_details")
        db.execute("""INSERT INTO brain_procedure_fts(rowid,procedure_id,body)
            SELECT k.search_id,d.procedure_id,d.details_json FROM brain_procedure_fts_keys k JOIN brain_procedure_details d ON d.procedure_id=k.procedure_id""")
        db.execute("INSERT INTO schema_migrations VALUES (?,?)",(RECALL_VERSION,now()))
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_procedure_details_retire AFTER UPDATE OF state ON brain_procedures
        WHEN NEW.state='retired' BEGIN DELETE FROM brain_procedure_details WHERE procedure_id=NEW.id; END""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_sleep_edits(
        event_id TEXT PRIMARY KEY REFERENCES brain_events(id) ON DELETE CASCADE)""")
    # An explicit edit can be reviewed again; a rejection, deletion or
    # supersession alone must never re-enqueue a retired procedure.
    db.execute("DROP TRIGGER IF EXISTS brain_sleep_edit")
    db.execute("""CREATE TRIGGER brain_sleep_edit AFTER UPDATE OF content ON messages
        WHEN NEW.content IS NOT OLD.content BEGIN
        INSERT OR IGNORE INTO brain_sleep_edits(event_id)
        SELECT id FROM brain_procedures WHERE id=NEW.id AND state!='retired';
        UPDATE brain_procedures SET state='retired',version=version+1,updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
        WHERE id=NEW.id AND state!='retired';
        INSERT OR IGNORE INTO brain_sleep_queue(event_id)
        SELECT id FROM brain_events WHERE id=NEW.id AND role='user' AND state!='deleted' AND redacted=0; END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_sleep_review_redact AFTER UPDATE OF redacted ON brain_events
        WHEN NEW.redacted=1 BEGIN
        DELETE FROM brain_procedure_reviews WHERE procedure_id=NEW.id;
        DELETE FROM brain_sleep_edits WHERE event_id=NEW.id; END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_sleep_review_forget AFTER UPDATE OF state ON brain_events
        WHEN NEW.state='deleted' BEGIN
        DELETE FROM brain_procedure_reviews WHERE procedure_id=NEW.id;
        DELETE FROM brain_sleep_edits WHERE event_id=NEW.id; END""")
    # Upgrade without resetting the durable queue or replaying rejected lessons.
    first=bool(db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(QUEUE_VERSION,now())).rowcount)
    if first and not db.execute("SELECT 1 FROM schema_migrations WHERE version='single-brain-sleep-queue-v2'").fetchone():
        db.execute("""INSERT OR IGNORE INTO brain_sleep_queue(event_id)
            SELECT id FROM brain_events WHERE role='user' AND state!='deleted' AND redacted=0 ORDER BY rowid""")
    db.executemany("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",[(VERSION,now()),("single-brain-sleep-queue-v2",now())])
    install_inhibition(db)
    return first

def install_inhibition(db):
    """Exclude known obsolete lesson derivatives without erasing history."""
    cols={r[1] for r in db.execute("PRAGMA table_info(memory_nodes)")}
    if not {"id","source_message_id","response_message_id"}.issubset(cols):return
    db.execute("""CREATE TABLE IF NOT EXISTS brain_procedure_source_edits(
        event_id TEXT PRIMARY KEY REFERENCES brain_events(id) ON DELETE CASCADE, edited_at TEXT NOT NULL)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_procedure_source_changed AFTER UPDATE OF content ON messages
        WHEN OLD.content IS NOT NEW.content AND EXISTS(SELECT 1 FROM brain_procedures WHERE id=NEW.id)
        BEGIN INSERT OR REPLACE INTO brain_procedure_source_edits VALUES(NEW.id,strftime('%Y-%m-%dT%H:%M:%fZ','now')); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_procedure_source_edit_forget AFTER UPDATE OF state ON brain_events
        WHEN NEW.state='deleted' BEGIN DELETE FROM brain_procedure_source_edits WHERE event_id=NEW.id; END""")
    if db.execute("SELECT 1 FROM schema_migrations WHERE version=?",(INHIBITION_VERSION,)).fetchone():return
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='brain_event_versions'").fetchone():
        db.execute("""INSERT OR IGNORE INTO brain_procedure_source_edits
            SELECT p.id,MAX(v.recorded_at) FROM brain_procedures p JOIN brain_event_versions v ON v.event_id=p.id GROUP BY p.id""")
    parts=["SELECT n.id AS memory_id FROM memory_nodes n JOIN obsolete p ON n.source_message_id=p.id",
           "SELECT n.id AS memory_id FROM memory_nodes n JOIN obsolete p ON n.response_message_id=p.id"]
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='session_summaries'").fetchone():
        parts.append("SELECT s.node_id AS memory_id FROM session_summaries s JOIN json_each(s.source_message_ids_json) j JOIN obsolete p ON p.id=j.value WHERE s.node_id IS NOT NULL")
    # A newly approved revision must not revive text cached before its edit.
    # Paired exchanges retain their user half separately; compare that half.
    if "content" in cols:
        body="COALESCE(NULLIF(n.user_text,''),n.content,'')" if "user_text" in cols else "COALESCE(n.content,'')"
        parts.append("SELECT n.id AS memory_id FROM brain_procedure_source_edits v JOIN brain_procedures p ON p.id=v.event_id JOIN memory_nodes n ON n.source_message_id=p.id JOIN brain_experience_view e ON e.id=p.id WHERE p.state='approved' AND trim("+body+")!=substr(trim(e.content),1,12000)")
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='session_summaries'").fetchone():
        parts.append("SELECT s.node_id AS memory_id FROM session_summaries s JOIN json_each(s.source_message_ids_json) j JOIN brain_procedure_source_edits v ON v.event_id=j.value WHERE s.node_id IS NOT NULL AND julianday(s.created_at)<=julianday(v.edited_at)")
    surfaces=" UNION SELECT n.surface_id FROM memory_nodes n JOIN direct d ON d.memory_id=n.id WHERE n.surface_id IS NOT NULL" if "surface_id" in cols else ""
    db.execute("DROP VIEW IF EXISTS brain_inhibited_memory")
    db.execute("CREATE VIEW brain_inhibited_memory AS WITH obsolete AS (SELECT p.id FROM brain_procedures p WHERE p.state='retired' OR (p.state='candidate' AND EXISTS(SELECT 1 FROM brain_procedure_reviews r WHERE r.procedure_id=p.id AND r.state='approved'))), direct AS ("+" UNION ".join(parts)+") SELECT memory_id FROM direct"+surfaces)
    db.execute("CREATE INDEX IF NOT EXISTS brain_memory_response ON memory_nodes(response_message_id)")
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='view' AND name='current_knowledge_facts'").fetchone():
        db.execute("DROP VIEW current_knowledge_facts")
        db.execute("""CREATE VIEW current_knowledge_facts AS SELECT f.* FROM knowledge_facts f
            JOIN memory_nodes m ON m.id=f.memory_id LEFT JOIN poda_memory_feedback q ON q.poda_node_id=m.id
            WHERE m.superseded_by IS NULL AND m.valid_until IS NULL AND COALESCE(q.assessment,'') NOT IN ('incorrect','outdated')
            AND NOT EXISTS(SELECT 1 FROM brain_inhibited_memory b WHERE b.memory_id=m.id)""")
    db.executemany("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",[(INHIBITION_VERSION,now()),("single-brain-procedure-inhibition-v1",now())])

def inactive_memory_ids(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='brain_inhibited_memory'").fetchone():return set()
    return {r[0] for r in db.execute("SELECT memory_id FROM brain_inhibited_memory")}

def run_batch(db,limit=100,*,job_id=None):
    """One atomic, bounded batch. A crash rolls back both candidates and cursor."""
    limit=max(1,min(500,limit))
    started=now()
    cursor=db.execute("SELECT last_row FROM brain_sleep_cursor WHERE singleton=1").fetchone()[0]
    events=db.execute("""SELECT q.seq,e.id,e.role,e.content,e.state,e.redacted FROM brain_sleep_queue q
         JOIN brain_experience_view e ON e.id=q.event_id ORDER BY q.seq LIMIT ?""",(limit,)).fetchall()
    from ..security.redact import redact_text
    created=0
    for row in events:
        cursor=max(cursor,row[0])
        if row[2]=="user" and row[4]!="deleted" and not row[5] and row[3] and redact_text(row[3])==row[3] and CUE.search(row[3]):
            created+=db.execute("INSERT OR IGNORE INTO brain_procedures(id,state,updated_at) VALUES(?,'candidate',?)",(row[1],now())).rowcount
            created+=db.execute("""UPDATE brain_procedures SET state='candidate',version=version+1,updated_at=?,supersedes=NULL
                WHERE id=? AND state='retired' AND EXISTS(SELECT 1 FROM brain_sleep_edits WHERE event_id=?)""",(now(),row[1],row[1])).rowcount
        db.execute("DELETE FROM brain_sleep_edits WHERE event_id=?",(row[1],))
    db.executemany("DELETE FROM brain_sleep_queue WHERE seq=?",[(row[0],) for row in events])
    db.execute("UPDATE brain_sleep_cursor SET last_row=? WHERE singleton=1",(cursor,))
    from . import consolidation
    created+=consolidation.collect(db,min(limit,20))
    job={"id":job_id or uuid.uuid4().hex,"started_at":started,"finished_at":now(),"scanned":len(events),"candidates":created,"last_row":cursor}
    if job_id:
        if not db.execute("UPDATE brain_sleep_jobs SET scanned=?,candidates=?,last_row=?,state='enriching' WHERE id=? AND state='running'",(len(events),created,cursor,job_id)).rowcount:
            raise ValueError("Sleep job changed")
    else:
        db.execute("INSERT INTO brain_sleep_jobs(id,started_at,finished_at,scanned,candidates,last_row) VALUES(?,?,?,?,?,?)",tuple(job.values()))
    db.execute("DELETE FROM brain_sleep_jobs WHERE state NOT IN ('running','enriching') AND id NOT IN (SELECT id FROM brain_sleep_jobs ORDER BY rowid DESC LIMIT 100)")
    return job

def status(db):
    from .graph import query_rows
    result={"jobs":query_rows(db,"SELECT * FROM brain_sleep_jobs ORDER BY rowid DESC LIMIT 20"),
            "procedures":query_rows(db,"""SELECT p.*,e.content,e.occurred_at FROM brain_procedures p
                  JOIN brain_experience_view e ON e.id=p.id WHERE e.state!='deleted'
                  ORDER BY p.updated_at DESC LIMIT 100""")}
    result["pending_events"]=db.execute("SELECT count(*) FROM brain_sleep_queue").fetchone()[0]
    result["pending_workflows"]=db.execute("SELECT count(*) FROM brain_workflow_queue").fetchone()[0] if db.execute("SELECT 1 FROM sqlite_master WHERE name='brain_workflow_queue'").fetchone() else 0
    from . import consolidation
    for p in result["procedures"]:
        p["details"]=details(db,p["id"])
        p["reviews"]=query_rows(db,"SELECT revision,state,source_hash,supersedes,recorded_at FROM brain_procedure_reviews WHERE procedure_id=? ORDER BY revision DESC LIMIT 20",(p["id"],))
        p["workflow_evidence"]=consolidation.evidence(db,p["id"])
        p["training_draft"]=training_draft(db,p["id"])
        p["candidate_draft"]=candidate_draft(db,p["id"]) if p["state"]=="candidate" else None
    return result

def details(db,identifier):
    import json
    import hashlib
    row=db.execute("""SELECT d.details_json,d.source_hash,e.content FROM brain_procedure_details d
        JOIN brain_experience_view e ON e.id=d.procedure_id WHERE d.procedure_id=? AND e.state!='deleted' AND e.redacted=0""",(identifier,)).fetchone()
    return json.loads(row[0]) if row and row[2] is not None and hashlib.sha256(row[2].encode()).hexdigest()==row[1] else None

def training_draft(db,identifier):
    """A reviewable suggestion, derived from an approved source. This is
    not a dataset entry, consent or automatic training."""
    lesson=approved(db,identifier)
    if not lesson or not lesson["details"]:return None
    from ..security.redact import redact_text
    fields=lesson["details"]
    inp="Describe the reviewed procedure for: "+fields["scope"]
    target="; ".join(fields[k] for k in ("prerequisites","steps","expected_effect","verification","failure_modes"))
    if len(inp)>1200 or len(target)>1200 or redact_text(inp)!=inp or redact_text(target)!=target:return None
    return {"procedure_id":identifier,"procedure_version":lesson["version"],"input":inp,"target":target,"consent":False,
            "source_ids":[identifier]+[v["receipt_id"] for v in (lesson["workflow_evidence"] or {}).get("verifications",[])]}

def candidate_draft(db,identifier):
    """Review aid, not approval. Retained observations are never dispatch data."""
    from . import consolidation
    from ..security.redact import redact_text
    row=db.execute("SELECT content FROM brain_experience_view WHERE id=? AND role='user' AND state!='deleted' AND redacted=0",(identifier,)).fetchone()
    if not row or not row[0] or redact_text(row[0])!=row[0]:return None
    source=row[0][:1000]
    evidence=consolidation.evidence(db,identifier)
    if not evidence:
        return {"scope":source,"prerequisites":"Inspect current conditions and obtain current authorization.",
            "steps":source,"expected_effect":"As explicitly requested in source.",
            "verification":"Inspect the actual result.","failure_modes":"Clarify changed or unknown conditions."}
    def describe(items):
        return "; ".join(x["tool"]+" (receipt "+x["receipt_id"]+")" for x in items)[:1800]
    return {"scope":source,"prerequisites":"Confirm application/version, exact target and fresh authorization; review applicability.",
            "steps":describe(evidence["steps"]) or "Read and verify the requested conditions; no successful mutation recorded.",
            "expected_effect":"Reviewed outcome for: "+source,
            "verification":describe(evidence["verifications"]),
            "failure_modes":"Stop on changed conditions, failed observations or unresolved authorization; never replay historical receipts."}

def review(db,identifier,version,state,supersedes=None,*,reviewed_details=None,expected_superseded_version=None):
    import hashlib,json
    from . import consolidation
    source=db.execute("SELECT content,role,state,redacted FROM brain_experience_view WHERE id=?",(identifier,)).fetchone()
    if not source or source[1]!="user" or source[2]=="deleted" or source[3] or not source[0]:
        raise ValueError("Retained unredacted user evidence required")
    from ..security.redact import redact_text
    if state=="approved" and redact_text(source[0])!=source[0]:raise ValueError("Remove recognized secrets from source")
    digest=hashlib.sha256(source[0].encode()).hexdigest()
    if state=="approved" and consolidation.supported(db):
        if consolidation.has_lesson(db,identifier):
            if not consolidation.evidence(db,identifier):raise ValueError("Workflow verification evidence has been retired")
            if reviewed_details is None:raise ValueError("Review the verified workflow steps and applicability explicitly")
    fields={"scope","prerequisites","steps","expected_effect","verification","failure_modes"}
    if reviewed_details is not None:
        if not isinstance(reviewed_details,dict) or set(reviewed_details)!=fields:
            raise ValueError("Require all six procedure review fields")
        if any(not isinstance(v,str) or len(v)>2000 or not v.strip() for v in reviewed_details.values()):
            raise ValueError("Review fields must contain 1–2000 characters")
    elif state=="approved":
        reviewed_details={"scope":"Only the applicable situation described by the source",
            "prerequisites":"Inspect current state and obtain current authorization",
            "steps":source[0][:2000],"expected_effect":"As explicitly requested in source",
            "verification":"Inspect the actual result; do not infer success",
            "failure_modes":"Unknown or changed conditions require clarification"}
    if reviewed_details:
        from ..security.redact import redact_text
        if any(redact_text(v)!=v for v in reviewed_details.values()):
            raise ValueError("Remove recognized secrets from procedure review")
    payload=json.dumps(reviewed_details or {},ensure_ascii=False)
    if state not in {"approved","retired"}:
        raise ValueError("Invalid procedure state")
    row=db.execute("SELECT state,version FROM brain_procedures WHERE id=?",(identifier,)).fetchone()
    if not row:
        raise KeyError("Procedure not found")
    if row[1]!=version or row[0]=="retired" or row[0]==state:
        raise ValueError("Procedure revision changed or transition unavailable")
    if state=="approved" and reviewed_details and reviewed_details["scope"]!="Only the applicable situation described by the source":
        # Same exact reviewed scope with different directions needs a
        # deliberate correction or a more precise scope, not silent overlap.
        for prior in db.execute("""SELECT d.procedure_id,d.details_json FROM brain_procedure_details d JOIN brain_procedures p
            ON p.id=d.procedure_id WHERE p.state='approved' AND p.id!=?""",(identifier,)):
            old=json.loads(prior[1])
            norm=lambda x:" ".join(x.casefold().split())
            if norm(old["scope"])==norm(reviewed_details["scope"]) and norm(old["steps"])!=norm(reviewed_details["steps"]) and prior[0]!=supersedes:
                raise ValueError("Conflicting reviewed procedure for the same scope; select the superseded revision or narrow the scope")
    if supersedes:
        if state!="approved" or supersedes==identifier:
            raise ValueError("Invalid supersession")
        prior=db.execute("SELECT version FROM brain_procedures WHERE id=? AND state='approved'",(supersedes,)).fetchone()
        if not prior or (expected_superseded_version is not None and prior[0]!=expected_superseded_version):
            raise ValueError("Superseded procedure revision changed")
        result=db.execute("UPDATE brain_procedures SET state='retired',version=version+1,updated_at=? WHERE id=? AND state='approved' AND version=?",(now(),supersedes,prior[0]))
        if result.rowcount!=1:
            raise ValueError("Superseded procedure must be approved")
        old=db.execute("SELECT content FROM brain_experience_view WHERE id=?",(supersedes,)).fetchone()
        db.execute("INSERT INTO brain_procedure_reviews VALUES(?,?,?,?,?,?,?,?)",
            (uuid.uuid4().hex,supersedes,prior[0]+1,"retired",hashlib.sha256((old[0] or "").encode()).hexdigest(),None,now(),json.dumps({"replaced_by":identifier})))
    result=db.execute("UPDATE brain_procedures SET state=?,version=version+1,supersedes=COALESCE(?,supersedes),updated_at=? WHERE id=? AND version=?",
                      (state,supersedes,now(),identifier,version))
    if result.rowcount!=1:
        raise ValueError("Procedure revision changed")
    if state=="approved":
        db.execute("INSERT OR REPLACE INTO brain_procedure_details VALUES(?,?,?)",(identifier,digest,payload))
    db.execute("INSERT INTO brain_procedure_reviews VALUES(?,?,?,?,?,?,?,?)",
        (uuid.uuid4().hex,identifier,version+1,state,digest,supersedes,now(),payload))
    return version+1

def approved(db,identifier):
    """One eligibility gate for lexical and associative recall."""
    from . import consolidation
    row=db.execute("""SELECT p.id,p.version,e.content,e.occurred_at FROM brain_procedures p
        JOIN brain_experience_view e ON e.id=p.id WHERE p.id=? AND p.state='approved'
        AND e.role='user' AND e.state!='deleted' AND e.redacted=0 AND e.content IS NOT NULL""",(identifier,)).fetchone()
    if not row:return None
    item=dict(row)
    from ..security.redact import redact_text
    if redact_text(item["content"])!=item["content"]:return None
    item["details"]=details(db,identifier)
    if db.execute("SELECT 1 FROM brain_procedure_details WHERE procedure_id=?",(identifier,)).fetchone() and not item["details"]:
        return None
    item["workflow_evidence"]=consolidation.evidence(db,identifier)
    if consolidation.has_lesson(db,identifier) and not item["workflow_evidence"]:return None
    return item

def relevant(db,query):
    # Approved procedures are durable cross-stream knowledge, not archived
    # assistant conjectures. Match only bounded query terms.
    terms=list(dict.fromkeys(t for t in re.findall(r"[A-Za-z0-9_]{4,}",query.lower())
                            if t not in {"please","remember","what","that","this","with","from","would","could","about","have","your",
                                         "only","reply","return","answer","word","words","number","digit","exact","exactly","give","tell","output","string","punctuation","without","following","single","which","when","does","should","just"}))[:16]
    if not terms:
        return []
    expr=" OR ".join('"'+t+'"' for t in terms)
    from .graph import query_rows
    result=query_rows(db,"""SELECT p.id,p.version,e.content,e.occurred_at
          FROM brain_experience_fts JOIN brain_procedures p ON p.id=brain_experience_fts.event_id
          JOIN brain_experience_view e ON e.id=p.id WHERE brain_experience_fts MATCH ?
          AND p.state='approved' AND e.state!='deleted' ORDER BY bm25(brain_experience_fts) LIMIT 4""",(expr,))
    matches=query_rows(db,"""SELECT procedure_id AS id FROM brain_procedure_fts
        JOIN brain_procedures p ON p.id=brain_procedure_fts.procedure_id
        WHERE brain_procedure_fts MATCH ? AND p.state='approved' ORDER BY bm25(brain_procedure_fts) LIMIT 8""",(expr,))
    candidates=list(dict.fromkeys([r["id"] for r in matches+result]))
    return [p for key in candidates if (p:=approved(db,key)) is not None][:4]

METHOD_CUE=re.compile(r"\b(?:methods?|procedures?|workflows?|techniques?|formatting|how (?:we|you|i) (?:did|formatted|made|used|taught))\b",re.I)
# A date attached to a named historical method differs from a date attached
# to the email/calendar data being processed by a current method.
METHOD_DATE=re.compile(r"\b(?:methods?|procedures?|workflows?|techniques?)\s+(?:(?:we|you|i)\s+(?:discussed|used|learned|taught)\s+)?(?:from|on|as of)\s+",re.I)
USE_METHOD=re.compile(r"\b(?:use|apply|follow|repeat|reuse|execute|perform|run|do)\b",re.I)
_TEMPORAL_STOP=set("""please remember recall what which that this with from would could about have your use apply follow
repeat reuse execute perform run do did method methods procedure procedures workflow workflows technique techniques formatting how we you taught
discussed discussed earlier last previous previously before after ago yesterday today week weeks as of
monday tuesday wednesday thursday friday saturday sunday january february march april may june july august
september october november december the and for our only its return exact approved unknown""".split())


def dated(db,query,scope,session_id,*,anchor_sequence=None,request_id=None):
    """Resolve reviewed procedures tied to retained events in an explicit time scope.

    A historical review is evidence of what was reviewed, not current approval.
    Only a unique, still-valid matching review can enter active procedure recall.
    The date of the source and the date of its approval remain distinct.
    """
    import hashlib
    from . import graph
    from ..security.redact import redact_text
    if not scope or not METHOD_CUE.search(query):
        return [],[],[]
    params=[request_id,request_id]
    where=["e.state!='deleted'","e.redacted=0","e.content IS NOT NULL","(? IS NULL OR e.id!=?)"]
    if anchor_sequence is not None:
        where+=["e.stream_id=?","e.sequence_no<?"]
        params+=["session:"+(session_id or ""),anchor_sequence]
    else:
        where+=["julianday(e.occurred_at)>=julianday(?)","julianday(e.occurred_at)<julianday(?)"]
        params+=list(scope)
    rows=graph.query_rows(db,"""SELECT e.*,p.state AS procedure_state,p.version AS procedure_version,p.updated_at AS procedure_updated_at
        FROM brain_experience_view e JOIN brain_procedures p ON p.id=e.id WHERE """+" AND ".join(where)+
        " ORDER BY julianday(e.occurred_at) DESC,e.stream_id,e.sequence_no DESC LIMIT 129",tuple(params))
    clipped=len(rows)>128
    terms=set(re.findall(r"[a-z][a-z0-9_]{2,}",query.casefold()))-_TEMPORAL_STOP
    as_of=bool(re.search(r"\bas of\b",query,re.I))
    matches=[]
    active={}
    for row in graph.historical_content(db,rows[:128],scope):
        body=row["content"]
        if not body or redact_text(body)!=body:continue
        digest=hashlib.sha256(body.encode()).hexdigest()
        args=[row["id"],digest]
        time_clause=""
        if as_of:
            time_clause=" AND julianday(recorded_at)<julianday(?)"
            args.append(scope[1])
        review=db.execute("""SELECT revision,recorded_at,details_json FROM brain_procedure_reviews
            WHERE procedure_id=? AND source_hash=? AND state='approved'"""+time_clause+
            " ORDER BY revision DESC LIMIT 1",tuple(args)).fetchone()
        current=approved(db,row["id"])
        same_current=bool(current and hashlib.sha256(current["content"].encode()).hexdigest()==digest)
        if review:
            revision,reviewed_at,raw=review
            reviewed=json.loads(raw)
        elif same_current and not db.execute("SELECT 1 FROM brain_procedure_reviews WHERE procedure_id=?",(row["id"],)).fetchone():
            # Legacy approved records have a current revision but no earlier
            # review history. Do not invent a historical review.
            reviewed_at=row["procedure_updated_at"]
            if as_of and not db.execute("SELECT julianday(?)<julianday(?)",(reviewed_at,scope[1])).fetchone()[0]:continue
            revision=current["version"];reviewed=current["details"]
        else:continue
        if reviewed and (not isinstance(reviewed,dict) or any(not isinstance(v,str) or redact_text(v)!=v for v in reviewed.values())):continue
        # Match terms against the source and the exact reviewed version, not
        # against a later correction or unrelated current context.
        searchable=body+" "+(" ".join(str(v) for v in reviewed.values()) if reviewed else "")
        overlap=len(terms & set(re.findall(r"[a-z][a-z0-9_]{2,}",searchable.casefold())))
        if terms and not overlap:continue
        eligible=bool(same_current and current["version"]==revision)
        item={"id":row["id"],"version":revision,"occurred_at":row["occurred_at"],"reviewed_at":reviewed_at,
              "stream_id":row["stream_id"],"historical_revision":row.get("historical_revision"),
              "current_state":row["procedure_state"],"currently_eligible":eligible,
              "details":reviewed,"content":body[:800]}
        matches.append((overlap,item))
        if eligible:active[row["id"]]=current
    matches.sort(key=lambda pair:(-pair[0],pair[1]["id"]))
    # Never choose a single method from a clipped or ambiguous historical pool.
    evidence=[item for _,item in matches[:4]]
    issues=[]
    if clipped:issues.append("historical procedure search is bounded; narrow the date or subject")
    if len(matches)>1:issues.append("multiple reviewed historical procedures match; identify the intended method")
    selected=[]
    if USE_METHOD.search(query) and not as_of:
        if len(matches)==1 and not clipped and evidence[0]["id"] in active:
            selected=[active[evidence[0]["id"]]]
        elif not issues:
            issues.append("historical method is not uniquely currently approved; review applicability before use")
    return selected,evidence,issues


def call(fn,*args,**kwargs):
    from ..runtime.db import connect
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        return fn(db,*args,**kwargs)

def recover_jobs(db):
    db.execute("UPDATE brain_sleep_jobs SET state='interrupted',finished_at=?,error='Backend interrupted; retained queue will resume' WHERE state IN ('running','enriching')",(now(),))

def execute_sleep(limit=100,*,mode="manual"):
    """Explicit and scheduled Sleep share the same bounded local pipeline."""
    if not _SLEEP_LOCK.acquire(blocking=False):
        raise ValueError("A Sleep batch is already running")
    identifier=uuid.uuid4().hex
    try:
        def start(db):
            db.execute("""INSERT INTO brain_sleep_jobs(id,started_at,finished_at,scanned,candidates,last_row,state,mode)
                VALUES(?,?,?,0,0,0,'running',?)""",(identifier,now(),"",mode))
        call(start)
        job=call(run_batch,limit,job_id=identifier)
        from . import regions
        from ..runtime import inference
        try:
            if inference._chat.lock.locked():
                result={"state":"deferred","reason":"interactive inference active"}
            else:
                result={"state":"completed",**regions.refresh(min(16,limit))}
        except Exception as exc:
            result={"state":"deferred","reason":type(exc).__name__}
        def finish(db):
            db.execute("UPDATE brain_sleep_jobs SET state='completed',finished_at=?,region_json=? WHERE id=? AND state='enriching'",
                (now(),json.dumps(result),identifier))
        call(finish)
        return {**job,"state":"completed","regions":result}
    except Exception as exc:
        call(lambda db:db.execute("UPDATE brain_sleep_jobs SET state='failed',finished_at=?,error=? WHERE id=?",(now(),type(exc).__name__,identifier)))
        raise
    finally:
        _SLEEP_LOCK.release()

async def scheduler():
    """One idle-aware scheduler for surface maintenance and Brain Sleep.

    Preserve the separate user opt-ins; a disabled Sleep must not silently
    enable model-driven processing of the user's history.
    """
    import asyncio,logging,os,time
    from ..runtime.db import get_setting
    from ..runtime import inference
    from ..chat import runs
    from ..daily_updates import service as daily
    from ..memory import surface,embedding_jobs
    last_surface=0.
    while True:
        await asyncio.sleep(120)
        try:
            clock=time.monotonic()
            active=any(run.state=="running" or (run.finished_at and clock-run.finished_at<90) for run in list(runs._runs.values()))
            if active or daily._RUNNING or inference._chat.lock.locked():continue
            # Pending vectors are maintenance, not interactive retrieval.
            # Avoid pulling the embedding runtime into a foreground turn.
            if (not inference._embed.lock.locked() and
                    await asyncio.to_thread(get_setting,"automatic_memory_distill","true")=="true" and
                    await asyncio.to_thread(embedding_jobs.pending_count)):
                await asyncio.to_thread(embedding_jobs.refresh_pending,limit=8)
            if await asyncio.to_thread(get_setting,"brain_sleep_enabled","0")=="1":
                await asyncio.to_thread(execute_sleep,100,mode="scheduled")
            if os.getenv("PODA_BACKGROUND_SURFACES","1")!="0" and clock-last_surface>=600 and await asyncio.to_thread(get_setting,"automatic_memory_distill","true")=="true" and not surface._STATUS["running"]:
                last_surface=clock
                surface._MAINTENANCE["last_result"]=await asyncio.to_thread(surface.maintain_one)
        except asyncio.CancelledError:
            raise
        except Exception:
            logging.getLogger(__name__).exception("Brain Sleep batch failed")
