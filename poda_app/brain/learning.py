"""Bounded, local consolidation of explicit user lessons.

Only user-authored experiences can become candidates. A human approval is
required before a candidate enters reasoning; none of these records grants
permissions. Jobs and candidates reference source experiences, not copies.
"""
from datetime import datetime, timezone
from contextlib import closing
import re
import uuid

VERSION="single-brain-learning-v1"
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
    return bool(db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(VERSION,now())).rowcount)

def run_batch(db,limit=100):
    """One atomic, bounded batch. A crash rolls back both candidates and cursor."""
    limit=max(1,min(500,limit))
    started=now()
    cursor=db.execute("SELECT last_row FROM brain_sleep_cursor WHERE singleton=1").fetchone()[0]
    events=db.execute("""SELECT b.rowid,e.id,e.role,e.content,e.state FROM brain_events b
         JOIN brain_experience_view e ON e.id=b.id WHERE b.rowid>? ORDER BY b.rowid LIMIT ?""",(cursor,limit)).fetchall()
    created=0
    for row in events:
        cursor=row[0]
        if row[2]=="user" and row[4]!="deleted" and row[3] and CUE.search(row[3]):
            created+=db.execute("INSERT OR IGNORE INTO brain_procedures(id,state,updated_at) VALUES(?,'candidate',?)",(row[1],now())).rowcount
    db.execute("UPDATE brain_sleep_cursor SET last_row=? WHERE singleton=1",(cursor,))
    from . import consolidation
    created+=consolidation.collect(db,min(limit,20))
    job={"id":uuid.uuid4().hex,"started_at":started,"finished_at":now(),"scanned":len(events),"candidates":created,"last_row":cursor}
    db.execute("INSERT INTO brain_sleep_jobs VALUES(?,?,?,?,?,?)",tuple(job.values()))
    db.execute("DELETE FROM brain_sleep_jobs WHERE id NOT IN (SELECT id FROM brain_sleep_jobs ORDER BY rowid DESC LIMIT 100)")
    return job

def status(db):
    from .graph import query_rows
    result={"jobs":query_rows(db,"SELECT * FROM brain_sleep_jobs ORDER BY rowid DESC LIMIT 20"),
            "procedures":query_rows(db,"""SELECT p.*,e.content,e.occurred_at FROM brain_procedures p
                  JOIN brain_experience_view e ON e.id=p.id WHERE e.state!='deleted'
                  ORDER BY p.updated_at DESC LIMIT 100""")}
    from . import consolidation
    for p in result["procedures"]:
        p["workflow_evidence"]=consolidation.evidence(db,p["id"])
    return result

def review(db,identifier,version,state,supersedes=None):
    if state not in {"approved","retired"}:
        raise ValueError("Invalid procedure state")
    row=db.execute("SELECT state,version FROM brain_procedures WHERE id=?",(identifier,)).fetchone()
    if not row:
        raise KeyError("Procedure not found")
    if row[1]!=version or row[0]=="retired" or row[0]==state:
        raise ValueError("Procedure revision changed or transition unavailable")
    if supersedes:
        if state!="approved" or supersedes==identifier:
            raise ValueError("Invalid supersession")
        result=db.execute("UPDATE brain_procedures SET state='retired',version=version+1,updated_at=? WHERE id=? AND state='approved'",(now(),supersedes))
        if result.rowcount!=1:
            raise ValueError("Superseded procedure must be approved")
    result=db.execute("UPDATE brain_procedures SET state=?,version=version+1,supersedes=?,updated_at=? WHERE id=? AND version=?",
                      (state,supersedes,now(),identifier,version))
    if result.rowcount!=1:
        raise ValueError("Procedure revision changed")
    return version+1

def relevant(db,query):
    # Approved procedures are durable cross-stream knowledge, not archived
    # assistant conjectures. Match only bounded query terms.
    terms=list(dict.fromkeys(t for t in re.findall(r"[A-Za-z0-9_]{4,}",query.lower())
                            if t not in {"please","remember","what","that","this","with","from","would","could","about","have","your"}))[:16]
    if not terms:
        return []
    expr=" OR ".join('"'+t+'"' for t in terms)
    from .graph import query_rows
    result=query_rows(db,"""SELECT p.id,p.version,e.content,e.occurred_at
          FROM brain_experience_fts JOIN brain_procedures p ON p.id=brain_experience_fts.event_id
          JOIN brain_experience_view e ON e.id=p.id WHERE brain_experience_fts MATCH ?
          AND p.state='approved' AND e.state!='deleted' ORDER BY bm25(brain_experience_fts) LIMIT 4""",(expr,))
    from . import consolidation
    for p in result:p['workflow_evidence']=consolidation.evidence(db,p['id'])
    return result

def call(fn,*args,**kwargs):
    from ..runtime.db import connect
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        return fn(db,*args,**kwargs)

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
    from ..memory import surface
    last_surface=0.
    while True:
        await asyncio.sleep(120)
        try:
            clock=time.monotonic()
            active=any(run.state=="running" or (run.finished_at and clock-run.finished_at<90) for run in list(runs._runs.values()))
            if active or daily._RUNNING or inference._chat.lock.locked():continue
            if await asyncio.to_thread(get_setting,"brain_sleep_enabled","0")=="1":
                await asyncio.to_thread(call,run_batch,100)
                from . import regions
                await asyncio.to_thread(regions.refresh,16)
            if os.getenv("PODA_BACKGROUND_SURFACES","1")!="0" and clock-last_surface>=600 and await asyncio.to_thread(get_setting,"automatic_memory_distill","true")=="true" and not surface._STATUS["running"]:
                last_surface=clock
                surface._MAINTENANCE["last_result"]=await asyncio.to_thread(surface.maintain_one)
        except asyncio.CancelledError:
            raise
        except Exception:
            logging.getLogger(__name__).exception("Brain Sleep batch failed")
