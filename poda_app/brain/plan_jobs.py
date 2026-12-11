"""Persistent, explicitly reviewed objective execution using canonical agent proposals.

A job is a one-shot approval for the exact immutable proposal, objective revision,
and deadline. No job grants file, connector, native, or execution access. Current
tool policies are rechecked at each dispatch. Expired/uncertain writes are never
replayed, and an executed proposal is not a completed objective.
"""
from contextlib import closing
from contextvars import ContextVar
from datetime import timedelta
import hashlib
import json
import uuid

from .scheduler import now, stamp, parse

VERSION="single-brain-reviewed-plan-scheduler-v1"
ACTIVE_PLAN=ContextVar("brain_scheduled_plan_lease",default=None)
# Delayed native/foreground, arbitrary code, messaging, destructive and
# account-changing operations require a fresh interactive approval instead.
SCHEDULED_WRITES=frozenset({"sandbox_write","fs_write","fs_edit","notion_calendar_create",
                            "notion_calendar_update"})
SCHEDULED_READS=frozenset({"fs_read","sandbox_read","fs_list","sandbox_list","notion_calendar_read",
                           "github_read_file","project_manager_detail"})

def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS brain_plan_jobs(
        proposal_id TEXT PRIMARY KEY REFERENCES agent_proposals(id) ON DELETE CASCADE,
        objective_id TEXT NOT NULL REFERENCES brain_objectives(id) ON DELETE CASCADE,
        objective_version INTEGER NOT NULL, contract_id TEXT NOT NULL, plan_hash TEXT NOT NULL,
        due_at TEXT NOT NULL, deadline TEXT NOT NULL, state TEXT NOT NULL
        CHECK(state IN ('queued','running','executed','blocked','cancelled')),
        lease_token TEXT, lease_until TEXT, last_result TEXT, updated_at TEXT NOT NULL)""")
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS brain_plan_jobs_one_active
        ON brain_plan_jobs(objective_id) WHERE state IN ('queued','running')""")
    return bool(db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(VERSION,stamp(now()))).rowcount)

