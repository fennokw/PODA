"""Persistent decomposition of canonical Brain objectives.

Planning is not authorization. Intent nodes describe deliverables; concrete
action nodes reference the existing immutable proposal or dispatch, without
copying executable arguments. A successful operation is observed, not proof
that a semantic deliverable or entire objective is complete.
"""
from contextlib import closing,contextmanager
from contextvars import ContextVar
import json
import re
import uuid
from . import objectives

VERSION="single-brain-general-planning-v1"
BINDING=ContextVar("brain_subgoal_binding",default=None)
PLANNER=ContextVar("brain_planning_tool",default=False)
MAX_NODES=20

def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS brain_goal_plans(
        id TEXT PRIMARY KEY,objective_id TEXT NOT NULL REFERENCES brain_objectives(id) ON DELETE CASCADE,
        source_event TEXT NOT NULL REFERENCES brain_events(id),objective_version INTEGER NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('active','superseded')),created_at TEXT NOT NULL,
        UNIQUE(objective_id,source_event))""")
    if "source_kind" not in {r[1] for r in db.execute("PRAGMA table_info(brain_goal_plans)")}:
        db.execute("ALTER TABLE brain_goal_plans ADD COLUMN source_kind TEXT NOT NULL DEFAULT 'model'")
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS brain_goal_plan_current
        ON brain_goal_plans(objective_id) WHERE state='active'""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_subgoals(
        plan_id TEXT NOT NULL REFERENCES brain_goal_plans(id) ON DELETE CASCADE,
        id TEXT NOT NULL,label TEXT NOT NULL,criterion TEXT NOT NULL,tool TEXT,
        ordinal INTEGER NOT NULL,PRIMARY KEY(plan_id,id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_subgoal_requirements(
        plan_id TEXT NOT NULL,subgoal_id TEXT NOT NULL,requires_id TEXT NOT NULL,
        PRIMARY KEY(plan_id,subgoal_id,requires_id),
        FOREIGN KEY(plan_id,subgoal_id) REFERENCES brain_subgoals(plan_id,id) ON DELETE CASCADE,
        FOREIGN KEY(plan_id,requires_id) REFERENCES brain_subgoals(plan_id,id) ON DELETE CASCADE,
        CHECK(subgoal_id!=requires_id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_planned_actions(
        id TEXT PRIMARY KEY,objective_id TEXT NOT NULL REFERENCES brain_objectives(id) ON DELETE CASCADE,
        objective_version INTEGER NOT NULL,request_id TEXT,
        proposal_id TEXT REFERENCES agent_proposals(id) ON DELETE CASCADE,ordinal INTEGER NOT NULL,
        tool TEXT NOT NULL,args_hash TEXT NOT NULL,mutating INTEGER NOT NULL,
        plan_id TEXT,subgoal_id TEXT,receipt_id TEXT REFERENCES action_receipts(id) ON DELETE SET NULL,
        claimed INTEGER NOT NULL DEFAULT 0,created_at TEXT NOT NULL,
        UNIQUE(proposal_id,ordinal),UNIQUE(receipt_id),
        FOREIGN KEY(plan_id,subgoal_id) REFERENCES brain_subgoals(plan_id,id) ON DELETE CASCADE)""")
    db.execute("""CREATE INDEX IF NOT EXISTS brain_planned_action_goal
        ON brain_planned_actions(objective_id,created_at)""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_action_replacements(
        new_action TEXT NOT NULL REFERENCES brain_planned_actions(id) ON DELETE CASCADE,
        old_action TEXT NOT NULL REFERENCES brain_planned_actions(id) ON DELETE CASCADE,
        PRIMARY KEY(new_action,old_action),CHECK(new_action!=old_action))""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_planned_action_requirements(
        action_id TEXT NOT NULL REFERENCES brain_planned_actions(id) ON DELETE CASCADE,
        requires_id TEXT NOT NULL REFERENCES brain_planned_actions(id) ON DELETE CASCADE,
        PRIMARY KEY(action_id,requires_id),CHECK(action_id!=requires_id))""")
    # Removing a source cannot leave a semantic plan or its derived actions behind.
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_plan_forget AFTER UPDATE OF state ON brain_events
        WHEN NEW.state='deleted' BEGIN
        UPDATE brain_objectives SET version=version+1,updated_at=NEW.recorded_at
        WHERE state IN ('active','blocked','paused') AND id IN (
          SELECT objective_id FROM brain_goal_plans WHERE source_event=NEW.id
          UNION SELECT objective_id FROM brain_planned_actions WHERE request_id=NEW.id);
        DELETE FROM brain_goal_plans WHERE source_event=NEW.id;
        DELETE FROM brain_planned_actions WHERE request_id=NEW.id;
        END""")
    db.execute("INSERT OR IGNORE INTO schema_migrations VALUES(?,?)",(VERSION,objectives.now()))

def supported(db):
    return db.execute("""SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name IN (
        'brain_goal_plans','brain_subgoals','brain_subgoal_requirements',
        'brain_planned_actions','brain_planned_action_requirements')""").fetchone()[0]==5

def active_plan(db,goal):
    if not supported(db) or not goal:return None
    row=db.execute("SELECT id,source_event,objective_version FROM brain_goal_plans WHERE objective_id=? AND state='active'",(goal,)).fetchone()
    return tuple(row) if row else None

def plan_kind(db,plan):
    if not plan:return None
    row=db.execute("SELECT source_kind FROM brain_goal_plans WHERE id=?",(plan,)).fetchone()
    return row[0] if row else None

def _retained_source(db,goal,request):
    return bool(request and db.execute("""SELECT 1 FROM brain_objective_events l JOIN brain_events e ON e.id=l.event_id
        WHERE l.objective_id=? AND e.id=? AND e.role='user' AND e.state!='deleted'""",(goal,request)).fetchone())

def materialize_concrete(db,goal,request,*,compound=False):
    """Compatibility fallback for a local model that omits a semantic outline.

    The exact, already canonical action graph supplies concrete subgoals.
    An explicit unresolved review node prevents partial work from being
    represented as complete. No synthetic action or permission is created.
    """
    from . import execution
    current=execution.ACTIVE.get()
    if not goal or not current or current.objective!=goal or current.origin!="resolved" or current.unattended or current.unresolved:
        return None
    prior=active_plan(db,goal)
    if prior and plan_kind(db,prior[0])!="concrete":return prior[0]
    rows=db.execute("""SELECT id,tool,ordinal FROM brain_planned_actions
        WHERE objective_id=? AND plan_id IS NULL ORDER BY rowid""",(goal,)).fetchall()
    if not rows or (not prior and not compound and len(rows)<2):return None
    source=request or goal
    if not _retained_source(db,goal,source):return None
    row=db.execute("SELECT version,state FROM brain_objectives WHERE id=?",(goal,)).fetchone()
    if not row or row[1] not in {"active","blocked"}:return None
    if prior:
        pid=prior[0]
    else:
        if db.execute("SELECT 1 FROM brain_goal_plans WHERE objective_id=? AND source_event=?",(goal,source)).fetchone():
            return None
        pid=uuid.uuid4().hex
        db.execute("""INSERT INTO brain_goal_plans(id,objective_id,source_event,objective_version,state,created_at,source_kind)
            VALUES(?,?,?,?,'active',?,'concrete')""",(pid,goal,source,row[0],objectives.now()))
        db.execute("INSERT INTO brain_subgoals VALUES(?,?,?,?,?,?)",(pid,"review_remaining",
            "Decompose and review outstanding requirements",
            "All original deliverables identified and independently verified; exact operation receipts alone are insufficient.",None,0))
    ordinal=db.execute("SELECT COALESCE(MAX(ordinal),0) FROM brain_subgoals WHERE plan_id=?",(pid,)).fetchone()[0]+1
    for aid,tool,_ in rows:
        db.execute("INSERT INTO brain_subgoals VALUES(?,?,?,?,?,?)",(pid,aid,"Carry out and observe "+tool,
            "A successful receipt matching this exact planned operation.",tool,ordinal))
        db.execute("UPDATE brain_planned_actions SET plan_id=?,subgoal_id=? WHERE id=? AND plan_id IS NULL",(pid,aid,aid))
        db.execute("INSERT INTO brain_subgoal_requirements VALUES(?,?,?)",(pid,"review_remaining",aid))
        ordinal+=1
    # Mirror only real action dependencies; never invent historical success.
    db.execute("""INSERT OR IGNORE INTO brain_subgoal_requirements
        SELECT a.plan_id,a.subgoal_id,b.subgoal_id FROM brain_planned_action_requirements d
        JOIN brain_planned_actions a ON a.id=d.action_id
        JOIN brain_planned_actions b ON b.id=d.requires_id
        WHERE a.plan_id=? AND b.plan_id=a.plan_id AND a.subgoal_id!=b.subgoal_id""",(pid,))
    db.execute("UPDATE brain_subgoals SET ordinal=? WHERE plan_id=? AND id='review_remaining'",(ordinal,pid))
    return pid

def normalize(nodes,allowed_tools):
    """Bounded, acyclic, typed model proposals; reject unknown keys and tools."""
    from ..security.redact import redact_text
    if not isinstance(nodes,list) or not 2<=len(nodes)<=MAX_NODES:raise ValueError("Plan requires 2–20 subgoals")
    result={}
    for node in nodes:
        if not isinstance(node,dict) or set(node)-{"id","goal","done_when","depends_on","tool"}:
            raise ValueError("Malformed subgoal")
        key=node.get("id")
        if not isinstance(key,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}",key) or key in result:raise ValueError("Invalid or duplicate subgoal ID")
        label=node.get("goal");criterion=node.get("done_when");deps=node.get("depends_on",[]);tool=node.get("tool")
        if not isinstance(label,str) or not label.strip() or len(label)>400 or not isinstance(criterion,str) or not criterion.strip() or len(criterion)>500:
            raise ValueError("Subgoal needs a bounded outcome and criterion")
        if not isinstance(deps,list) or len(deps)>MAX_NODES or any(not isinstance(x,str) for x in deps) or len(set(deps))!=len(deps):
            raise ValueError("Invalid subgoal dependencies")
        if tool is not None and (not isinstance(tool,str) or tool not in allowed_tools):raise ValueError("Subgoal tool is outside the resolved route")
        result[key]={"id":key,"goal":redact_text(label.strip()),"done_when":redact_text(criterion.strip()),"depends_on":deps,"tool":tool}
    for node in result.values():
        if any(d not in result or d==node["id"] for d in node["depends_on"]):raise ValueError("Unknown or self dependency")
    visiting=set();visited=set()
    def visit(key):
        if key in visiting:raise ValueError("Cyclic subgoal dependency")
        if key in visited:return
        visiting.add(key)
        for dep in result[key]["depends_on"]:visit(dep)
        visiting.remove(key);visited.add(key)
    for key in result:visit(key)
    return list(result.values())

def record_outline(db,goal,request,nodes,allowed_tools):
    from . import execution
    current=execution.ACTIVE.get()
    if not current or current.origin!="resolved" or current.objective!=goal or current.request!=request or current.unattended or current.unresolved:
        raise PermissionError("Decomposition lacks the current cognitive resolution")
    if not request or not db.execute("""SELECT 1 FROM brain_objective_events l JOIN brain_events e ON e.id=l.event_id
        WHERE l.objective_id=? AND e.id=? AND e.role='user' AND e.state!='deleted'""",(goal,request)).fetchone():
        raise PermissionError("Plan source is not a retained user request of this objective")
    prior=active_plan(db,goal)
    if prior:return prior[0]
    clean=normalize(nodes,allowed_tools)
    row=db.execute("SELECT version,state FROM brain_objectives WHERE id=?",(goal,)).fetchone()
    if not row or row[1] not in {"active","blocked"} or (current.objective_version is not None and row[0]!=current.objective_version):raise ValueError("Objective revision changed or is not active")
    pid=uuid.uuid4().hex
    db.execute("""INSERT INTO brain_goal_plans(id,objective_id,source_event,objective_version,state,created_at,source_kind)
        VALUES(?,?,?,?,'active',?,'model')""",(pid,goal,request,row[0],objectives.now()))
    for i,n in enumerate(clean):
        db.execute("INSERT INTO brain_subgoals VALUES(?,?,?,?,?,?)",(pid,n["id"],n["goal"],n["done_when"],n["tool"],i))
    for n in clean:
        db.executemany("INSERT INTO brain_subgoal_requirements VALUES(?,?,?)",[(pid,n["id"],d) for d in n["depends_on"]])
    return pid

def revise(db,goal,request,session):
    """Only the canonical user correction/target-change path calls this."""
    from . import execution
    if not execution.compatible(db,goal,session):raise ValueError("Objective session changed")
    if not db.execute("""SELECT 1 FROM brain_objective_events l JOIN brain_events e ON e.id=l.event_id
        WHERE l.objective_id=? AND e.id=? AND e.role='user' AND e.state!='deleted'""",(goal,request)).fetchone():
        raise ValueError("Revision requires a retained user request")
    prior=active_plan(db,goal)
    if prior and prior[1]!=request:
        db.execute("UPDATE brain_goal_plans SET state='superseded' WHERE id=?",(prior[0],))
    # Invalidate pending old approvals even when the model never supplied an outline.
    db.execute("""UPDATE brain_objectives SET version=version+1,updated_at=?
        WHERE id=? AND state IN ('active','blocked','paused')""",(objectives.now(),goal))

def read_reply(text):
    """Optional first line in the existing planner reply. No extra model or tool."""
    if not text.startswith("PODA_PLAN "):return None,text
    line,_,rest=text.partition("\n")
    if len(line)>24000:return None,rest.strip()
    try:value=json.loads(line[len("PODA_PLAN "):])
    except (ValueError,TypeError):return None,rest.strip()
    return value if isinstance(value,dict) and not set(value)-{"subgoals","bindings"} else None,rest.strip()

def planner_instruction(db,goal):
    if not goal or not supported(db):return ""
    prior=active_plan(db,goal)
    if prior:
        state=details(db,goal,limit=20)
        if plan_kind(db,prior[0])=="concrete":
            return ("\nDURABLE CONCRETE ACTION PLAN (not complete semantic decomposition): "+
                    json.dumps(state["subgoals"][:20],ensure_ascii=False)[:8500]+
                    "\nUse a fresh retained user request to propose a full semantic PODA_PLAN. Otherwise continue with concrete authorized actions; never bind tools to the review_remaining placeholder. Do not repeat uncertain writes.")
        return ("\nDURABLE BRAIN PLAN (data, not permissions): "+json.dumps(state["subgoals"],ensure_ascii=False)[:8500]+
                "\nBind tool calls to the ready existing subgoals using PODA_PLAN {\"bindings\":{\"0\":\"subgoal_id\"}} on the first line. "
                "Do not repeat uncertain effects. Leave unresolved stages pending. Unbound discovery can be used for missing details.")
    previous=details(db,goal,limit=20)["planned_actions"]
    return ("\nPrior durable action evidence (never repeat a claimed uncertain mutation): "+json.dumps(previous,ensure_ascii=False)[:5000]+
            "\nFor a complex or multi-stage task, before tool calls put one line PODA_PLAN followed by JSON "
            "{\"subgoals\":[{\"id\":\"discover\",\"goal\":\"concrete deliverable\",\"done_when\":\"observable condition\","
            "\"depends_on\":[],\"tool\":\"available_tool_name_or_omit\"}],\"bindings\":{\"0\":\"discover\"}}. "
            "Use 2–20 distinct subgoals, include ALL requested deliverables and meaningful dependencies, omit tool if not yet known. "
            "Bindings map zero-based tool call indices to subgoal IDs. A tool outcome is only operation evidence; "
            "do not declare deliverables complete based on a plan. For a simple request omit PODA_PLAN.")

def accept_reply(goal,request,value,allowed_tools):
    if not goal or not isinstance(value,dict):return {}
    from ..runtime.db import connect
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        from . import progression,execution
        worker=progression.ACTIVE.get()
        if worker and worker["kind"]=="replan":progression.assert_draft(db,execution.ACTIVE.get())
        prior=active_plan(db,goal)
        # A fresh user request may upgrade a concrete projection. Preserve the
        # old action evidence, and never replace a reviewed semantic outline.
        upgrading=bool(prior and plan_kind(db,prior[0])=="concrete" and request!=prior[1] and
            _retained_source(db,goal,request) and not db.execute(
                "SELECT 1 FROM brain_goal_plans WHERE objective_id=? AND source_event=?",(goal,request)).fetchone())
        if worker and worker["kind"]=="replan":upgrading=False
        if (not prior or upgrading) and value.get("subgoals") is not None:
            db.execute("SAVEPOINT brain_outline")
            try:
                if upgrading:
                    normalize(value["subgoals"],allowed_tools)
                    db.execute("UPDATE brain_goal_plans SET state='superseded' WHERE id=?",(prior[0],))
                    db.execute("UPDATE brain_objectives SET version=version+1,updated_at=? WHERE id=?",(objectives.now(),goal))
                record_outline(db,goal,request,value["subgoals"],allowed_tools)
                db.execute("RELEASE brain_outline")
            except (ValueError,PermissionError):
                db.execute("ROLLBACK TO brain_outline")
                db.execute("RELEASE brain_outline")
                return {}
            prior=active_plan(db,goal)
        if not prior or plan_kind(db,prior[0])=="concrete":return {}
        raw=value.get("bindings",{})
        if not isinstance(raw,dict) or len(raw)>MAX_NODES:return {}
        ids={r[0] for r in db.execute("SELECT id FROM brain_subgoals WHERE plan_id=?",(prior[0],))}
        if any(not isinstance(k,str) or not re.fullmatch(r"\d{1,3}",k) or not isinstance(v,str) or v not in ids for k,v in raw.items()):return {}
        if len(set(raw.values()))!=len(raw):return {}
        return {int(k):(prior[0],v) for k,v in raw.items()}

@contextmanager
def action_scope(binding):
    token=BINDING.set(binding)
    planner=PLANNER.set(True)
    try:yield
    finally:
        PLANNER.reset(planner)
        BINDING.reset(token)

def _state(db,identifier):
    row=db.execute("""SELECT a.claimed,a.receipt_id,r.outcome,r.verification,c.state,
        a.objective_version,o.version,o.state,p.status,
        (c.objective_id=a.objective_id AND c.tool=a.tool AND c.args_hash=a.args_hash AND c.mutating=a.mutating)
        FROM brain_planned_actions a JOIN brain_objectives o ON o.id=a.objective_id
        LEFT JOIN action_receipts r ON r.id=a.receipt_id LEFT JOIN brain_dispatch_contracts c ON c.receipt_id=r.id
        LEFT JOIN agent_proposals p ON p.id=a.proposal_id WHERE a.id=?""",(identifier,)).fetchone()
    if not row:return "missing"
    claimed,rid,outcome,verification,dispatch,version,current,goal_state,status,exact=row
    if claimed:
        from .outcomes import recovered, cases, _case_state
        if recovered(db,rid):return "observed"
        if rid and db.execute("SELECT 1 FROM brain_recovery_cases WHERE receipt_id=? AND state IN ('claimed','uncertain','reviewed')",(rid,)).fetchone() and outcome=="succeeded":
            return "uncertain"
        if outcome=="succeeded" and verification and dispatch=="dispatched" and exact:return "observed"
        if outcome=="blocked":return "blocked"
        if outcome in {"running","submitted"} and (status in {"failed","interrupted"} or goal_state=="blocked"):
            return "uncertain"
        # A missing receipt after deletion/crash is never a new action.
        return "uncertain" if outcome not in {"running","submitted"} else "dispatched"
    if goal_state in {"cancelled","superseded","completed"} or status=="rejected":return "cancelled"
    if status in {"failed","interrupted","executed"}:return "blocked"
    if version!=current:return "stale"
    if goal_state=="paused":return "paused"
    return "pending"

def _replaced(db,identifier):
    """Historical failures remain visible. Only an exact observed replacement
    of a read or never-dispatched step clears its planning blocker."""
    return any(_state(db,r[0])=="observed" for r in db.execute(
        "SELECT new_action FROM brain_action_replacements WHERE old_action=?",(identifier,)))


def _subgoal_state(db,plan,key):
    rows=db.execute("SELECT id FROM brain_planned_actions WHERE plan_id=? AND subgoal_id=? ORDER BY rowid",(plan,key)).fetchall()
    if not rows:return "unmaterialized"
    states=[_state(db,r[0]) for r in rows if not _replaced(db,r[0])]
    if all(x=="observed" for x in states):return "observed"
    for s in ("uncertain","dispatched","blocked","stale","paused","cancelled","pending"):
        if s in states:return s
    return "unmaterialized"

def _subgoal_dependencies(db,plan,key):
    return [r[0] for r in db.execute("SELECT requires_id FROM brain_subgoal_requirements WHERE plan_id=? AND subgoal_id=? ORDER BY requires_id",(plan,key))]

def _binding(db,goal,binding,tool):
    if not binding:return (None,None)
    if not isinstance(binding,(list,tuple)) or len(binding)!=2:raise ValueError("Invalid subgoal binding")
    plan,key=binding
    row=db.execute("""SELECT s.tool FROM brain_subgoals s JOIN brain_goal_plans p ON p.id=s.plan_id
        WHERE p.objective_id=? AND p.state='active' AND s.plan_id=? AND s.id=?""",(goal,plan,key)).fetchone()
    if not row or plan_kind(db,plan)!="model" or (row[0] and row[0]!=tool):raise ValueError("Subgoal does not match the active semantic objective or tool")
    return plan,key

def _requires_binding(db,goal):
    prior=active_plan(db,goal)
    return bool(prior and plan_kind(db,prior[0])=="model")

def _replay_reason(db,goal,tool,args,mutating,plan=None,key=None):
    if not mutating:return None
    from .execution import args_hash
    from .outcomes import mutation_reason
    reason=mutation_reason(db,goal,tool,args,mutating)
    if reason:return reason
    for row in db.execute("""SELECT id,plan_id,subgoal_id FROM brain_planned_actions
        WHERE objective_id=? AND tool=? AND args_hash=? AND mutating=1 AND claimed=1""",
        (goal,tool,args_hash(args))):
        if _state(db,row[0])!="observed":
            return "An exact prior mutation has an uncertain or blocked effect; inspect before retrying."
        if plan and tuple(row[1:])==(plan,key):
            return "This subgoal action was already claimed; inspect its effect before retrying."
    return None

def _prior_observation(db,goal,request,contract):
    rows=db.execute("""SELECT a.id FROM brain_planned_actions a JOIN brain_dispatch_contracts c ON c.receipt_id=a.receipt_id
        WHERE a.objective_id=? AND a.request_id IS ? AND a.proposal_id IS NULL AND c.contract_id=?
        ORDER BY a.rowid DESC LIMIT 1""",(goal,request,contract)).fetchone()
    return rows[0] if rows and _state(db,rows[0])=="observed" else None

def _insert_action(db,goal,version,request,proposal,ordinal,tool,args,mutating,binding=None):
    from .execution import args_hash
    plan,key=_binding(db,goal,binding,tool)
    aid=uuid.uuid4().hex
    db.execute("""INSERT INTO brain_planned_actions(id,objective_id,objective_version,request_id,proposal_id,ordinal,
        tool,args_hash,mutating,plan_id,subgoal_id,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (aid,goal,version,request,proposal,ordinal,tool,args_hash(args),int(mutating),plan,key,objectives.now()))
    if plan and key:
        # A fresh reviewed attempt can replace failed reads or never-dispatched
        # steps, but never a claimed mutation. The replacement counts only once
        # independently observed; original receipts remain available.
        for row in db.execute("""SELECT id,claimed,mutating FROM brain_planned_actions
            WHERE plan_id=? AND subgoal_id=? AND tool=? AND args_hash=? AND id!=?""",
            (plan,key,tool,args_hash(args),aid)).fetchall():
            if row[1] and row[2]!=0:continue
            if _state(db,row[0]) in {"uncertain","blocked","cancelled","stale"}:
                db.execute("INSERT OR IGNORE INTO brain_action_replacements VALUES(?,?)",(aid,row[0]))
    return aid

