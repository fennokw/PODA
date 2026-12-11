"""Persistent goal identity linked to real proposal and receipt state.

An objective's user-confirmed lifecycle is distinct from execution receipts.
An executed proposal is NOT proof of goal completion. No objective is a grant.
"""
from __future__ import annotations
from contextlib import closing
from datetime import datetime, timezone
import re
import json

VERSION="single-brain-objectives-v1"
SCHEMA=(
    """CREATE TABLE IF NOT EXISTS brain_objectives (
       id TEXT PRIMARY KEY REFERENCES brain_events(id), session_id TEXT NOT NULL,
       state TEXT NOT NULL CHECK(state IN ('active','paused','blocked','completed','cancelled','superseded')),
       version INTEGER NOT NULL DEFAULT 1, updated_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS brain_objective_events (
       objective_id TEXT NOT NULL REFERENCES brain_objectives(id) ON DELETE CASCADE,
       event_id TEXT NOT NULL REFERENCES brain_events(id), PRIMARY KEY(objective_id,event_id))""",
    """CREATE TABLE IF NOT EXISTS brain_objective_checkpoints (
       objective_id TEXT NOT NULL REFERENCES brain_objectives(id) ON DELETE CASCADE,
       proposal_id TEXT NOT NULL UNIQUE REFERENCES agent_proposals(id) ON DELETE CASCADE,
       PRIMARY KEY(objective_id,proposal_id))""",
    """CREATE TABLE IF NOT EXISTS brain_objective_receipts (
       objective_id TEXT NOT NULL REFERENCES brain_objectives(id) ON DELETE CASCADE,
       receipt_id TEXT NOT NULL UNIQUE REFERENCES action_receipts(id) ON DELETE CASCADE,
       PRIMARY KEY(objective_id,receipt_id))""",
    """CREATE TABLE IF NOT EXISTS brain_objective_streams (
       objective_id TEXT NOT NULL REFERENCES brain_objectives(id) ON DELETE CASCADE,
       session_id TEXT NOT NULL, PRIMARY KEY(objective_id,session_id))""",
    "CREATE INDEX IF NOT EXISTS brain_objective_session ON brain_objectives(session_id,state,updated_at)",
    """CREATE TRIGGER IF NOT EXISTS brain_objective_forget AFTER UPDATE OF state ON brain_events
       WHEN NEW.state='deleted' BEGIN
       DELETE FROM brain_objectives WHERE id=NEW.id;
       DELETE FROM brain_objective_events WHERE event_id=NEW.id;
       END""",
)
TRANSITIONS={
    "active":{"paused","blocked","completed","cancelled","superseded"},
    "paused":{"active","blocked","completed","cancelled","superseded"},
    "blocked":{"active","paused","completed","cancelled","superseded"},
    "completed":set(),"cancelled":set(),"superseded":set(),
}
NATURAL_RESUME=re.compile(r"^\s*(?:please\s+)?(?:finish|resume|continue|pick up)\s+(?:what|the (?:thing|task|work))\b.*\b(?:before|earlier|yesterday|unfinished|working on)\b",re.I|re.S)


def now():
    return datetime.now(timezone.utc).isoformat()


def install(db):
    for stmt in SCHEMA:
        db.execute(stmt)
    result=db.execute("INSERT OR IGNORE INTO schema_migrations(version,applied_at) VALUES (?,?)",(VERSION,now()))
    return bool(result.rowcount)


def begin(db, event_id, session_id):
    if not event_id:
        return None
    event=db.execute("SELECT role,state,stream_id FROM brain_events WHERE id=?",(event_id,)).fetchone()
    if not event or event[0]!="user" or event[1]=="deleted" or event[2]!="session:"+session_id:
        return None
    db.execute("INSERT OR IGNORE INTO brain_objectives(id,session_id,state,updated_at) VALUES (?,?,'active',?)",(event_id,session_id,now()))
    db.execute("INSERT OR IGNORE INTO brain_objective_streams VALUES (?,?)",(event_id,session_id))
    attach(db,event_id,event_id)
    return event_id


