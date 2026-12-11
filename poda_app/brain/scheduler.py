"""Opt-in persistent scheduler for reviewed readback only.

No autonomous mutation authority. A failed or interrupted verification may be
retried; a pending or uncertain mutation is never replayed by this worker.
"""
from contextlib import closing
from datetime import datetime,timezone,timedelta
import asyncio
import uuid

VERSION="single-brain-verification-scheduler-v1"

def now():return datetime.now(timezone.utc)

def stamp(value):return value.astimezone(timezone.utc).isoformat()

def parse(value):
    dt=datetime.fromisoformat(value.replace("Z","+00:00"))
    if dt.tzinfo is None:raise ValueError("Schedule requires an explicit timezone")
    return dt.astimezone(timezone.utc)

def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS brain_verification_jobs(
       objective_id TEXT PRIMARY KEY REFERENCES brain_objectives(id) ON DELETE CASCADE,
       objective_version INTEGER NOT NULL, due_at TEXT NOT NULL, deadline TEXT,
       interval_seconds INTEGER NOT NULL, max_attempts INTEGER NOT NULL,
       attempts INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL,
       lease_token TEXT, lease_until TEXT, last_result TEXT, updated_at TEXT NOT NULL)""")
    return bool(db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(VERSION,stamp(now()))).rowcount)

def configure(db,goal,version,due_at,deadline,interval,max_attempts,confirm):
    from . import execution
    if not confirm:raise ValueError("Explicit scheduling consent required")
    if not 60<=interval<=86400 or not 1<=max_attempts<=10:raise ValueError("Invalid bounded retry policy")
    due=parse(due_at);end=parse(deadline) if deadline else None
    if end and end<due:raise ValueError("Deadline precedes first attempt")
    row=db.execute("SELECT version,state FROM brain_objectives WHERE id=?",(goal,)).fetchone()
    if not row or row[0]!=version or row[1]!="active":raise ValueError("Only the current active objective may be scheduled")
    p=execution.policy(db,goal)
    if not p["criteria_sealed"] or not p["criteria"] or len(p["criteria"])>20:raise ValueError("Seal a bounded criterion set first")
    if any(c["tool"] not in execution.READBACK or c["tool"].startswith("desktop_") for c in p["criteria"]):raise ValueError("Fresh interactive authorization required")
    previous=db.execute("SELECT state FROM brain_verification_jobs WHERE objective_id=?",(goal,)).fetchone()
    if previous and previous[0]=="running":raise ValueError("Verification currently running")
    db.execute("""INSERT OR REPLACE INTO brain_verification_jobs
      VALUES (?,?,?,?,?,?,0,'queued',NULL,NULL,NULL,?)""",(goal,version,stamp(due),stamp(end) if end else None,interval,max_attempts,stamp(now())))

def cancel(db,goal):
    db.execute("""UPDATE brain_verification_jobs SET state='cancelled',lease_token=NULL,lease_until=NULL,updated_at=?
       WHERE objective_id=? AND state IN ('queued','running')""",(stamp(now()),goal))

def status(db,goal):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='brain_verification_jobs'").fetchone():return None
    row=db.execute("SELECT * FROM brain_verification_jobs WHERE objective_id=?",(goal,)).fetchone()
    return dict(row) if row else None

def reap(db,clock=None):
    current=stamp(clock or now())
    # Expired leases consume an attempt. Only readback can be retried.
    db.execute("""UPDATE brain_verification_jobs SET state=CASE WHEN attempts>=max_attempts THEN 'blocked' ELSE 'queued' END,
      lease_token=NULL,lease_until=NULL,last_result='Interrupted verification; no mutation replayed',updated_at=?
      WHERE state='running' AND lease_until<=?""",(current,current))
    db.execute("""UPDATE brain_verification_jobs SET state='blocked',last_result='Objective revision or eligibility changed',updated_at=?
      WHERE state='queued' AND NOT EXISTS(SELECT 1 FROM brain_objectives o WHERE o.id=objective_id AND o.version=objective_version AND o.state='active')""",(current,))
    db.execute("""UPDATE brain_verification_jobs SET state='blocked',last_result='Deadline or attempt budget exhausted',updated_at=?
      WHERE state='queued' AND (attempts>=max_attempts OR (deadline IS NOT NULL AND deadline<?))""",(current,current))
def claim(db,clock=None,*,identifier=None):
    """Called under BEGIN IMMEDIATE; one lease per job, bounded attempts."""
    reap(db,clock)
    current=stamp(clock or now())
    row=db.execute("""SELECT j.* FROM brain_verification_jobs j
      LEFT JOIN brain_objective_policy p ON p.objective_id=j.objective_id
      WHERE j.state='queued' AND j.due_at<=? AND (? IS NULL OR j.objective_id=?) AND NOT EXISTS(
      SELECT 1 FROM brain_objective_requirements d JOIN brain_objectives o ON o.id=d.requires_id
      WHERE d.objective_id=j.objective_id AND o.state!='completed')
      ORDER BY (j.deadline IS NULL),j.deadline,COALESCE(p.priority,0) DESC,j.due_at,j.objective_id LIMIT 1""",(current,identifier,identifier)).fetchone()
    if not row:return None
    job=dict(row);token=uuid.uuid4().hex
    db.execute("""UPDATE brain_verification_jobs SET state='running',attempts=attempts+1,lease_token=?,lease_until=?,updated_at=?
       WHERE objective_id=? AND state='queued'""",(token,stamp((clock or now())+timedelta(minutes=10)),current,job["objective_id"]))
    return {**job,"lease_token":token,"attempts":job["attempts"]+1}

def assert_lease(db,goal,version,token,clock=None):
    """Fence stale workers at dispatch and at the final verification transaction."""
    current=stamp(clock or now())
    row=db.execute("""SELECT 1 FROM brain_verification_jobs j JOIN brain_objectives o ON o.id=j.objective_id
       WHERE j.objective_id=? AND j.objective_version=? AND j.state='running'
       AND o.version=j.objective_version AND o.state='active'
       AND j.lease_token=? AND j.lease_until>? AND (j.deadline IS NULL OR j.deadline>=?)
       AND NOT EXISTS(SELECT 1 FROM brain_objective_requirements d JOIN brain_objectives upstream ON upstream.id=d.requires_id
           WHERE d.objective_id=j.objective_id AND upstream.state!='completed')""",
       (goal,version,token,current,current)).fetchone()
    if not row:raise ValueError("Verification lease cancelled, expired or superseded")

def finish(db,job,completed,reason,clock=None):
    current=clock or now()
    due=current+timedelta(seconds=job["interval_seconds"])
    terminal=job["attempts"]>=job["max_attempts"] or (job["deadline"] and due>parse(job["deadline"]))
    state="finished" if completed else "blocked" if terminal else "queued"
    db.execute("""UPDATE brain_verification_jobs SET state=?,due_at=?,last_result=?,lease_token=NULL,lease_until=NULL,updated_at=?
       WHERE objective_id=? AND state='running' AND lease_token=?""",
       (state,stamp(due),reason,stamp(current),job["objective_id"],job["lease_token"]))

def run_claimed(job):
    from .progression import require_worker
    require_worker("verify",job)
    from ..runtime.db import connect
    from . import execution
    try:
        result=execution.verify_objective(job["objective_id"],job["objective_version"],True,lease_token=job["lease_token"])
        completed=result["completed"]
        reason="All reviewed conditions observed" if completed else "Awaiting verified state or authorization"
    except Exception:
        completed=False;reason="Verification unavailable; inspect permissions, revision and receipts"
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        finish(db,job,completed,reason)

def tick():
    from . import progression
    return progression.tick(kind="verify")

async def scheduler():
    from . import progression
    async def worker():
        while True:
            try:await asyncio.to_thread(progression.tick)
            except Exception:
                # A database outage is not permission to run work without its lease.
                pass
            await asyncio.sleep(15)
    # A long job must not prevent the other admitted worker from taking new work.
    await asyncio.gather(*(worker() for _ in range(progression.WORKERS)))