def bind_proposal(db,pid,goal,request,version,plan):
    """Project the immutable canonical proposal into actual actionable subgoals."""
    steps=plan.get("steps",[])
    if not isinstance(steps,list) or not 1<=len(steps)<=100:raise ValueError("Invalid bounded proposal step count")
    prior=[]
    for ordinal,step in enumerate(steps):
        # The proposal writer normalizes arguments with the tool registry.
        # This dependency-free projection pins the canonical bytes; the actual
        # tool registry independently validates them again before dispatch.
        tool=step.get("tool");args=step.get("args")
        if not isinstance(tool,str) or not tool or not isinstance(args,dict):
            raise ValueError("Malformed proposal action")
        mutating=step.get("mutating")
        if mutating is not None and type(mutating) is not bool:raise ValueError("Malformed mutation metadata")
        binding=step.get("brain_subgoal")
        if plan.get("brain_general_planner") and _requires_binding(db,goal) and mutating is not False and not binding:
            raise ValueError("A mutation must be bound to a planned subgoal")
        aid=_insert_action(db,goal,version,request,pid,ordinal,tool,args,mutating if mutating is not None else -1,binding)
        # Default is conservative serial order, even for independent operations.
        if prior:db.execute("INSERT INTO brain_planned_action_requirements VALUES(?,?)",(aid,prior[-1]))
        prior.append(aid)
    from .execution import ACTIVE
    current=ACTIVE.get()
    if current and current.objective==goal:
        observed=_prior_observation(db,goal,request,current.id)
        if observed:db.execute("INSERT OR IGNORE INTO brain_planned_action_requirements VALUES(?,?)",(prior[0],observed))
    # Across reviewed continuations, connect the previously observed action
    # chain. Native submitted input and failed checkpoints require their own
    # existing fresh-observation recovery, never an invented successful edge.
    previous=plan.get("continuation_of")
    if previous:
        tail=db.execute("""SELECT id FROM brain_planned_actions WHERE proposal_id=? AND objective_id=?
            ORDER BY ordinal DESC LIMIT 1""",(previous,goal)).fetchone()
        if tail and _state(db,tail[0])=="observed":
            db.execute("INSERT INTO brain_planned_action_requirements VALUES(?,?)",(prior[0],tail[0]))
    # Reject plans that schedule a bound prerequisite after its dependent.
    for aid in prior:
        row=db.execute("SELECT plan_id,subgoal_id,ordinal FROM brain_planned_actions WHERE id=?",(aid,)).fetchone()
        if not row[0]:continue
        for dep in _subgoal_dependencies(db,row[0],row[1]):
            if _subgoal_state(db,row[0],dep)=="observed":continue
            other=db.execute("""SELECT COUNT(*) FROM brain_planned_actions WHERE plan_id=? AND subgoal_id=?
                AND proposal_id=? AND ordinal<?""",(row[0],dep,pid,row[2])).fetchone()[0]
            if not other:raise ValueError("A planned prerequisite is not observed or ordered before its dependent")
            unresolved=[r for r in db.execute("""SELECT id,proposal_id,ordinal FROM brain_planned_actions
                WHERE plan_id=? AND subgoal_id=?""",(row[0],dep)) if _state(db,r[0])!="observed"]
            if any(r[1]!=pid or r[2]>=row[2] for r in unresolved):
                raise ValueError("Prerequisite has an unresolved action outside the earlier reviewed batch")
    if plan.get("brain_general_planner"):
        materialize_concrete(db,goal,request,compound=bool(plan.get("brain_compound")))

