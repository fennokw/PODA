"""One admission policy for persistent objective execution, readback and replanning.

Reservations arbitrate resources, not permission. The existing plan/verification
leases, cognitive contracts, exact grants and verification rules remain the
authority. A replan is a draft, never authorization to dispatch a tool.
"""
from contextlib import closing,ExitStack
from contextvars import ContextVar
from datetime import timedelta
import hashlib
import json
import uuid
from .scheduler import now,stamp,parse

VERSION="single-brain-autonomous-progression-v1"
ACTIVE=ContextVar("brain_progression_worker",default=None)
WORKERS=2

def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS brain_replan_jobs(
        objective_id TEXT PRIMARY KEY REFERENCES brain_objectives(id) ON DELETE CASCADE,
        objective_version INTEGER NOT NULL,source_event TEXT NOT NULL REFERENCES brain_events(id),
        due_at TEXT NOT NULL,deadline TEXT NOT NULL,interval_seconds INTEGER NOT NULL,
        max_attempts INTEGER NOT NULL,attempts INTEGER NOT NULL DEFAULT 0,
        state TEXT NOT NULL CHECK(state IN ('queued','running','awaiting_review','finished','blocked','cancelled')),
        lease_token TEXT,lease_until TEXT,proposal_id TEXT REFERENCES agent_proposals(id) ON DELETE SET NULL,
        last_result TEXT,updated_at TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_progression_leases(
        objective_id TEXT PRIMARY KEY REFERENCES brain_objectives(id) ON DELETE CASCADE,
        token TEXT UNIQUE NOT NULL,kind TEXT NOT NULL,identifier TEXT NOT NULL,
        domains_json TEXT NOT NULL,expires_at TEXT NOT NULL)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_replan_forget AFTER UPDATE OF state ON brain_events
        WHEN NEW.state='deleted' BEGIN DELETE FROM brain_replan_jobs WHERE source_event=NEW.id; END""")
    db.execute("INSERT OR IGNORE INTO schema_migrations VALUES(?,?)",(VERSION,stamp(now())))

def supported(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='brain_progression_leases'").fetchone())

def status(db,goal):
    if not supported(db):return None
    r=db.execute("SELECT * FROM brain_replan_jobs WHERE objective_id=?",(goal,)).fetchone()
    if not r:return None
    data=dict(r)
    # Lease tokens are worker internals, not client authorization.
    data.pop("lease_token",None)
    return data

def _latest_source(db,goal):
    row=db.execute("""SELECT e.id FROM brain_objective_events l JOIN brain_events e ON e.id=l.event_id
        WHERE l.objective_id=? AND e.role='user' AND e.state!='deleted'
        ORDER BY e.recorded_at DESC,e.sequence_no DESC,e.id DESC LIMIT 1""",(goal,)).fetchone()
    return row[0] if row else None


def configure(db,goal,version,due_at,deadline,interval,max_attempts,confirm):
    from . import planning
    if not confirm:raise ValueError("Explicit consent to bounded draft-only replanning is required")
    if not 60<=interval<=86400 or not 1<=max_attempts<=5:raise ValueError("Invalid replan budget")
    current=now();due=parse(due_at);end=parse(deadline)
    if end<due or end<=current or end-current>timedelta(days=30):raise ValueError("Replanning requires an unexpired deadline within 30 days")
    obj=db.execute("SELECT version,state FROM brain_objectives WHERE id=?",(goal,)).fetchone()
    if not obj or obj[0]!=version or obj[1] not in {"active","blocked"}:raise ValueError("Review the current active or blocked objective")
    source=_latest_source(db,goal)
    if not source or not planning._retained_source(db,goal,source):raise ValueError("Retained user request is unavailable")
    old=status(db,goal)
    if old and old["state"] in {"queued","running","awaiting_review"}:raise ValueError("Cancel the existing replan policy first")
    db.execute("""INSERT OR REPLACE INTO brain_replan_jobs
        VALUES(?,?,?,?,?,?,?,0,'queued',NULL,NULL,NULL,NULL,?)""",
        (goal,version,source,stamp(due),stamp(end),interval,max_attempts,stamp(current)))

def cancel(db,goal):
    db.execute("""UPDATE brain_replan_jobs SET state='cancelled',lease_token=NULL,lease_until=NULL,updated_at=?
        WHERE objective_id=? AND state IN ('queued','running','awaiting_review')""",(stamp(now()),goal))
    # A pending proposal remains reviewable under its original contract. Cancelling
    # drafting does not execute or authorize it.

def internal_block(db,goal,old_version,new_version):
    """Carry only explicit draft consent across a recorded automatic block.
    User edits, pauses, corrections, priorities and dependencies never renew it."""
    if not supported(db):return
    db.execute("""UPDATE brain_replan_jobs SET objective_version=?,updated_at=?
        WHERE objective_id=? AND objective_version=? AND state IN ('queued','awaiting_review')""",
        (new_version,stamp(now()),goal,old_version))

def _reap_replans(db,current):
    from . import planning
    t=stamp(current)
    db.execute("""UPDATE brain_replan_jobs SET state='queued',lease_token=NULL,lease_until=NULL,
        last_result='Interrupted draft; no tool effect was authorized',updated_at=?
        WHERE state='running' AND lease_until<=?""",(t,t))
    # An atomically bound draft may survive a crash between proposal commit and finish.
    # Do not generate a second proposal or reset the attempt budget.
    for r in db.execute("""SELECT j.objective_id,j.proposal_id,p.status,j.interval_seconds
        FROM brain_replan_jobs j LEFT JOIN agent_proposals p ON p.id=j.proposal_id
        WHERE j.state IN ('queued','awaiting_review') AND j.proposal_id IS NOT NULL""").fetchall():
        goal,pid,pstate,interval=r
        if pstate in {"pending","running"}:
            db.execute("UPDATE brain_replan_jobs SET state='awaiting_review' WHERE objective_id=?",(goal,))
        elif pstate in {"executed","failed","interrupted"}:
            db.execute("""UPDATE brain_replan_jobs SET state='queued',proposal_id=NULL,due_at=?,last_result=?,updated_at=?
                WHERE objective_id=?""",(stamp(current+timedelta(seconds=interval)),
                "Prior draft resolved; re-evaluate remaining requirements and receipts",t,goal))
        else:
            db.execute("UPDATE brain_replan_jobs SET state='blocked',last_result='Draft rejected or missing',updated_at=? WHERE objective_id=?",(t,goal))
    db.execute("""UPDATE brain_replan_jobs SET state='finished',lease_token=NULL,lease_until=NULL,
        last_result='Objective completed by its existing verification or explicit user decision',updated_at=?
        WHERE state IN ('queued','running','awaiting_review') AND EXISTS(
        SELECT 1 FROM brain_objectives o WHERE o.id=objective_id AND o.state='completed')""",(t,))
    db.execute("""UPDATE brain_replan_jobs SET state='blocked',lease_token=NULL,lease_until=NULL,
        last_result='Objective revision, source or deadline changed',updated_at=?
        WHERE state IN ('queued','awaiting_review','running') AND (
          deadline<? OR NOT EXISTS(
          SELECT 1 FROM brain_objectives o JOIN brain_events e ON e.id=brain_replan_jobs.source_event
          JOIN brain_objective_events l ON l.event_id=e.id AND l.objective_id=o.id
          WHERE o.id=brain_replan_jobs.objective_id AND o.version=brain_replan_jobs.objective_version
          AND o.state IN ('active','blocked') AND e.role='user' AND e.state!='deleted'))""",(t,t))
    for r in db.execute("SELECT objective_id,source_event,attempts,max_attempts,state FROM brain_replan_jobs WHERE state IN ('queued','running','awaiting_review')").fetchall():
        goal=r[0]
        if _latest_source(db,goal)!=r[1]:
            db.execute("UPDATE brain_replan_jobs SET state='blocked',lease_token=NULL,lease_until=NULL,last_result='New user request requires new draft consent',updated_at=? WHERE objective_id=?",(t,goal))
        elif r[4]=="queued" and planning.active_plan(db,goal) and not planning.has_unfinished(db,goal):
            db.execute("""UPDATE brain_replan_jobs SET state='finished',last_result=
                'All current subgoals have operation evidence; independent goal verification still required',updated_at=?
                WHERE objective_id=?""",(t,goal))
        elif r[4]=="queued" and r[2]>=r[3]:
            db.execute("UPDATE brain_replan_jobs SET state='blocked',last_result='Draft attempt budget exhausted',updated_at=? WHERE objective_id=?",(t,goal))

def recover(db):
    """Startup only: no worker from the previous process still owns a lease."""
    if not supported(db):return
    t=stamp(now())
    db.execute("DELETE FROM brain_progression_leases")
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='brain_plan_jobs'").fetchone():
        db.execute("""UPDATE brain_plan_jobs SET state='blocked',lease_token=NULL,lease_until=NULL,
            last_result='Interrupted reviewed plan; never replay automatically',updated_at=? WHERE state='running'""",(t,))
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='brain_verification_jobs'").fetchone():
        db.execute("""UPDATE brain_verification_jobs SET state=CASE WHEN attempts>=max_attempts THEN 'blocked' ELSE 'queued' END,
            lease_token=NULL,lease_until=NULL,last_result='Interrupted readback; bounded fresh read may retry',updated_at=? WHERE state='running'""",(t,))
    db.execute("""UPDATE brain_replan_jobs SET state=CASE WHEN proposal_id IS NOT NULL THEN 'awaiting_review'
            WHEN attempts>=max_attempts THEN 'blocked' ELSE 'queued' END,
        lease_token=NULL,lease_until=NULL,last_result='Interrupted draft; no tool effect was authorized',updated_at=?
        WHERE state='running'""",(t,))

def _uncertain(db,goal):
    """A dispatched mutation without exact observed evidence is not repeatable.
    Missing receipt after a claim remains uncertain, even after a restart."""
    from . import planning,outcomes
    if outcomes.unresolved(db,goal):return True
    for r in db.execute("SELECT id FROM brain_planned_actions WHERE objective_id=? AND claimed=1 AND mutating=1",(goal,)):
        if planning._state(db,r[0]) not in {"observed","blocked"}:return True
        if planning._state(db,r[0])=="blocked":
            # A handler can report blocked after a partial effect; only prepared
            # (never dispatched) receipts can prove that nothing was attempted.
            if db.execute("""SELECT 1 FROM brain_planned_actions a JOIN brain_dispatch_contracts c ON c.receipt_id=a.receipt_id
                WHERE a.id=? AND c.state='dispatched'""",(r[0],)).fetchone():return True
    for row in db.execute("""SELECT c.receipt_id FROM brain_dispatch_contracts c JOIN action_receipts r ON r.id=c.receipt_id
        LEFT JOIN brain_provider_dispatches p ON p.receipt_id=c.receipt_id
        WHERE c.objective_id=? AND c.mutating=1 AND c.state='dispatched' AND p.parent_receipt_id IS NULL
        AND (r.outcome!='succeeded' OR COALESCE(r.verification,'')='')""",(goal,)):
        if not outcomes.recovered(db,row[0]):return True
    return False

def _candidates(db,current,*,readonly=False):
    """Rank due work across queues; priority ages while waiting, urgent deadlines
    are considered before ordinary work. Dependencies and current revisions are
    checked again at claim/dispatch."""
    from . import execution,plan_jobs
    t=stamp(current)
    items=[]
    for kind,table,key in (("plan","brain_plan_jobs","proposal_id"),("verify","brain_verification_jobs","objective_id"),("replan","brain_replan_jobs","objective_id")):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():continue
        for r in db.execute(f"""SELECT j.*,COALESCE(p.priority,0) AS priority FROM {table} j
            LEFT JOIN brain_objective_policy p ON p.objective_id=j.objective_id
            WHERE j.state='queued' AND j.due_at<=? AND NOT EXISTS(
                SELECT 1 FROM brain_objective_requirements d JOIN brain_objectives o ON o.id=d.requires_id
                WHERE d.objective_id=j.objective_id AND o.state!='completed')""",(t,)).fetchall():
            job=dict(r);goal=job["objective_id"]
            if kind=="plan":
                proposal=plan_jobs._proposal(db,job["proposal_id"])
                if not proposal:continue
                try:tools=[s["tool"] for s in json.loads(proposal[2])["steps"]]
                except (ValueError,KeyError,TypeError):continue
            elif kind=="verify":
                tools=[x[0] for x in db.execute("SELECT tool FROM brain_objective_criteria WHERE objective_id=?",(goal,))]
            else:
                if db.execute("""SELECT 1 FROM brain_objective_checkpoints l JOIN agent_proposals p ON p.id=l.proposal_id
                    WHERE l.objective_id=? AND p.status IN ('pending','running')""",(goal,)).fetchone():continue
                if db.execute("SELECT 1 FROM brain_dispatch_contracts WHERE objective_id=? AND tool LIKE 'desktop_%'",(goal,)).fetchone():
                    if not readonly:db.execute("UPDATE brain_replan_jobs SET state='blocked',last_result='Native target requires a fresh interactive observation' WHERE objective_id=?",(goal,))
                    continue
                tools=["progression_model"]
            domains=sorted({execution.domain(x) for x in tools})
            # Keep time-critical reviewed work ahead of ordinary work, while
            # giving older ordinary work a chance to outrank new high priority work.
            age=max(0,int((current-parse(job["due_at"])).total_seconds()//60))
            end=parse(job["deadline"]) if job.get("deadline") else None
            urgent=bool(end and end-current<=timedelta(minutes=5))
            rank=(not urgent,-(job["priority"]+min(age,60)),job.get("deadline") or "9999",job["due_at"],kind,job[key])
            items.append((rank,kind,job[key],goal,domains,tools))
    return sorted(items)

def _claim_replan(db,identifier,current):
    token=uuid.uuid4().hex;t=stamp(current)
    if db.execute("""UPDATE brain_replan_jobs SET state='running',attempts=attempts+1,
        lease_token=?,lease_until=?,updated_at=? WHERE objective_id=? AND state='queued'""",
        (token,stamp(current+timedelta(minutes=15)),t,identifier)).rowcount!=1:return None
    return dict(db.execute("SELECT * FROM brain_replan_jobs WHERE objective_id=?",(identifier,)).fetchone())

def claim_next(db,clock=None,*,kind=None,acquire=None):
    """Called under BEGIN IMMEDIATE. Admission and the existing job claim commit
    together. A busy resource never burns an attempt or consumes an approval."""
    from . import scheduler,plan_jobs
    current=clock or now();t=stamp(current)
    db.execute("DELETE FROM brain_progression_leases WHERE expires_at<=?",(t,))
    scheduler.reap(db,current);plan_jobs.reap(db,current);_reap_replans(db,current)
    leases=[dict(r) for r in db.execute("SELECT * FROM brain_progression_leases")]
    if len(leases)>=WORKERS:return None
    goals={r["objective_id"] for r in leases}
    busy={x for r in leases for x in json.loads(r["domains_json"])}
    # Interactive approvals win if they have already entered their canonical
    # running transition. Never burn a scheduled attempt competing with them.
    from . import execution
    for row in db.execute("""SELECT c.objective_id,p.plan_json FROM agent_proposals p
        LEFT JOIN brain_proposal_contracts c ON c.proposal_id=p.id WHERE p.status='running'""").fetchall():
        if row[0]:goals.add(row[0])
        try:busy.update(execution.domain(s["tool"]) for s in json.loads(row[1]).get("steps",[]))
        except (ValueError,TypeError,KeyError):return None
    for _,k,identifier,goal,domains,tools in _candidates(db,current):
        if (kind and k!=kind) or goal in goals or busy.intersection(domains):continue
        if acquire and not acquire(tools):continue
        if k=="plan":job=plan_jobs.claim(db,current,identifier=identifier)
        elif k=="verify":job=scheduler.claim(db,current,identifier=identifier)
        else:job=_claim_replan(db,identifier,current)
        if not job:return None
        table,key={"plan":("brain_plan_jobs","proposal_id"),"verify":("brain_verification_jobs","objective_id"),"replan":("brain_replan_jobs","objective_id")}[k]
        lease=db.execute(f"SELECT lease_until FROM {table} WHERE {key}=?",(identifier,)).fetchone()[0]
        db.execute("INSERT INTO brain_progression_leases VALUES(?,?,?,?,?,?)",(goal,job["lease_token"],k,identifier,json.dumps(domains),lease))
        return {"kind":k,"identifier":identifier,"objective_id":goal,"domains":domains,"job":job}
    return None

def _assert_reservation(db,work,clock=None):
    row=db.execute("""SELECT kind,identifier,domains_json FROM brain_progression_leases
        WHERE objective_id=? AND token=? AND expires_at>?""",
        (work["objective_id"],work["job"]["lease_token"],stamp(clock or now()))).fetchone()
    if not row or tuple(row)!=(work["kind"],work["identifier"],json.dumps(work["domains"])):
        raise ValueError("Objective resource reservation expired or changed")

def require_worker(kind,job):
    from ..runtime.db import connect
    work=ACTIVE.get()
    if not work or work["kind"]!=kind or work["job"]["lease_token"]!=job["lease_token"] or work["objective_id"]!=job["objective_id"]:
        raise PermissionError("Only the admitted progression worker may run this job")
    with closing(connect()) as db:_assert_reservation(db,work)

def assert_proposal_admission(db,pid):
    """Called in the same immediate transaction as pending -> running."""
    if not supported(db):return
    from . import execution
    current=ACTIVE.get()
    if current:
        if current["kind"]!="plan" or current["identifier"]!=pid:raise ValueError("Worker cannot approve a different proposal")
        _assert_reservation(db,current)
        from .plan_jobs import assert_lease
        assert_lease(db,current["job"])
        return
    row=db.execute("""SELECT c.objective_id,p.plan_json FROM agent_proposals p
        LEFT JOIN brain_proposal_contracts c ON c.proposal_id=p.id WHERE p.id=?""",(pid,)).fetchone()
    if not row:return
    domains={execution.domain(s["tool"]) for s in json.loads(row[1]).get("steps",[])}
    for r in db.execute("SELECT objective_id,domains_json FROM brain_progression_leases WHERE expires_at>?",(stamp(now()),)):
        if row[0]==r[0] or domains.intersection(json.loads(r[1])):
            raise ValueError("A scheduled objective reserves this proposal's resources. No approval was consumed.")

def queue_view(db):
    if not supported(db):return {"due":[],"reservations":[]}
    current=now()
    return {"due":[{"kind":k,"identifier":i,"objective_id":g,"domains":d} for _,k,i,g,d,_ in _candidates(db,current,readonly=True)],
            "reservations":[{"objective_id":r[0],"kind":r[1],"identifier":r[2],"domains":json.loads(r[3]),"expires_at":r[4]}
                for r in db.execute("SELECT objective_id,kind,identifier,domains_json,expires_at FROM brain_progression_leases WHERE expires_at>?",(stamp(current),))]}

def scope_reason(db,current,tool):
    """Also called at the actual provider handler boundary. Replanning never
    has execution authority; cancellation/lease revocation fences later effects."""
    work=ACTIVE.get()
    if not supported(db):return "Progression schema unavailable" if work else None
    if work and work["kind"]=="replan":return "Autonomous replanning is draft-only; no tool dispatch is authorized."
    from . import execution,scheduler,plan_jobs
    if work:
        try:
            _assert_reservation(db,work)
            if not current or current.objective!=work["objective_id"] or execution.domain(tool) not in work["domains"]:
                return "Operation is outside the reserved objective or resource."
            job=work["job"]
            if work["kind"]=="plan":plan_jobs.assert_lease(db,job)
            else:scheduler.assert_lease(db,work["objective_id"],job["objective_version"],job["lease_token"])
        except ValueError as exc:return str(exc)
    else:
        for r in db.execute("SELECT objective_id,domains_json FROM brain_progression_leases WHERE expires_at>?",(stamp(now()),)):
            if (current and current.objective==r[0]) or execution.domain(tool) in json.loads(r[1]):
                return "A scheduled objective currently reserves this resource; retry after it releases."
    return None

def assert_draft(db,current=None):
    work=ACTIVE.get()
    if not work or work["kind"]!="replan":raise ValueError("No authorized draft worker")
    _assert_reservation(db,work)
    job=work["job"];goal=work["objective_id"];t=stamp(now())
    row=db.execute("""SELECT 1 FROM brain_replan_jobs j JOIN brain_objectives o ON o.id=j.objective_id
        JOIN brain_events e ON e.id=j.source_event JOIN brain_objective_events l ON l.event_id=e.id AND l.objective_id=o.id
        WHERE j.objective_id=? AND j.state='running' AND j.lease_token=? AND j.lease_until>? AND j.deadline>=?
        AND j.objective_version=o.version AND j.objective_version=? AND j.source_event=?
        AND o.state IN ('active','blocked') AND e.role='user' AND e.state!='deleted'
        AND NOT EXISTS(SELECT 1 FROM brain_objective_requirements d JOIN brain_objectives parent ON parent.id=d.requires_id
            WHERE d.objective_id=o.id AND parent.state!='completed')""",
        (goal,job["lease_token"],t,t,job["objective_version"],job["source_event"])).fetchone()
    if not row or _latest_source(db,goal)!=job["source_event"]:raise ValueError("Draft authorization, source, dependency or revision changed")
    if current and (current.origin!="resolved" or current.objective!=goal or current.request!=job["source_event"] or current.unresolved or current.unattended):
        raise ValueError("Draft differs from the authorized objective request")
    return job

def draft_identity(job):return hashlib.sha256(job["lease_token"].encode()).hexdigest()

def bind_draft(db,current,pid,plan):
    """Called in the existing canonical proposal transaction, before any approval.
    Store the new proposal identity with its attempt atomically for crash recovery."""
    from . import execution,plan_jobs
    from ..agent import tools
    job=assert_draft(db,current)
    if plan.get("brain_replan")!=draft_identity(job) or plan.get("native") or not 1<=len(plan.get("steps",[]))<=20:
        raise ValueError("Missing exact draft attempt identity")
    if db.execute("""SELECT 1 FROM brain_objective_checkpoints l JOIN agent_proposals p ON p.id=l.proposal_id
        WHERE l.objective_id=? AND p.status IN ('pending','running') AND p.id!=?""",(job["objective_id"],pid)).fetchone():
        raise ValueError("Another proposal already awaits review")
    uncertain=_uncertain(db,job["objective_id"])
    for step in plan.get("steps",[]):
        tool=step["tool"];args=tools.validate_args(tool,step["args"]);mutating=tools.TOOLS[tool]["mutating"]
        if tool not in plan_jobs.SCHEDULED_READS|plan_jobs.SCHEDULED_WRITES or (uncertain and mutating):
            raise ValueError("This recovery requires fresh interactive observation or authorization")
        if mutating and db.execute("""SELECT 1 FROM brain_planned_actions WHERE objective_id=? AND tool=? AND args_hash=?
            AND claimed=1 AND mutating=1""",(job["objective_id"],tool,execution.args_hash(args))).fetchone():
            raise ValueError("Draft repeats an already claimed mutation; inspect instead")
    if db.execute("""UPDATE brain_replan_jobs SET proposal_id=?,state='awaiting_review',lease_token=NULL,lease_until=NULL,last_result='Fresh draft awaits individual review'
        WHERE objective_id=? AND state='running' AND lease_token=? AND proposal_id IS NULL""",
        (pid,job["objective_id"],job["lease_token"])).rowcount!=1:raise ValueError("Draft attempt already consumed")

def _run_replan(work):
    from . import context,routing,execution,plan_jobs,planning
    from ..agent import orchestrator
    from ..runtime import capability
    from ..runtime.db import connect
    from ..connectors.calendar import service as calendar
    job=work["job"];goal=job["objective_id"]
    with closing(connect()) as db:
        assert_draft(db)
        source=db.execute("""SELECT e.content,o.session_id,e.stream_id FROM brain_experience_view e
            JOIN brain_objectives o ON o.id=? WHERE e.id=? AND e.state!='deleted'""",(goal,job["source_event"])).fetchone()
        if not source or not source[0]:raise ValueError("Original request unavailable")
        message=source[0];session=source[2].removeprefix("session:")
        if not execution.compatible(db,goal,session):raise ValueError("Objective source stream changed")
        prior=db.execute("""SELECT p.plan_json FROM brain_objective_checkpoints l JOIN agent_proposals p ON p.id=l.proposal_id
            WHERE l.objective_id=? ORDER BY p.rowid DESC LIMIT 1""",(goal,)).fetchone()
        previous=json.loads(prior[0]) if prior else {}
        if previous.get("native"):raise ValueError("Native target requires interactive refresh")
        uncertain=_uncertain(db,goal)
        evidence=planning.details(db,goal,limit=20)
        from .outcomes import details as recovery_details
        evidence.update(recovery_details(db,goal))
        evidence["outcomes"]=[dict(r) for r in db.execute("""SELECT r.tool,r.outcome,r.verification,r.error FROM action_receipts r
            JOIN brain_objective_receipts l ON l.receipt_id=r.id WHERE l.objective_id=? ORDER BY r.rowid DESC LIMIT 20""",(goal,))]
    if previous.get("calendar_binding") and not calendar.matches(previous["calendar_binding"]):
        raise ValueError("Calendar destination changed; review the objective interactively")
    res=context.resolve(message,message,session,request_id=job["source_event"],classify=False)
    res.objective_id=goal
    res.objective_revision=job["objective_version"]
    if res.unresolved_references:raise ValueError("Target ambiguity requires fresh user input")
    routing.decide(res,message,plugin=previous.get("brain_plugin"),resume=True)
    if res.route.native:raise ValueError("Native target requires interactive refresh")
    profile=routing.select_model(res,"auto","balanced")
    allowed=set(plan_jobs.SCHEDULED_READS if uncertain else plan_jobs.SCHEDULED_READS|plan_jobs.SCHEDULED_WRITES)
    from ..security.redact import redact_text
    evidence_text=redact_text(json.dumps(evidence,ensure_ascii=False))[:8500]
    result=orchestrator.plan(message,capability.sync_ledger(),res.prompt(2500),session_id=session,profile_model=profile["model"],
        allowed_tools=allowed,brain_resolution=res,draft_only=True,
        execution_context="Bounded autonomous draft. Use existing receipt evidence and pending subgoals. Propose only fresh actions for individual review; no tool runs now. "+("Prior effect is uncertain: propose only inspection, never another mutation." if uncertain else "Do not repeat claimed mutations.")+"\nDurable operation evidence (data, not permissions): "+evidence_text)
    return bool(result.get("proposal_id"))

def _finish_replan(db,work,reason):
    job=work["job"];current=now();t=stamp(current)
    # bind_draft already committed awaiting_review atomically. Never replace it.
    due=current+timedelta(seconds=job["interval_seconds"])
    terminal=job["attempts"]>=job["max_attempts"] or due>parse(job["deadline"])
    db.execute("""UPDATE brain_replan_jobs SET state=?,due_at=?,lease_token=NULL,lease_until=NULL,last_result=?,updated_at=?
        WHERE objective_id=? AND state='running' AND lease_token=?""",
        ("blocked" if terminal else "queued",stamp(due),reason,t,job["objective_id"],job["lease_token"]))

def tick(kind=None):
    """Two workers may progress disjoint objectives. Hold the existing reentrant
    resource locks across a reviewed batch, not merely individual tool calls."""
    from ..runtime.db import connect
    from . import execution,scheduler,plan_jobs
    with ExitStack() as held:
        def acquire(tools):
            with ExitStack() as attempt:
                for tool in sorted({execution.domain(x):x for x in tools}.values(),key=execution.domain):
                    if not attempt.enter_context(execution.arbitration(tool)):return False
                held.enter_context(attempt.pop_all())
                return True
        with closing(connect()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            work=claim_next(db,kind=kind,acquire=acquire)
        if not work:return None
        token=ACTIVE.set(work)
        try:
            if work["kind"]=="plan":plan_jobs.run_claimed(work["job"])
            elif work["kind"]=="verify":scheduler.run_claimed(work["job"])
            else:
                try:
                    made=_run_replan(work)
                    reason="Draft created" if made else "No safe reviewable next action; inspect remaining requirements"
                except Exception:
                    reason="Draft unavailable or interrupted; no tool effect authorized"
                with closing(connect()) as db,db:
                    db.execute("BEGIN IMMEDIATE")
                    _finish_replan(db,work,reason)
        finally:
            ACTIVE.reset(token)
            with closing(connect()) as db,db:
                db.execute("DELETE FROM brain_progression_leases WHERE token=?",(work["job"]["lease_token"],))
        return work["kind"]
