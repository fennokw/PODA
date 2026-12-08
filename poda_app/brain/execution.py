"""Shared execution boundary: objective identity, resource arbitration and verified reads.

This module can restrict execution, never grant it. Original tool validation,
connector binding, native ticket/window checks and approval policies remain in
force. Receipt IDs are linked before external dispatch, including across a crash.
"""
from contextlib import contextmanager,closing
from contextvars import ContextVar
from functools import wraps
from inspect import signature
from threading import Lock,RLock
import json,hashlib
from . import objectives,progress
VERSION="single-brain-execution-v1"
ACTIVE=ContextVar("brain_execution_scope",default=None)
_LOCKS={name:RLock() for name in ("desktop","filesystem","calendar","mail","messaging","github","automation","memory","other")}

def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS brain_objective_dependencies(
        objective_id TEXT NOT NULL REFERENCES brain_objectives(id) ON DELETE CASCADE,
        requires_id TEXT NOT NULL REFERENCES brain_objectives(id) ON DELETE CASCADE,
        PRIMARY KEY(objective_id,requires_id),CHECK(objective_id!=requires_id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_objective_policy(
        objective_id TEXT PRIMARY KEY REFERENCES brain_objectives(id) ON DELETE CASCADE,
        priority INTEGER NOT NULL DEFAULT 0 CHECK(priority BETWEEN -10 AND 10))""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_objective_criteria(
        id TEXT PRIMARY KEY,objective_id TEXT NOT NULL REFERENCES brain_objectives(id) ON DELETE CASCADE,
        tool TEXT NOT NULL,args_json TEXT NOT NULL,field TEXT NOT NULL,expected_json TEXT NOT NULL,
        receipt_id TEXT REFERENCES action_receipts(id) ON DELETE SET NULL,
        UNIQUE(objective_id,tool,args_json,field))""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_dispatch(
        receipt_id TEXT PRIMARY KEY REFERENCES action_receipts(id) ON DELETE CASCADE,
        objective_id TEXT NOT NULL REFERENCES brain_objectives(id) ON DELETE CASCADE,
        domain TEXT NOT NULL,mutating INTEGER NOT NULL CHECK(mutating IN (0,1)))""")
    db.execute("CREATE INDEX IF NOT EXISTS brain_dispatch_objective ON brain_dispatch(objective_id)")
    # A deleted verifier invalidates completion, not just its display.
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_verify_receipt_removed BEFORE DELETE ON action_receipts BEGIN
        UPDATE brain_objectives SET state='blocked',version=version+1,updated_at=STRFTIME('%Y-%m-%dT%H:%M:%fZ','now')
        WHERE state='completed' AND id IN (SELECT objective_id FROM brain_objective_criteria WHERE receipt_id=OLD.id);
        UPDATE brain_objective_criteria SET receipt_id=NULL WHERE receipt_id=OLD.id;
        END""")
    return bool(db.execute("INSERT OR IGNORE INTO schema_migrations VALUES(?,?)",(VERSION,objectives.now())).rowcount)

def installed(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='brain_dispatch'").fetchone())

def domain(tool):
    if tool.startswith("desktop"):return "desktop"
    if tool.startswith(("fs_","sandbox_","repository_","run_","code_")):return "filesystem"
    if tool.startswith(("notion_","project_task_","workload_")):return "calendar"
    if tool.startswith("mail_"):return "mail"
    if tool.startswith("messages_"):return "messaging"
    if tool.startswith("github_"):return "github"
    if tool.startswith("daily_updates_"):return "automation"
    if tool.startswith("memory_"):return "memory"
    return "other"

def canonical(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False)

def compatible(db,goal,session):
    return bool(goal and session and db.execute("""SELECT 1 FROM brain_objectives o
        WHERE o.id=? AND (o.session_id=? OR EXISTS(SELECT 1 FROM brain_objective_streams s
          WHERE s.objective_id=o.id AND s.session_id=?))""",(goal,session,session)).fetchone())

def blockers(db,goal):
    if not installed(db):return []
    return [r[0] for r in db.execute("""SELECT d.requires_id FROM brain_objective_dependencies d
        JOIN brain_objectives o ON o.id=d.requires_id WHERE d.objective_id=? AND o.state!='completed'
        ORDER BY d.requires_id""",(goal,))]

def configure(db,goal,version,priority,dependencies):
    if type(priority) is not int or not -10<=priority<=10 or len(dependencies)>50:raise ValueError("Invalid objective policy")
    if not db.execute("SELECT 1 FROM brain_objectives WHERE id=? AND version=? AND state IN ('active','paused','blocked')",(goal,version)).fetchone():raise ValueError("Objective revision changed or is terminal")
    deps=list(dict.fromkeys(dependencies))
    if goal in deps:raise ValueError("Self dependency")
    for dep in deps:
        if not db.execute("SELECT 1 FROM brain_objectives WHERE id=?",(dep,)).fetchone():raise ValueError("Unknown dependency")
        cycle=db.execute("""WITH RECURSIVE upstream(id) AS (
           SELECT ? UNION SELECT d.requires_id FROM brain_objective_dependencies d JOIN upstream u ON d.objective_id=u.id
        ) SELECT 1 FROM upstream WHERE id=?""",(dep,goal)).fetchone()
        if cycle:raise ValueError("Dependency cycle")
    if db.execute("UPDATE brain_objectives SET version=version+1,updated_at=? WHERE id=? AND version=?",(objectives.now(),goal,version)).rowcount!=1:raise ValueError("Objective revision changed")
    db.execute("INSERT OR REPLACE INTO brain_objective_policy VALUES(?,?)",(goal,priority))
    db.execute("DELETE FROM brain_objective_dependencies WHERE objective_id=?",(goal,))
    db.executemany("INSERT INTO brain_objective_dependencies VALUES(?,?)",[(goal,d) for d in deps])
    return version+1

def policy(db,goal):
    if not installed(db):return {}
    from .graph import query_rows
    p=db.execute("SELECT priority FROM brain_objective_policy WHERE objective_id=?",(goal,)).fetchone()
    return {"priority":p[0] if p else 0,"dependencies":[r[0] for r in db.execute("SELECT requires_id FROM brain_objective_dependencies WHERE objective_id=?",(goal,))],
            "blocked_by":blockers(db,goal),"criteria":query_rows(db,"SELECT * FROM brain_objective_criteria WHERE objective_id=? ORDER BY rowid",(goal,))}

def ready(db,session=None):
    goals=objectives.list_goals(db,session,active_only=True,limit=100)
    return sorted(goals,key=lambda g:(bool(g.get("blocked_by")) or g["state"]=="blocked",-g.get("priority",0),g["created_at"],g["id"]))

# Exact readback only. Scope must be explicit and stable across provider changes.
# Avoid implicit calendar destination/account selectors, external content and
# arbitrary model-defined code. Add further typed readbacks as connectors expose
# stable resource IDs.
READBACK={"fs_read":("path",{"sha256"}),"sandbox_read":("filename",{"sha256"})}

def add_criterion(db,goal,version,tool,args,field,expected):
    import uuid,re
    from ..agent import tools
    if tool not in READBACK or tools.TOOLS[tool]["mutating"]:raise ValueError("Unsupported stable readback")
    key,fields=READBACK[tool]
    clean=tools.validate_args(tool,args)
    if not isinstance(clean.get(key),str) or not clean[key] or field not in fields:raise ValueError("Exact resource and supported field required")
    if field=="sha256" and (not isinstance(expected,str) or not re.fullmatch(r"[0-9a-f]{64}",expected)):raise ValueError("Expected SHA-256 must be lowercase hexadecimal")
    if db.execute("UPDATE brain_objectives SET version=version+1,updated_at=? WHERE id=? AND version=? AND state IN ('active','paused','blocked')",(objectives.now(),goal,version)).rowcount!=1:raise ValueError("Objective revision changed")
    identifier=uuid.uuid4().hex
    db.execute("INSERT INTO brain_objective_criteria(id,objective_id,tool,args_json,field,expected_json) VALUES(?,?,?,?,?,?)",(identifier,goal,tool,canonical(clean),field,canonical(expected)))
    return identifier

@contextmanager
def scope(resolution=None,goal=None,session=None):
    existing=ACTIVE.get()
    if resolution is not None:
        value=(resolution.objective_id,resolution.session_id,resolution.operation_mode,resolution)
    elif goal:
        value=(goal,session,"unknown",None)
    else:value=existing
    token=ACTIVE.set(value)
    try:yield value
    finally:ACTIVE.reset(token)

def resolved_plan(fn):
    """Common entry for standalone, remote, scheduled and chat planners."""
    sig=signature(fn)
    @wraps(fn)
    def run(*args,**kwargs):
        bound=sig.bind_partial(*args,**kwargs)
        res=bound.arguments.get("brain_resolution")
        if res is None:
            from .context import resolve
            message=bound.arguments["message"]
            unattended=bool(bound.arguments.get("unattended"))
            res=resolve(message,message,bound.arguments.get("session_id") or "",use_memory=not unattended,ephemeral=unattended)
            bound.arguments["brain_resolution"]=res
            if "recalled_context" in sig.parameters:
                bound.arguments["recalled_context"]=(bound.arguments.get("recalled_context") or "")+"\n"+res.prompt(2500)
        with scope(res):return fn(*bound.args,**bound.kwargs)
    return run

def approved_plan(fn):
    @wraps(fn)
    def run(proposal_id,*args,**kwargs):
        from ..runtime.db import connect
        with closing(connect()) as db:
            row=db.execute("""SELECT l.objective_id,p.session_id FROM brain_objective_checkpoints l
                JOIN agent_proposals p ON p.id=l.proposal_id WHERE p.id=?""",(proposal_id,)).fetchone()
        if row:
            with scope(goal=row[0],session=row[1]):return fn(proposal_id,*args,**kwargs)
        return fn(proposal_id,*args,**kwargs)
    return run

def open_dispatch(db,rid,tool,session,mutating):
    current=ACTIVE.get()
    if not current or current[1]!=session or not installed(db) or not compatible(db,current[0],session):return
    goal=current[0]
    objectives.link(db,goal,"receipt",rid)
    db.execute("INSERT OR IGNORE INTO brain_dispatch VALUES(?,?,?,?)",(rid,goal,domain(tool),int(mutating)))

def before_dispatch(db,rid,tool,mutating):
    """Called after ordinary grants/approval validation, before actual handler."""
    if not installed(db):return None
    current=ACTIVE.get()
    if current and current[2] in ("answer","read") and mutating and tool not in {"desktop_native_connect"}:
        return "Resolved operation is read/answer only; no mutation dispatched."
    row=db.execute("SELECT objective_id FROM brain_dispatch WHERE receipt_id=?",(rid,)).fetchone()
    if not row:return None
    goal=row[0]
    state=db.execute("SELECT state FROM brain_objectives WHERE id=?",(goal,)).fetchone()
    if not state or state[0] in progress.TERMINAL:return "Objective is terminal."
    if mutating and blockers(db,goal):return "Objective has unfinished dependencies."
    if mutating:
        # Any new mutation invalidates previously measured goal criteria.
        db.execute("UPDATE brain_objective_criteria SET receipt_id=NULL WHERE objective_id=?",(goal,))
        db.execute("DELETE FROM brain_goal_verifications WHERE objective_id=?",(goal,))
    return None

def observe(db,rid,tool,args,result,mutating):
    if not installed(db):return
    row=db.execute("SELECT objective_id FROM brain_dispatch WHERE receipt_id=?",(rid,)).fetchone()
    if not row:return
    goal=row[0]
    receipt=db.execute("SELECT outcome,verification FROM action_receipts WHERE id=?",(rid,)).fetchone()
    if not receipt or receipt[0]!="succeeded":
        progress.update_state(db,goal,"blocked")
        return
    if mutating or not result.get("ok") or not receipt[1]:return
    payload=result.get("result")
    if not isinstance(payload,dict):return
    try:arg_text=canonical(args)
    except (ValueError,TypeError):return
    for c in db.execute("""SELECT id,field,expected_json FROM brain_objective_criteria
        WHERE objective_id=? AND tool=? AND args_json=?""",(goal,tool,arg_text)).fetchall():
        try:matched=c[1] in payload and canonical(payload[c[1]])==c[2]
        except (ValueError,TypeError):matched=False
        db.execute("UPDATE brain_objective_criteria SET receipt_id=? WHERE id=?",(rid if matched else None,c[0]))
    n,verified=db.execute("SELECT COUNT(*),COUNT(receipt_id) FROM brain_objective_criteria WHERE objective_id=?",(goal,)).fetchone()
    if n and n==verified and not blockers(db,goal):
        db.execute("""INSERT OR IGNORE INTO brain_goal_verifications
           SELECT objective_id,receipt_id,'readback:'||id,? FROM brain_objective_criteria WHERE objective_id=?""",(objectives.now(),goal))
        progress.update_state(db,goal,"completed")

def recover(db):
    if not installed(db):return
    # No stale process lease can grant a write on restart.
    for row in db.execute("""SELECT DISTINCT d.objective_id FROM brain_dispatch d JOIN action_receipts r
        ON r.id=d.receipt_id WHERE r.outcome='running' AND d.mutating=1"""):
        progress.update_state(db,row[0],"blocked")

@contextmanager
def arbitration(tool):
    lock=_LOCKS[domain(tool)]
    acquired=lock.acquire(blocking=False)
    try:yield acquired
    finally:
        if acquired:lock.release()