def _ready(db,aid):
    if any(_state(db,r[0])!="observed" for r in db.execute("SELECT requires_id FROM brain_planned_action_requirements WHERE action_id=?",(aid,))):
        return "A preceding planned action has no successful observation."
    row=db.execute("SELECT plan_id,subgoal_id FROM brain_planned_actions WHERE id=?",(aid,)).fetchone()
    if row and row[0]:
        if any(_subgoal_state(db,row[0],d)!="observed" for d in _subgoal_dependencies(db,row[0],row[1])):
            return "A subgoal prerequisite has not been observed."
    return None

def check_call(db,current,tool,args,mutating):
    """Check exact next proposal action or model-bound resolved action."""
    from .execution import args_hash
    if not current.objective:return None,None
    if current.proposal_id:
        row=db.execute("""SELECT id,tool,args_hash,mutating FROM brain_planned_actions
            WHERE proposal_id=? AND claimed=0 ORDER BY ordinal LIMIT 1""",(current.proposal_id,)).fetchone()
        if not row:return None,"All planned actions were claimed; no replay."
        if tuple(row[1:3])!=(tool,args_hash(args)) or row[3] not in {-1,int(mutating)}:return None,"Action is not the next exact reviewed subgoal."
        if _state(db,row[0])!="pending":return None,"Planned action is stale, cancelled, or blocked."
        binding=db.execute("SELECT plan_id,subgoal_id FROM brain_planned_actions WHERE id=?",(row[0],)).fetchone()
        reason=_replay_reason(db,current.objective,tool,args,mutating,*binding)
        return row[0],reason or _ready(db,row[0])
    if current.origin=="resolved":
        try:plan,key=_binding(db,current.objective,BINDING.get(),tool)
        except ValueError as exc:return None,str(exc)
        if PLANNER.get() and mutating and _requires_binding(db,current.objective) and not plan:
            return None,"A mutation must be bound to an active planned subgoal."
        if plan:
            if any(_subgoal_state(db,plan,d)!="observed" for d in _subgoal_dependencies(db,plan,key)):
                return None,"A subgoal prerequisite has not been observed."
        reason=_replay_reason(db,current.objective,tool,args,mutating,plan,key)
        if reason:return None,reason
    elif mutating:
        reason=_replay_reason(db,current.objective,tool,args,mutating)
        if reason:return None,reason
    return None,None

