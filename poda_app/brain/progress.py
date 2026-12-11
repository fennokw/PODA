"""Durable objective progress derived from actual proposals and receipts.

No generic successful submission proves the user's overall goal. Terminal
verification is an explicit typed result from a supported verifier.
"""
from datetime import datetime,timezone
import json
VERSION="single-brain-progress-v1"
TERMINAL={"completed","cancelled","superseded"}

def now():return datetime.now(timezone.utc).isoformat()

def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS brain_steps(
       proposal_id TEXT NOT NULL REFERENCES agent_proposals(id) ON DELETE CASCADE,
       ordinal INTEGER NOT NULL, objective_id TEXT NOT NULL REFERENCES brain_objectives(id) ON DELETE CASCADE,
       tool TEXT NOT NULL, state TEXT NOT NULL, receipt_id TEXT REFERENCES action_receipts(id) ON DELETE SET NULL,
       PRIMARY KEY(proposal_id,ordinal))""")
    db.execute("CREATE INDEX IF NOT EXISTS brain_steps_goal ON brain_steps(objective_id,state)")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_goal_verifications(
       objective_id TEXT NOT NULL REFERENCES brain_objectives(id) ON DELETE CASCADE,
       receipt_id TEXT NOT NULL REFERENCES action_receipts(id) ON DELETE CASCADE,
       criterion TEXT NOT NULL, recorded_at TEXT NOT NULL, PRIMARY KEY(objective_id,receipt_id))""")
    return bool(db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(VERSION,now())).rowcount)

def supported(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='brain_steps'").fetchone())

def update_state(db,goal,state):
    old=db.execute("SELECT state,version FROM brain_objectives WHERE id=?",(goal,)).fetchone()
    changed=db.execute("""UPDATE brain_objectives SET state=?,version=version+1,updated_at=?
       WHERE id=? AND state IN ('active','paused','blocked') AND state!=?""",(state,now(),goal,state)).rowcount
    if changed and state=="blocked" and old and old[0]=="active":
        from .progression import internal_block
        internal_block(db,goal,old[1],old[1]+1)

def reconcile(db,proposal):
    if not supported(db):return
    row=db.execute("""SELECT p.status,p.plan_json,p.receipt_ids_json,l.objective_id FROM agent_proposals p
       JOIN brain_objective_checkpoints l ON l.proposal_id=p.id WHERE p.id=?""",(proposal,)).fetchone()
    if not row:return
    status,raw,raw_ids,goal=row
    plan=json.loads(raw or "{}");ids=json.loads(raw_ids or "[]")
    any_uncertain=False
    for i,step in enumerate(plan.get("steps",[])):
        rid=ids[i] if i<len(ids) else None
        rc=db.execute("SELECT outcome,verification FROM action_receipts WHERE id=?",(rid,)).fetchone() if rid else None
        state="pending"
        if rc:
            outcome,verification=rc
            if outcome=="succeeded":
                state="observed" # success is not a verified final effect
            elif outcome=="blocked":state="blocked"
            elif outcome in {"running","submitted"}:state="dispatched"
            else:state="uncertain"
        elif status in {"interrupted","failed"}:state="uncertain"
        elif status=="rejected":state="cancelled"
        any_uncertain|=state in {"uncertain","blocked"}
        db.execute("""INSERT INTO brain_steps VALUES(?,?,?,?,?,?)
          ON CONFLICT(proposal_id,ordinal) DO UPDATE SET state=excluded.state,receipt_id=excluded.receipt_id""",
          (proposal,i,goal,step.get("tool","unknown"),state,rid if rc else None))
    revision=db.execute("""SELECT v.objective_version,o.version FROM brain_proposal_revisions v
        JOIN brain_objectives o ON o.id=? WHERE v.proposal_id=?""",(goal,proposal)).fetchone()
    # Reconcile historical step evidence, but never block or pause a newer user revision.
    if revision and revision[0]!=revision[1]:return
    if status in {"failed","interrupted"} or any_uncertain:update_state(db,goal,"blocked")
    elif status=="rejected":update_state(db,goal,"paused")
    # A proposal lifecycle update is not user authorization to resume a paused goal.

def verified_goal(db,goal,criterion,receipt_id):
    """Only supported deterministic end-state verifiers may call this.
    The user-facing confirmation API remains a separate explicit authority."""
    from ..agent.verification_capabilities import terminal_tool
    expected=terminal_tool(criterion)
    if not supported(db) or not expected:return False
    from . import outcomes
    if not outcomes.terminal_proven(db,receipt_id,criterion) or outcomes.unresolved(db,goal):return False
    from .execution import blockers,installed,fresh_observation
    if not installed(db) or blockers(db,goal) or not fresh_observation(db,goal,receipt_id):return False
    from .planning import has_unfinished
    if has_unfinished(db,goal):return False
    if db.execute("SELECT 1 FROM brain_objective_criteria WHERE objective_id=?",(goal,)).fetchone():return False
    if db.execute("""SELECT 1 FROM brain_objective_checkpoints c JOIN agent_proposals p ON p.id=c.proposal_id
        WHERE c.objective_id=? AND p.status IN ('pending','running')""",(goal,)).fetchone():return False
    rc=db.execute("""SELECT r.tool,r.outcome,r.verification FROM action_receipts r
       JOIN brain_objective_receipts l ON l.receipt_id=r.id WHERE l.objective_id=? AND r.id=?""",(goal,receipt_id)).fetchone()
    if not rc or rc[0]!=expected or rc[1]!="succeeded" or not rc[2]:return False
    db.execute("INSERT OR IGNORE INTO brain_goal_verifications VALUES(?,?,?,?)",(goal,receipt_id,criterion,now()))
    update_state(db,goal,"completed")
    return True

def details(db,goal):
    if not supported(db):return {}
    from .graph import query_rows
    steps=query_rows(db,"SELECT proposal_id,ordinal,tool,state,receipt_id FROM brain_steps WHERE objective_id=? ORDER BY rowid",(goal,))
    return {"steps":steps,"verification":query_rows(db,"SELECT receipt_id,criterion,recorded_at FROM brain_goal_verifications WHERE objective_id=?",(goal,))}