def attach(db, objective_id,event_id):
    if not objective_id or not event_id:
        return
    db.execute("""INSERT OR IGNORE INTO brain_objective_events
        SELECT o.id,e.id FROM brain_objectives o JOIN brain_events e ON e.id=?
        WHERE o.id=? AND (e.stream_id='session:'||o.session_id OR EXISTS(SELECT 1 FROM brain_objective_streams s WHERE s.objective_id=o.id AND e.stream_id='session:'||s.session_id)) AND e.state!='deleted'""",(event_id,objective_id))


def link(db, objective_id, kind, source_id):
    if not objective_id or not source_id:
        return
    if kind=="proposal":
        db.execute("""INSERT OR IGNORE INTO brain_objective_checkpoints
             SELECT o.id,p.id FROM brain_objectives o JOIN agent_proposals p ON p.id=?
             WHERE o.id=? AND (o.session_id=p.session_id OR EXISTS(SELECT 1 FROM brain_objective_streams s WHERE s.objective_id=o.id AND s.session_id=p.session_id))""",(source_id,objective_id))
        from .progress import reconcile
        reconcile(db,source_id)
    elif kind=="receipt":
        db.execute("""INSERT OR IGNORE INTO brain_objective_receipts
             SELECT o.id,r.id FROM brain_objectives o JOIN action_receipts r ON r.id=?
             WHERE o.id=? AND (o.session_id=r.session_id OR EXISTS(SELECT 1 FROM brain_objective_streams s WHERE s.objective_id=o.id AND s.session_id=r.session_id))""",(source_id,objective_id))
    else:
        raise ValueError("Unsupported evidence type")


def by_proposal(db,pid):
    found=db.execute("SELECT objective_id FROM brain_objective_checkpoints WHERE proposal_id=?",(pid,)).fetchone()
    return found[0] if found else None


def list_goals(db,session_id=None,active_only=False,limit=30):
    from .graph import query_rows
    result=query_rows(db,"""SELECT o.*,e.content AS goal,e.occurred_at AS created_at
        FROM brain_objectives o JOIN brain_experience_view e ON e.id=o.id
        WHERE e.state!='deleted' AND (? IS NULL OR o.session_id=? OR EXISTS(SELECT 1 FROM brain_objective_streams s WHERE s.objective_id=o.id AND s.session_id=?))
        AND (?=0 OR o.state IN ('active','paused','blocked'))
        ORDER BY o.updated_at DESC LIMIT ?""",(session_id,session_id,session_id,int(active_only),max(1,min(100,limit))))
    for o in result:
        o["checkpoints"]=query_rows(db,"""SELECT p.id,p.status,p.created_at
            FROM brain_objective_checkpoints l JOIN agent_proposals p ON p.id=l.proposal_id
            WHERE l.objective_id=? ORDER BY p.rowid DESC LIMIT 20""",(o["id"],))
        o["receipts"]=query_rows(db,"""SELECT r.id,r.tool,r.outcome,r.verification
            FROM action_receipts r WHERE r.id IN (
               SELECT receipt_id FROM brain_objective_receipts WHERE objective_id=?
               UNION SELECT j.value FROM brain_objective_checkpoints l JOIN agent_proposals p ON p.id=l.proposal_id
               JOIN json_each(CASE WHEN json_valid(p.receipt_ids_json) THEN p.receipt_ids_json ELSE '[]' END) j
               WHERE l.objective_id=?)
            ORDER BY r.started_at DESC LIMIT 30""",(o["id"],o["id"]))
        from .progress import details
        o.update(details(db,o["id"]))
        from .planning import details as planning_details
        o.update(planning_details(db,o["id"]))
        from .execution import policy
        o.update(policy(db,o["id"]))
        o["completion_basis"]=("verified_readback" if o.get("verification") else "user_recorded") if o["state"]=="completed" else None
    return result


def transition(db,objective_id,expected,state):
    row=db.execute("SELECT state,version FROM brain_objectives WHERE id=?",(objective_id,)).fetchone()
    if not row:
        raise KeyError("Objective not found")
    if row[1]!=expected:
        raise ValueError("Objective revision changed; refresh before editing")
    if state not in TRANSITIONS.get(row[0],set()):
        raise ValueError("Invalid objective transition")
    if state=="completed":
        from .execution import blockers
        if blockers(db,objective_id):
            raise ValueError("Complete required objectives first")
    updated=db.execute("UPDATE brain_objectives SET state=?,version=version+1,updated_at=? WHERE id=? AND version=?",(state,now(),objective_id,expected))
    if updated.rowcount!=1:
        raise ValueError("Objective revision changed")
    return expected+1