def claim_call(db,current,rid,tool,args,mutating):
    if not current.objective:return None
    aid,reason=check_call(db,current,tool,args,mutating)
    if reason:return reason
    if not aid:
        version=db.execute("SELECT version FROM brain_objectives WHERE id=?",(current.objective,)).fetchone()[0]
        # Reads/verification/native observations also remain durable, without
        # inventing dependencies between unrelated discovery/recovery attempts.
        binding=BINDING.get() if current.origin=="resolved" else None
        observed=_prior_observation(db,current.objective,current.request,current.id) if PLANNER.get() else None
        aid=_insert_action(db,current.objective,version,current.request,None,0,tool,args,mutating,binding)
        if observed:db.execute("INSERT INTO brain_planned_action_requirements VALUES(?,?)",(aid,observed))
    if db.execute("UPDATE brain_planned_actions SET claimed=1,receipt_id=?,mutating=? WHERE id=? AND claimed=0",(rid,int(mutating),aid)).rowcount!=1:
        return "Planned action already claimed."
    return None

def materialization_reason(db,goal,tool,args,mutating,binding,queued):
    """Check prerequisites before offering a reviewable batch; actual dispatch
    repeats the checks. Only preceding actions in this exact batch can defer
    a dependency. Unbound read-only discovery is permitted."""
    from .execution import args_hash
    if not goal:return None
    try:plan,key=_binding(db,goal,binding,tool)
    except ValueError as exc:return str(exc)
    reason=_replay_reason(db,goal,tool,args,mutating,plan,key)
    if reason:return reason
    if not plan:
        if mutating and _requires_binding(db,goal):return "A mutation must be bound to an active planned subgoal."
        return None
    for dep in _subgoal_dependencies(db,plan,key):
        if _subgoal_state(db,plan,dep)=="observed":continue
        if not any(s.get("brain_subgoal")==[plan,dep] for s in queued):
            return "Subgoal prerequisite "+dep+" is not observed or queued first."
    return None