def supported(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='brain_plan_jobs'").fetchone())

def _eligible(plan):
    steps=plan.get("steps",[])
    if plan.get("native") or not 1<=len(steps)<=20:raise ValueError("A bounded, non-native reviewed proposal is required")
    for step in steps:
        tool=step.get("tool");args=step.get("args")
        if not isinstance(args,dict) or step.get("foreground_required") or tool not in SCHEDULED_WRITES|SCHEDULED_READS:
            raise ValueError("This operation requires fresh interactive approval")
        if tool=="fs_write" and args.get("overwrite"):
            raise ValueError("Schedule a hash-bound fs_edit instead of an overwrite")
        if tool=="fs_edit" and not args.get("expected_sha256"):
            raise ValueError("Scheduled edits require a reviewed content hash")
        if tool.startswith("notion_calendar_") and not plan.get("calendar_binding"):
            raise ValueError("Calendar destination must be bound before scheduling")

def _proposal(db,pid):
    return db.execute("""SELECT p.session_id,p.status,p.plan_json,c.contract_id,c.plan_hash,c.objective_id,c.mode
        FROM agent_proposals p JOIN brain_proposal_contracts c ON c.proposal_id=p.id
        WHERE p.id=?""",(pid,)).fetchone()

def configure(db,goal,version,pid,due_at,deadline,confirm):
    if not confirm:raise ValueError("Review the exact plan and explicitly authorize its scheduled execution")
    due=parse(due_at);end=parse(deadline);current=now()
    if end<due or end<=current or end-current>timedelta(days=30):
        raise ValueError("Schedule requires an unexpired deadline within 30 days")
    objective=db.execute("SELECT version,state FROM brain_objectives WHERE id=?",(goal,)).fetchone()
    if not objective or tuple(objective)!=(version,"active"):raise ValueError("Objective revision or state changed")
    p=_proposal(db,pid)
    if not p or p[1]!="pending" or p[5]!=goal or p[6]!="mutate" or hashlib.sha256(p[2].encode()).hexdigest()!=p[4]:
        raise ValueError("Choose an immutable pending proposal belonging to this objective")
    if not p[0] or p[0].startswith("daily-"):raise ValueError("Use the existing daily automation policy for unattended sessions")
    from .execution import proposal_revision
    if proposal_revision(db,pid,goal)!=version:raise ValueError("Proposal must match the reviewed objective revision")
    _eligible(json.loads(p[2]))
    if db.execute("SELECT 1 FROM brain_plan_jobs WHERE proposal_id=?",(pid,)).fetchone():
        raise ValueError("A proposal can be scheduled only once; prepare a new reviewed plan")
    if db.execute("SELECT 1 FROM brain_plan_jobs WHERE objective_id=? AND state IN ('queued','running')",(goal,)).fetchone():
        raise ValueError("Cancel the other scheduled plan first")
    db.execute("INSERT INTO brain_plan_jobs VALUES(?,?,?,?,?,?,?,'queued',NULL,NULL,NULL,?)",
        (pid,goal,version,p[3],p[4],stamp(due),stamp(end),stamp(current)))

def status(db,goal):
    if not supported(db):return []
    return [dict(r) for r in db.execute("SELECT * FROM brain_plan_jobs WHERE objective_id=? ORDER BY updated_at DESC LIMIT 20",(goal,))]

def cancel(db,goal,pid):
    db.execute("""UPDATE brain_plan_jobs SET state='cancelled',lease_token=NULL,lease_until=NULL,updated_at=?
        WHERE objective_id=? AND proposal_id=? AND state IN ('queued','running')""",(stamp(now()),goal,pid))

def reap(db,clock=None):
    current=clock or now();t=stamp(current)
    # Never repeat an interrupted write, even if a crash preceded receipt creation.
    db.execute("""UPDATE brain_plan_jobs SET state='blocked',lease_token=NULL,lease_until=NULL,
        last_result='Interrupted plan; inspect effects and prepare a new proposal',updated_at=?
        WHERE state='running' AND lease_until<=?""",(t,t))
    db.execute("""UPDATE brain_plan_jobs SET state='blocked',last_result='Objective, deadline or proposal changed',updated_at=?
        WHERE state='queued' AND (deadline<? OR NOT EXISTS(
            SELECT 1 FROM brain_objectives o JOIN agent_proposals p ON p.id=brain_plan_jobs.proposal_id
            JOIN brain_proposal_contracts c ON c.proposal_id=p.id
            WHERE o.id=brain_plan_jobs.objective_id AND o.version=brain_plan_jobs.objective_version AND o.state='active'
            AND p.status='pending' AND c.contract_id=brain_plan_jobs.contract_id
            AND c.plan_hash=brain_plan_jobs.plan_hash))""",(t,t))
def claim(db,clock=None,*,identifier=None):
    reap(db,clock)
    current=clock or now();t=stamp(current)
    row=db.execute("""SELECT j.* FROM brain_plan_jobs j
        LEFT JOIN brain_objective_policy p ON p.objective_id=j.objective_id
        WHERE j.state='queued' AND j.due_at<=? AND (? IS NULL OR j.proposal_id=?) AND NOT EXISTS(
        SELECT 1 FROM brain_objective_requirements d JOIN brain_objectives o ON o.id=d.requires_id
        WHERE d.objective_id=j.objective_id AND o.state!='completed')
        ORDER BY j.deadline,COALESCE(p.priority,0) DESC,j.due_at,j.proposal_id LIMIT 1""",(t,identifier,identifier)).fetchone()
    if not row:return None
    job=dict(row);token=uuid.uuid4().hex
    db.execute("""UPDATE brain_plan_jobs SET state='running',lease_token=?,lease_until=?,updated_at=?
       WHERE proposal_id=? AND state='queued'""",(token,stamp(current+timedelta(minutes=15)),t,job["proposal_id"]))
    return {**job,"lease_token":token}

def assert_lease(db,job,clock=None):
    t=stamp(clock or now())
    row=db.execute("""SELECT j.contract_id,j.plan_hash,p.plan_json,p.status
        FROM brain_plan_jobs j JOIN brain_objectives o ON o.id=j.objective_id
        JOIN agent_proposals p ON p.id=j.proposal_id JOIN brain_proposal_contracts c ON c.proposal_id=p.id
        WHERE j.proposal_id=? AND j.objective_id=? AND j.objective_version=? AND j.lease_token=?
        AND j.state='running' AND j.lease_until>? AND j.deadline>=?
        AND o.state='active' AND o.version=j.objective_version
        AND c.contract_id=j.contract_id AND c.plan_hash=j.plan_hash
        AND p.status IN ('pending','running') AND NOT EXISTS(
          SELECT 1 FROM brain_objective_requirements d JOIN brain_objectives upstream ON upstream.id=d.requires_id
          WHERE d.objective_id=j.objective_id AND upstream.state!='completed')""",
        (job["proposal_id"],job["objective_id"],job["objective_version"],job["lease_token"],t,t)).fetchone()
    if (not row or row[0]!=job["contract_id"] or row[1]!=job["plan_hash"]
        or hashlib.sha256(row[2].encode()).hexdigest()!=row[1]):
        raise ValueError("Scheduled plan lease, objective or immutable proposal is no longer valid")

def finish(db,job,executed,reason):
    t=stamp(now())
    row=db.execute("""SELECT j.lease_until,j.deadline,o.version,o.state
      FROM brain_plan_jobs j JOIN brain_objectives o ON o.id=j.objective_id
      WHERE j.proposal_id=? AND j.state='running' AND j.lease_token=?""",
      (job["proposal_id"],job["lease_token"])).fetchone()
    if not row:return
    if not row[0] or row[0]<=t or row[1]<t or row[2]!=job["objective_version"] or row[3]!="active":
        executed=False
        reason="Plan authority expired or objective changed; inspect effects before preparing another plan"
    db.execute("""UPDATE brain_plan_jobs SET state=?,last_result=?,lease_token=NULL,lease_until=NULL,updated_at=?
      WHERE proposal_id=? AND state='running' AND lease_token=?""",
      ("executed" if executed else "blocked",reason,t,job["proposal_id"],job["lease_token"]))

def run_claimed(job):
    from .progression import require_worker
    require_worker("plan",job)
    from ..runtime.db import connect
    from ..agent import orchestrator
    token=ACTIVE_PLAN.set(job)
    try:
        with closing(connect()) as db:
            assert_lease(db,job)
            _eligible(json.loads(_proposal(db,job["proposal_id"])[2]))
        result=orchestrator.approve(job["proposal_id"])
        executed=result["status"]=="executed"
        reason="Proposal executed; independent objective verification still required" if executed else "Execution blocked or uncertain; inspect receipts"
    except Exception:
        executed=False;reason="Execution unavailable or uncertain; inspect receipts before preparing another plan"
    finally:
        ACTIVE_PLAN.reset(token)
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        finish(db,job,executed,reason)


def tick():
    from . import progression
    return progression.tick(kind="plan")