def refresh_native(db,goal,session_id):
    """Extract identity, never an executable step or old ticket.
    Cross-chat/uncertain native work can only enter a new observation flow."""
    from ..agent import native_routing
    from .execution import installed
    if not installed(db):return None
    label=native_routing.literal_application_label(goal["goal"])
    bundle=""
    for cp in goal["checkpoints"]:
        row=db.execute("""SELECT p.plan_json,c.plan_hash,p.receipt_ids_json,c.request_id,c.contract_id,c.session_id
            FROM agent_proposals p JOIN brain_proposal_contracts c ON c.proposal_id=p.id
            WHERE p.id=? AND c.objective_id=? AND p.status='executed'""",(cp["id"],goal["id"])).fetchone()
        import hashlib
        if not row or hashlib.sha256(row[0].encode()).hexdigest()!=row[1]:continue
        try:plan=json.loads(row[0]);receipt_ids=json.loads(row[2])
        except (ValueError,TypeError):continue
        if not plan.get("native"):continue
        # Only a successful, exact claimed connection can establish prior app
        # identity. A pending/forged proposal is not a historical observation.
        from .execution import args_hash
        if not row[3] or not db.execute("SELECT 1 FROM brain_events WHERE id=? AND role='user' AND state!='deleted'",(row[3],)).fetchone():continue
        for step in plan.get("steps",[]):
            if step.get("tool")=="desktop_native_connect":
                args=step.get("args",{})
                candidate=str(args.get("label") or "").split(" — ",1)[0].strip()
                identity=str(args.get("bundle") or "")
                if candidate and identity and identity not in native_routing.TCC_BUNDLES and any(db.execute("""SELECT 1 FROM brain_dispatch_contracts d JOIN action_receipts r ON r.id=d.receipt_id
                    WHERE r.id=? AND d.objective_id=? AND d.tool='desktop_native_connect' AND d.args_hash=?
                    AND d.state='dispatched' AND d.contract_id=? AND d.session_id=? AND d.request_id=? AND d.origin='approved' AND d.mutating=1 AND r.outcome='succeeded' AND coalesce(r.verification,'')!=''""",(rid,goal["id"],args_hash(args),row[4],row[5],row[3])).fetchone() for rid in receipt_ids):
                    label,bundle=candidate,identity
                    break
        if bundle:break
    if not label or not bundle:return None
    db.execute("INSERT OR IGNORE INTO brain_objective_streams VALUES (?,?)",(goal["id"],session_id))
    return {"objective_id":goal["id"],"goal":"Inspect the current state in "+label,
            "target_label":label,"target_bundle":bundle,"refresh_only":True}

def explicit_selection(query):
    match=re.fullmatch(r"\s*(?:please\s+)?resume objective ([a-zA-Z0-9_-]{1,100})\s*[.!]?\s*",query or "",re.I)
    return match.group(1) if match else None