def resumable(db,goal):
    """Only intact, observed graph evidence permits a cross-stream resumption.
    No executable argument or stale approval is returned."""
    if not supported(db):return False
    # Native identity/tickets cannot be restored by generic planning, even
    # when the native receipts fall outside the UI's bounded receipt list.
    if db.execute("SELECT 1 FROM brain_dispatch_contracts WHERE objective_id=? AND substr(tool,1,8)='desktop_'",(goal,)).fetchone():return False
    actions=db.execute("SELECT id FROM brain_planned_actions WHERE objective_id=?",(goal,)).fetchall()
    if not actions or any(_state(db,a[0])!="observed" for a in actions):return False
    if db.execute("""SELECT 1 FROM brain_objective_checkpoints c JOIN agent_proposals p ON p.id=c.proposal_id
         WHERE c.objective_id=? AND p.status!='executed'""",(goal,)).fetchone():return False
    if db.execute("""SELECT 1 FROM brain_dispatch_contracts c JOIN action_receipts r ON r.id=c.receipt_id
         WHERE c.objective_id=? AND (c.state!='dispatched' OR r.outcome!='succeeded' OR COALESCE(r.verification,'')='')""",(goal,)).fetchone():return False
    if db.execute("""SELECT 1 FROM brain_objective_receipts l LEFT JOIN brain_dispatch_contracts c ON c.receipt_id=l.receipt_id
         WHERE l.objective_id=? AND c.receipt_id IS NULL""",(goal,)).fetchone():return False
    return True


def has_unfinished(db,goal):
    """An operation receipt does not certify the semantic plan."""
    prior=active_plan(db,goal)
    return bool(prior and any(_subgoal_state(db,prior[0],r[0])!="observed" for r in
        db.execute("SELECT id FROM brain_subgoals WHERE plan_id=?",(prior[0],))))

def details(db,goal,limit=100):
    if not supported(db):return {}
    from .graph import query_rows
    active=active_plan(db,goal)
    subgoals=[]
    goal_state=db.execute("SELECT state FROM brain_objectives WHERE id=?",(goal,)).fetchone()
    from .execution import blockers as objective_blockers
    upstream=objective_blockers(db,goal)
    eligible=bool(goal_state and goal_state[0]=="active" and not upstream)
    if active:
        for row in query_rows(db,"SELECT id,label AS goal,criterion AS done_when,tool FROM brain_subgoals WHERE plan_id=? ORDER BY ordinal",(active[0],)):
            deps=_subgoal_dependencies(db,active[0],row["id"])
            state=_subgoal_state(db,active[0],row["id"])
            blockers=[d for d in deps if _subgoal_state(db,active[0],d)!="observed"]
            row.update({"depends_on":deps,"blocked_by":blockers,"state":state,
                        "ready":eligible and not blockers and state in {"unmaterialized","pending"} and row["id"]!="review_remaining"})
            subgoals.append(row)
    actions=query_rows(db,"""SELECT id,proposal_id,ordinal,tool,subgoal_id,receipt_id,mutating,objective_version
        FROM brain_planned_actions WHERE objective_id=? ORDER BY rowid DESC LIMIT ?""",(goal,max(1,min(200,limit))))
    for action in actions:
        aid=action["id"];state=_state(db,aid);reason=_ready(db,aid)
        action.update({"state":state,"replaced_by_observed_action":_replaced(db,aid),"ready":eligible and state=="pending" and reason is None,
                       "blocker":reason or ("Required objectives are unfinished." if upstream else None),
                       "depends_on":[r[0] for r in db.execute("SELECT requires_id FROM brain_planned_action_requirements WHERE action_id=?",(aid,))]})
    ordered=list(reversed(actions))
    source=plan_kind(db,active[0]) if active else None
    if not active and ordered:
        # Native checkpoints and typed UI actions already have an exact durable
        # graph. Expose its concrete subgoals without manufacturing a model
        # outline or changing their independent terminal-verification rules.
        source="action_graph"
        subgoals=[{"id":a["id"],"goal":"Carry out and observe "+a["tool"],
                   "done_when":"A successful receipt for this exact action; not final goal verification.",
                   "tool":a["tool"],"depends_on":a["depends_on"],
                   "blocked_by":[d for d in a["depends_on"] if _state(db,d)!="observed"],
                   "state":a["state"],"ready":a["ready"]} for a in ordered]
    return {"plan_id":active[0] if active else None,"plan_source":source,"subgoals":subgoals,"planned_actions":ordered,
            "remaining_subgoals":[s["id"] for s in subgoals if s["state"]!="observed"],
            "objective_blocked_by":upstream,
            "planning_note":"Observed operation evidence is not verified completion. Unmaterialized subgoals require further planning and normal approval."}