def resume_candidate(db,session_id,query,clock=None,selected=None,*,resolved_only=False):
    """Only explicit resumptions and an unambiguous scoped goal.

    Never replay an old mutation. For a verified checkpoint return the existing
    continuation ID, not its executable arguments. Unknown effects require review.
    """
    explicit_resume=bool(re.match(r"^\s*(?:please\s+)?(?:resume|continue|finish|pick up|retry)\b",query or "",re.I))
    exact=None if resolved_only else explicit_selection(query)
    if exact:selected=[exact]
    if resolved_only and len(selected or [])!=1:return {"block":"Choose one unfinished objective in Brain before continuing; no action was repeated."}
    if not session_id or (not NATURAL_RESUME.search(query or "") and not selected): 
        return None
    from .graph import temporal_scope
    scope=None if resolved_only else temporal_scope(query,clock)
    cross=bool(exact or selected or scope or re.search(r'\b(?:another|other|previous) chat\b',query,re.I))
    goals=list_goals(db,None if cross else session_id,active_only=True,limit=100)
    if scope:
        goals=[g for g in goals if db.execute("""SELECT 1 FROM brain_objective_events l JOIN brain_events e ON e.id=l.event_id
             WHERE l.objective_id=? AND e.state!='deleted' AND julianday(e.occurred_at)>=julianday(?) AND julianday(e.occurred_at)<julianday(?) LIMIT 1""",
             (g["id"],*scope)).fetchone()]
    if selected:
        goals=[g for g in goals if g["id"] in selected]
    if len(goals)!=1:
        return {"block":"Choose one unfinished objective in Brain before continuing; no action was repeated.","choices":[{"id":g["id"],"goal":g["goal"],"state":g["state"]} for g in goals[:12]]}
    goal=goals[0]
    from . import planning
    # Generalized plans may resume across chats using durable observations.
    # Native windows and uncertain/legacy effects retain their refresh fence.
    if goal["state"] in {"active","paused"} and (goal["session_id"]!=session_id or not goal["checkpoints"]) and not any(r["tool"].startswith("desktop_") for r in goal["receipts"]) and planning.resumable(db,goal["id"]):
        if goal["state"]=="paused":transition(db,goal["id"],goal["version"],"active")
        db.execute("INSERT OR IGNORE INTO brain_objective_streams VALUES (?,?)",(goal["id"],session_id))
        return {"objective_id":goal["id"],"goal":goal["goal"],"resume_plan":True}
    if goal["state"]=="blocked" and explicit_resume:
        from . import outcomes
        if outcomes.resume_ready(db,goal["id"]):
            transition(db,goal["id"],goal["version"],"active")
            db.execute("INSERT OR IGNORE INTO brain_objective_streams VALUES (?,?)",(goal["id"],session_id))
            return {"objective_id":goal["id"],"goal":goal["goal"],"resume_plan":True}
    if goal["state"]=="blocked" or (goal["checkpoints"] and goal["session_id"]!=session_id):
        return refresh_native(db,goal,session_id) or {"block":"This objective needs fresh state verification. Review its evidence in Brain before resuming."}
    if goal["checkpoints"]:
        latest=goal["checkpoints"][0]
        pid=latest["id"]
        if latest["status"]!="executed" or db.execute("""SELECT 1 FROM agent_proposals
            WHERE session_id=? AND json_valid(plan_json) AND json_extract(plan_json,'$.continuation_of')=? AND status!='rejected'""",
            (session_id,pid)).fetchone():
            return refresh_native(db,goal,session_id) or {"block":"Review the latest proposal and its receipts before continuing; no action was repeated."}
        if not goal["receipts"] or any(r["outcome"]!="succeeded" or not r["verification"] or r["tool"] in {"desktop_native_point","desktop_native_action"} for r in goal["receipts"]):
            return refresh_native(db,goal,session_id) or {"block":"Previous action effects are uncertain. Inspect current state before continuing."}
        if goal["state"]=="paused":
            transition(db,goal["id"],goal["version"],"active")
        return {"objective_id":goal["id"],"proposal_id":pid}
    # A crash could have occurred before linking evidence: check the underlying
    # canonical execution records as well, conservatively refusing uncertain replay.
    for table,col in (("action_receipts","started_at"),("agent_proposals","created_at")):
        if db.execute(f"SELECT 1 FROM {table} WHERE session_id=? AND {col}>=? LIMIT 1",(goal["session_id"],goal["created_at"])).fetchone():
            return {"block":"Prior execution records exist. Review them before resuming this objective."}
    if not goal["goal"]:
        return {"block":"The original objective text is unavailable."}
    if goal["state"]=="paused":
        transition(db,goal["id"],goal["version"],"active")
    db.execute("INSERT OR IGNORE INTO brain_objective_streams VALUES (?,?)",(goal["id"],session_id))
    return {"objective_id":goal["id"],"goal":goal["goal"]}


def resume_resolved(db,res):
    """Resume only the objective selected by the canonical resolution."""
    if res.resolved_intent!="resume" or not res.history_allowed:return None
    if res.unresolved_references:
        return {"block":"Choose the exact unfinished objective; no action was repeated."}
    if not res.selected_objective_ids:
        if explicit_selection(res.original) or NATURAL_RESUME.search(res.original):
            return {"block":"Choose one unfinished objective in Brain before continuing; no action was repeated."}
        return None
    return resume_candidate(db,res.session_id,res.original,selected=res.selected_objective_ids,resolved_only=True)


def call(fn,*args,**kwargs):
    from ..runtime.db import connect
    with closing(connect()) as db,db:
        return fn(db,*args,**kwargs)
