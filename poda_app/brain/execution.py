"""Shared execution boundary: objective identity, resource arbitration and verified reads.

This module can restrict execution, never grant it. Original tool validation,
connector binding, native ticket/window checks and approval policies remain in
force. Receipt IDs are linked before external dispatch, including across a crash.
"""
from contextlib import contextmanager,closing
from contextvars import ContextVar
from dataclasses import dataclass,replace
import uuid
from functools import wraps
from inspect import signature
from threading import Lock,RLock
import json,hashlib
from . import objectives,progress
VERSION="single-brain-execution-v1"
ACTIVE=ContextVar("brain_execution_scope",default=None)
VERIFY_BATCH=ContextVar("brain_verification_batch",default=None)
_LOCKS={name:RLock() for name in ("desktop","filesystem","calendar","mail","messaging","github","automation","memory","other")}

def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS brain_objective_dependencies(
        objective_id TEXT NOT NULL REFERENCES brain_objectives(id) ON DELETE CASCADE,
        requires_id TEXT NOT NULL REFERENCES brain_objectives(id) ON DELETE CASCADE,
        PRIMARY KEY(objective_id,requires_id),CHECK(objective_id!=requires_id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_objective_hierarchy(
        child_id TEXT PRIMARY KEY REFERENCES brain_objectives(id) ON DELETE CASCADE,
        parent_id TEXT NOT NULL REFERENCES brain_objectives(id) ON DELETE CASCADE,
        CHECK(child_id!=parent_id))""")
    db.execute("CREATE INDEX IF NOT EXISTS brain_objective_children ON brain_objective_hierarchy(parent_id)")
    db.execute("""CREATE VIEW IF NOT EXISTS brain_objective_requirements AS
        SELECT objective_id,requires_id FROM brain_objective_dependencies
        UNION SELECT parent_id,child_id FROM brain_objective_hierarchy""")
    db.execute("INSERT OR IGNORE INTO schema_migrations VALUES('single-brain-hierarchy-v1',?)",(objectives.now(),))
    db.execute("""CREATE TABLE IF NOT EXISTS brain_objective_policy(
        objective_id TEXT PRIMARY KEY REFERENCES brain_objectives(id) ON DELETE CASCADE,
        priority INTEGER NOT NULL DEFAULT 0 CHECK(priority BETWEEN -10 AND 10))""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_objective_review(
        objective_id TEXT PRIMARY KEY REFERENCES brain_objectives(id) ON DELETE CASCADE,
        sealed INTEGER NOT NULL CHECK(sealed IN (0,1)))""")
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
    db.execute("""CREATE TABLE IF NOT EXISTS brain_dispatch_contracts(
        receipt_id TEXT PRIMARY KEY REFERENCES action_receipts(id) ON DELETE CASCADE,
        contract_id TEXT NOT NULL, session_id TEXT NOT NULL, objective_id TEXT REFERENCES brain_objectives(id) ON DELETE CASCADE,
        origin TEXT NOT NULL, mode TEXT NOT NULL, request_id TEXT, tool TEXT NOT NULL,
        args_hash TEXT NOT NULL, mutating INTEGER NOT NULL CHECK(mutating IN (0,1)),
        state TEXT NOT NULL CHECK(state IN ('prepared','dispatched')), created_at TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_proposal_contracts(
        proposal_id TEXT PRIMARY KEY REFERENCES agent_proposals(id) ON DELETE CASCADE,
        contract_id TEXT NOT NULL, session_id TEXT NOT NULL,
        objective_id TEXT REFERENCES brain_objectives(id) ON DELETE CASCADE,
        request_id TEXT, mode TEXT NOT NULL, plan_hash TEXT NOT NULL, created_at TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_proposal_revisions(
        proposal_id TEXT PRIMARY KEY REFERENCES brain_proposal_contracts(proposal_id) ON DELETE CASCADE,
        objective_version INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_dispatch_revisions(
        receipt_id TEXT PRIMARY KEY REFERENCES brain_dispatch_contracts(receipt_id) ON DELETE CASCADE,
        objective_version INTEGER NOT NULL)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_objective_version_invalidates_verification
        AFTER UPDATE OF version ON brain_objectives
        WHEN NEW.version!=OLD.version AND NEW.state!='completed' BEGIN
        UPDATE brain_objective_criteria SET receipt_id=NULL WHERE objective_id=NEW.id;
        DELETE FROM brain_goal_verifications WHERE objective_id=NEW.id;
        END""")
    db.execute("INSERT OR IGNORE INTO schema_migrations VALUES('single-brain-dispatch-revision-v1',?)",(objectives.now(),))
    db.execute("INSERT OR IGNORE INTO schema_migrations VALUES('single-brain-proposal-revision-v1',?)",(objectives.now(),))
    from .provider_dispatch import install as install_provider_dispatch
    install_provider_dispatch(db)
    from .unattended import install as install_unattended
    install_unattended(db)
    from .planning import install as install_planning
    install_planning(db)
    from .progression import install as install_progression
    install_progression(db)
    from .outcomes import install as install_outcomes
    install_outcomes(db)
    from . import consolidation
    if consolidation.supported(db):consolidation.install_proofs(db)
    db.execute("INSERT OR IGNORE INTO schema_migrations VALUES('single-brain-contract-enforcement-v1',?)",(objectives.now(),))
    # A deleted verifier invalidates completion, not just its display.
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_verify_receipt_removed BEFORE DELETE ON action_receipts BEGIN
        UPDATE brain_objectives SET state='blocked',version=version+1,updated_at=STRFTIME('%Y-%m-%dT%H:%M:%fZ','now')
        WHERE state='completed' AND id IN (SELECT objective_id FROM brain_objective_criteria WHERE receipt_id=OLD.id);
        UPDATE brain_objective_criteria SET receipt_id=NULL WHERE receipt_id=OLD.id;
        END""")
    return bool(db.execute("INSERT OR IGNORE INTO schema_migrations VALUES(?,?)",(VERSION,objectives.now())).rowcount)

def installed(db):
    from .planning import supported
    return db.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name IN ('brain_dispatch','brain_dispatch_contracts','brain_proposal_contracts')").fetchone()[0]==3 and supported(db)

def domain(tool):
    if tool.startswith("desktop"):return "desktop"
    if tool.startswith(("fs_","sandbox_","repository_","run_","code_")):return "filesystem"
    if tool.startswith(("notion_","notion.","calendar.","project_task_","project_checklist_","project_manager_","workload_")):return "calendar"
    if tool.startswith(("mail_","mail.")):return "mail"
    if tool.startswith(("software_","software.")):return "filesystem"
    if tool.startswith(("messages_","messages.")):return "messaging"
    if tool.startswith("github_"):return "github"
    if tool.startswith(("daily_updates_","records_daily_")):return "automation"
    if tool.startswith(("records_workload_","records_project_","records_checklist")):return "calendar"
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
    return [r[0] for r in db.execute("""SELECT d.requires_id FROM brain_objective_requirements d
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
           SELECT ? UNION SELECT d.requires_id FROM brain_objective_requirements d JOIN upstream u ON d.objective_id=u.id
        ) SELECT 1 FROM upstream WHERE id=?""",(dep,goal)).fetchone()
        if cycle:raise ValueError("Dependency cycle")
    if db.execute("UPDATE brain_objectives SET version=version+1,updated_at=? WHERE id=? AND version=?",(objectives.now(),goal,version)).rowcount!=1:raise ValueError("Objective revision changed")
    db.execute("INSERT OR REPLACE INTO brain_objective_policy VALUES(?,?)",(goal,priority))
    db.execute("DELETE FROM brain_objective_dependencies WHERE objective_id=?",(goal,))
    db.executemany("INSERT INTO brain_objective_dependencies VALUES(?,?)",[(goal,d) for d in deps])
    return version+1

def configure_parent(db,child,version,parent,parent_version=None):
    """Relate existing user-authored goals without creating any execution grant."""
    current=db.execute("SELECT version,state FROM brain_objectives WHERE id=?",(child,)).fetchone()
    if not current or current[0]!=version or current[1] in progress.TERMINAL:
        raise ValueError("Child revision changed or is terminal")
    previous=db.execute("SELECT parent_id FROM brain_objective_hierarchy WHERE child_id=?",(child,)).fetchone()
    old=previous[0] if previous else None
    if old==parent:return version
    for pid in {p for p in (old,parent) if p}:
        row=db.execute("SELECT version,state FROM brain_objectives WHERE id=?",(pid,)).fetchone()
        if not row or row[1] in progress.TERMINAL or (pid==parent and row[0]!=parent_version):
            raise ValueError("Parent revision changed or is terminal")
    if parent:
        cycle=db.execute("""WITH RECURSIVE upstream(id) AS (
          SELECT ? UNION SELECT d.requires_id FROM brain_objective_requirements d JOIN upstream u ON d.objective_id=u.id
          ) SELECT 1 FROM upstream WHERE id=?""",(child,parent)).fetchone()
        if cycle:raise ValueError("Objective hierarchy would create a dependency cycle")
    db.execute("DELETE FROM brain_objective_hierarchy WHERE child_id=?",(child,))
    if parent:db.execute("INSERT INTO brain_objective_hierarchy VALUES (?,?)",(child,parent))
    for identifier in {p for p in (child,old,parent) if p}:
        db.execute("UPDATE brain_objectives SET version=version+1,updated_at=? WHERE id=?",(objectives.now(),identifier))
        db.execute("UPDATE brain_objective_criteria SET receipt_id=NULL WHERE objective_id=?",(identifier,))
    return version+1

def policy(db,goal):
    if not installed(db):return {}
    from .graph import query_rows
    p=db.execute("SELECT priority FROM brain_objective_policy WHERE objective_id=?",(goal,)).fetchone()
    sealed=db.execute("SELECT sealed FROM brain_objective_review WHERE objective_id=?",(goal,)).fetchone()
    from .scheduler import status as schedule_status
    from .plan_jobs import status as plan_status
    from .progression import status as replan_status
    from .outcomes import details as outcome_details
    parent=db.execute("SELECT parent_id FROM brain_objective_hierarchy WHERE child_id=?",(goal,)).fetchone()
    rev=db.execute("SELECT version FROM brain_objectives WHERE id=?",(goal,)).fetchone()
    return {"objective_version":rev[0] if rev else None,"parent_id":parent[0] if parent else None,"children":[r[0] for r in db.execute("SELECT child_id FROM brain_objective_hierarchy WHERE parent_id=? ORDER BY child_id",(goal,))],"schedule":schedule_status(db,goal),"scheduled_plans":plan_status(db,goal),"replan":replan_status(db,goal),"criteria_sealed":bool(sealed and sealed[0]),"priority":p[0] if p else 0,"dependencies":[r[0] for r in db.execute("SELECT requires_id FROM brain_objective_dependencies WHERE objective_id=?",(goal,))],
            "blocked_by":blockers(db,goal),"criteria":query_rows(db,"SELECT * FROM brain_objective_criteria WHERE objective_id=? ORDER BY rowid",(goal,)),**outcome_details(db,goal)}

def ready(db,session=None):
    goals=objectives.list_goals(db,session,active_only=True,limit=100)
    return sorted(goals,key=lambda g:(bool(g.get("blocked_by")) or g["state"]=="blocked",-g.get("priority",0),g["created_at"],g["id"]))

# Exact readback only. Scope must be explicit and stable across provider changes.
# Avoid implicit calendar destination/account selectors, external content and
# arbitrary model-defined code. Add further typed readbacks as connectors expose
# stable resource IDs.
READBACK={"fs_read":("path",{"sha256"}),"sandbox_read":("path",{"sha256"}),
          "mail_read":("message_id",{"read","flagged","mailbox"}),
          "desktop_native_observe":(None,{"element"}),
          "notion_calendar_read":("page_id",{"event"}),
          "github_read_file":("path",{"blob"}),
          "project_manager_detail":("project_id",{"task"}),
          "workload_details":("item_id",{"fields"}),
          "daily_updates_list":(None,{"schedule"}),
          "messages_read":("conversation_id",{"message"})}

def validate_expected(tool,clean,field,expected):
    import re
    from .verification import validate_typed
    if validate_typed(tool,clean,field,expected):return
    if field=="sha256":
        if not isinstance(expected,str) or not re.fullmatch(r"[0-9a-f]{64}",expected):raise ValueError("Expected SHA-256 must be lowercase hexadecimal")
    elif tool=="mail_read":
        if not isinstance(clean.get("account_id"),str) or not clean["account_id"]:raise ValueError("Explicit email account required")
        if field in {"read","flagged"} and type(expected) is not bool:raise ValueError("Expected boolean")
        if field=="mailbox" and (not isinstance(expected,str) or not expected or len(expected)>200):raise ValueError("Expected exact mailbox")
    elif tool=="desktop_native_observe":
        if not isinstance(expected,dict) or set(expected)!={"bundle","window","role","title","value"}:raise ValueError("Require exact bundle, window title, element role, title and value")
        if any(not isinstance(v,str) or len(v)>500 for v in expected.values()) or not all(expected[k] for k in ("bundle","window","role","title")):raise ValueError("Invalid exact element criterion")
        if any(k in expected["title"].casefold() for k in ("password","secret","token","credential")):raise ValueError("Sensitive UI criterion not supported")

def check_value(tool,field,expected,args,payload):
    from .verification import compare_typed
    typed=compare_typed(tool,field,expected,args,payload)
    if typed is not None:return typed
    if tool=="mail_read":
        return payload.get("id")==args.get("message_id") and payload.get("account_id")==args.get("account_id") and field in payload and type(payload[field]) is type(expected) and payload[field]==expected
    if tool=="desktop_native_observe":
        identity=payload.get("identity") or {}
        if identity.get("bundle")!=expected["bundle"] or identity.get("window_title")!=expected["window"]:return False
        elements=[e for e in payload.get("elements",[]) if e.get("role")==expected["role"] and e.get("title")==expected["title"] and e.get("value")==expected["value"]]
        return len(elements)==1
    if tool in {"fs_read","sandbox_read"}:
        from pathlib import Path
        actual=payload.get("path" if tool=="fs_read" else "filename")
        if not isinstance(actual,str) or not isinstance(args.get("path"),str):return False
        if tool=="fs_read" and Path(actual).resolve()!=Path(args["path"]).expanduser().resolve():return False
        if tool=="sandbox_read" and actual!=args["path"]:return False
    return field in payload and canonical(payload[field])==canonical(expected)

def seal(db,goal,version,confirm):
    if not confirm or not db.execute("SELECT 1 FROM brain_objective_criteria WHERE objective_id=?",(goal,)).fetchone():raise ValueError("Review all required criteria before sealing")
    if db.execute("UPDATE brain_objectives SET version=version+1,updated_at=? WHERE id=? AND version=? AND state IN ('active','paused','blocked')",(objectives.now(),goal,version)).rowcount!=1:raise ValueError("Objective revision changed")
    db.execute("INSERT OR REPLACE INTO brain_objective_review VALUES(?,1)",(goal,))
    # A seal cannot reuse evidence gathered before the reviewed criterion set.
    db.execute("UPDATE brain_objective_criteria SET receipt_id=NULL WHERE objective_id=?",(goal,))
    return version+1

def add_criterion(db,goal,version,tool,args,field,expected):
    import uuid,re
    from ..agent import tools
    if tool not in READBACK or tools.TOOLS[tool]["mutating"]:raise ValueError("Unsupported stable readback")
    key,fields=READBACK[tool]
    clean=tools.validate_args(tool,args)
    if (key and (not isinstance(clean.get(key),str) or not clean[key])) or field not in fields:raise ValueError("Exact resource and supported field required")
    validate_expected(tool,clean,field,expected)
    from ..security.redact import redact_obj
    if redact_obj(clean)!=clean or redact_obj(expected)!=expected:raise ValueError("Recognized secret in criterion")
    if db.execute("UPDATE brain_objectives SET version=version+1,updated_at=? WHERE id=? AND version=? AND state IN ('active','paused','blocked')",(objectives.now(),goal,version)).rowcount!=1:raise ValueError("Objective revision changed")
    db.execute("INSERT OR REPLACE INTO brain_objective_review VALUES(?,0)",(goal,))
    db.execute("UPDATE brain_objective_criteria SET receipt_id=NULL WHERE objective_id=?",(goal,))
    identifier=uuid.uuid4().hex
    db.execute("INSERT INTO brain_objective_criteria(id,objective_id,tool,args_json,field,expected_json) VALUES(?,?,?,?,?,?)",(identifier,goal,tool,canonical(clean),field,canonical(expected)))
    return identifier

@dataclass(frozen=True)
class ExecutionContract:
    id: str
    session: str
    objective: str | None
    mode: str
    origin: str
    request: str | None = None
    unresolved: bool = False
    exact: tuple = ()
    objective_version: int | None = None
    plugin: str | None = None
    unattended: str | None = None
    proposal_id: str | None = None

MODES={"answer","read","mutate","unknown"}
ORIGINS={"resolved","direct","approved","verification","artifact"}

def session_key(session):
    return session or ""

def args_hash(args):
    return hashlib.sha256(canonical(args or {}).encode()).hexdigest()

def call_key(tool,args):
    return (tool,args_hash(args))

@contextmanager
def _activate(contract):
    token=ACTIVE.set(contract)
    try:yield contract
    finally:ACTIVE.reset(token)

@contextmanager
def scope(resolution=None,goal=None,session=None):
    """Only the actual resolver or explicit readback scope can enter here."""
    from .context import Resolution
    if resolution is not None:
        if not isinstance(resolution,Resolution) or resolution.operation_mode not in MODES or not resolution.method:
            raise ValueError("Invalid Brain resolution")
        from . import unattended
        occurrence=unattended.ACTIVE.get()
        if occurrence and (resolution.session_id!=occurrence.session or resolution.original!=occurrence.command or resolution.history_allowed or resolution.objective_id):
            raise PermissionError("Unattended resolution differs from its authenticated request")
        value=ExecutionContract(uuid.uuid4().hex,session_key(resolution.session_id),resolution.objective_id,
            resolution.operation_mode,"resolved",resolution.request_id,bool(resolution.unresolved_references),objective_version=resolution.objective_revision,plugin=getattr(resolution.route,"plugin",None),unattended=occurrence.identity if occurrence else ("unbound" if resolution.unattended else None))
        existing=ACTIVE.get()
        if existing and existing.origin=="resolved" and (existing.session,existing.objective,existing.mode,existing.request,existing.unresolved,existing.plugin,existing.unattended,existing.objective_version)==(value.session,value.objective,value.mode,value.request,value.unresolved,value.plugin,value.unattended,value.objective_version):
            value=existing
    elif goal and session:
        value=ExecutionContract(uuid.uuid4().hex,session_key(session),goal,"read","verification")
    else:
        raise ValueError("No cognitive resolution or verified objective supplied")
    with _activate(value):yield value

def execute_project_confirmation(res,message,tool,args,session):
    """An exact current-user project confirmation under resolved authority."""
    from .context import Resolution
    from ..agent import tools
    if (not isinstance(res,Resolution) or res.unattended or res.unresolved_references or
            res.session_id!=session or res.original.strip()!=message.strip() or
            tool not in {"project_task_update","project_checklist_confirm"}):
        raise ValueError("Project confirmation is not bound to the current resolved request.")
    clean=tools.validate_args(tool,args)
    with scope(res) as parent:
        with _activate(replace(parent,mode="mutate",exact=(call_key(tool,clean),))):
            return tools.execute(tool,args,approved=True,session_id=session)


@contextmanager
def direct_scope(tool,args,session=None,goal=None,*,artifact=False):
    """An explicit typed UI operation, bound to exactly one tool and argument set.

    Never call this from the model planner as a fallback for missing resolution.
    Artifact creation is a bounded child of an actual resolved chat request.
    """
    from ..agent import tools
    clean=tools.validate_args(tool,args) if not artifact else args
    parent=ACTIVE.get()
    if artifact and (not parent or parent.origin!="resolved" or parent.session!=session_key(session) or parent.unresolved or tool!="sandbox_write"):
        raise ValueError("Missing resolved artifact request")
    from .unattended import ACTIVE as unattended_scope
    if unattended_scope.get():raise ValueError("Unattended requests cannot create direct UI authority")
    if parent and not artifact:raise ValueError("Direct UI scope cannot replace an active cognitive contract")
    if artifact:goal=parent.objective
    value=ExecutionContract(uuid.uuid4().hex,session_key(session),goal,
        "mutate" if tools.TOOLS[tool]["mutating"] else "read","artifact" if artifact else "direct",
        parent.request if artifact else None,False,(call_key(tool,clean),))
    with _activate(value):yield value

@contextmanager
def rendered_artifact_scope(db,session,message_id,args):
    """Exact local upload of an existing user-requested diagram response."""
    if ACTIVE.get():raise ValueError("Rendered upload cannot replace an active contract")
    row=db.execute("SELECT 1 FROM messages WHERE id=? AND session_id=? AND role='assistant' AND model='diagram-image'",(message_id,session)).fetchone()
    if not row or args.get("message_id")!=message_id:raise ValueError("Unknown rendered response")
    goal=db.execute("""SELECT l.objective_id FROM brain_objective_events l JOIN brain_objectives o ON o.id=l.objective_id
        WHERE l.event_id=? AND o.state IN ('active','blocked')""",(message_id,)).fetchall()
    objective=goal[0][0] if len(goal)==1 and compatible(db,goal[0][0],session) else None
    with _activate(ExecutionContract(uuid.uuid4().hex,session_key(session),objective,"mutate","artifact",message_id,False,(call_key("sandbox_write",args),))) as contract:
        yield contract

# Legacy structured Notion UI operations are not exposed as model-callable tools.
# They use the same durable dispatch contract and locks as registered tools.
CONNECTOR_UI_WRITES=frozenset({"notion.create_event","notion.update_event","notion.archive_event",
    "notion.create_page","notion.update_page","notion.change_commitment"})

@contextmanager
def connector_ui_scope(tool,args,session=None):
    if tool not in CONNECTOR_UI_WRITES or not isinstance(args,dict):
        raise ValueError("Unknown structured connector operation")
    if ACTIVE.get() is not None:
        raise ValueError("Structured UI operations cannot replace an existing cognitive scope")
    value=ExecutionContract(uuid.uuid4().hex,session_key(session),None,"mutate","direct",
                            None,False,(call_key(tool,args),))
    with _activate(value):yield value

def bind_connector_proposal(db,pid,tool,args,session=None):
    if tool!="notion.create_event":
        raise ValueError("Unsupported mapped proposal")
    with connector_ui_scope(tool,args,session):
        bind_proposal(db,pid)

def claim_connector_proposal(db,pid,plan,session):
    """Called inside an immediate transaction, after live connector validation."""
    current=ACTIVE.get()
    row=db.execute("""SELECT p.session_id,p.plan_json,p.status,c.contract_id,c.plan_hash
      FROM agent_proposals p JOIN brain_proposal_contracts c ON c.proposal_id=p.id
      WHERE p.id=?""",(pid,)).fetchone()
    if (not current or current.origin!="approved" or not row or row[2]!="proposed"
        or session_key(row[0])!=session_key(session) or current.session!=session_key(session)
        or row[3]!=current.id or hashlib.sha256(row[1].encode()).hexdigest()!=row[4]
        or canonical(json.loads(row[1]))!=canonical(plan)):
        raise ValueError("Mapped proposal changed, closed or lacks a reviewed cognitive contract")
    if db.execute("UPDATE agent_proposals SET status='running' WHERE id=? AND status='proposed'",(pid,)).rowcount!=1:
        raise ValueError("Mapped proposal already claimed")

@contextmanager
def connector_ui_dispatch(tool,target,args,session=None,*,proposal=None):
    """Claim the exact UI operation under the shared execution and calendar locks.

    The mapped creation path requires an immutable reviewed proposal. Direct UI
    operations cannot replace an existing model scope. No new grant is created.
    """
    from ..agent import receipts
    from ..runtime.db import connect
    from ..connectors.calendar import service as calendars
    from ..connectors.notion import mapping
    from contextlib import nullcontext
    if tool not in CONNECTOR_UI_WRITES:raise ValueError("Unknown structured connector operation")
    current=ACTIVE.get()
    if tool=="notion.create_event":
        if not current or current.origin!="approved" or not proposal:
            raise ValueError("Mapped creation requires a reviewed cognitive proposal")
    elif current or proposal:
        raise ValueError("Connector UI execution cannot bypass an active cognitive scope")
    with (nullcontext() if current else connector_ui_scope(tool,args,session)):
        with arbitration(tool) as acquired:
            if not acquired:raise ValueError("Calendar resource busy")
            with calendars._lock:
                permission="insert" if tool in {"notion.create_event","notion.create_page"} else "update"
                cfg=mapping.require_write(permission)
                expected=(proposal[1]["data_source_id"] if proposal else
                          args["parent"]["data_source_id"] if tool=="notion.create_page" else args["data_source_id"])
                if cfg["data_source_id"]!=expected:raise ValueError("Notion destination changed; prepare a new operation")
                rid=receipts.open_receipt(tool,target,args,approved=True,session_id=session,mutating=True)
                try:
                    with closing(connect()) as db,db:
                        db.execute("BEGIN IMMEDIATE")
                        reason=before_dispatch(db,rid,tool,True,args)
                        if reason:raise ValueError(reason)
                        if proposal:
                            claim_connector_proposal(db,proposal[0],proposal[1],session)
                            db.execute("UPDATE agent_proposals SET receipt_ids_json=? WHERE id=?",
                                       (json.dumps([rid]),proposal[0]))
                except Exception as exc:
                    receipts.close_receipt(rid,"blocked","No handler dispatched",error=str(exc))
                    raise
                from .provider_dispatch import ui_effect
                if proposal:effect=proposal[1]["payload"]
                elif tool=="notion.create_page":effect=args
                elif tool=="notion.archive_event":effect={"in_trash":True}
                elif tool=="notion.change_commitment":effect={"properties":{"Commitment":{"select":({"name":args["commitment"]} if args["commitment"] else None)}}}
                else:effect=args["payload"]
                try:
                    with ui_effect(rid,tool,args,effect):yield rid
                finally:
                    receipt=receipts.get_receipt(rid)
                    if receipt and receipt.get("outcome")=="running":
                        receipts.close_receipt(rid,"unverified",None,"Connector effect uncertain; inspect before retrying")
                    with closing(connect()) as db,db:
                        observe(db,rid,tool,args,{},True)
                        if proposal:
                            db.execute("UPDATE agent_proposals SET status='interrupted' WHERE id=? AND status='running'",
                                       (proposal[0],))


def resolved_plan(fn):
    """Common entry for standalone, remote, scheduled and chat planners."""
    sig=signature(fn)
    @wraps(fn)
    def run(*args,**kwargs):
        bound=sig.bind_partial(*args,**kwargs)
        res=bound.arguments.get("brain_resolution")
        session=bound.arguments.get("session_id")
        if res is None:
            from .context import resolve
            message=bound.arguments["message"]
            unattended=bool(bound.arguments.get("unattended"))
            res=resolve(message,message,session_key(session),use_memory=not unattended,ephemeral=unattended)
            bound.arguments["brain_resolution"]=res
            if "recalled_context" in sig.parameters:
                bound.arguments["recalled_context"]=(bound.arguments.get("recalled_context") or "")+"\n"+res.prompt(2500)
        if bound.arguments.get("unattended"):res.unattended=True
        if session_key(res.session_id)!=session_key(session):raise ValueError("Cognitive scope belongs to another session")
        with scope(res):return fn(*bound.args,**bound.kwargs)
    return run

def bind_proposal(db,pid):
    """Commit the contract together with the exact plan, before emitting a proposal."""
    current=ACTIVE.get()
    if not installed(db) or not current or current.origin not in {"resolved","direct"}:raise ValueError("Proposal lacks resolved cognitive contract")
    if current.objective and current.objective_version is not None and not db.execute("SELECT 1 FROM brain_objectives WHERE id=? AND version=? AND state IN ('active','blocked')",(current.objective,current.objective_version)).fetchone():raise ValueError("Objective revision changed while planning")
    row=db.execute("SELECT session_id,plan_json FROM agent_proposals WHERE id=?",(pid,)).fetchone()
    if not row or session_key(row[0])!=current.session:raise ValueError("Proposal session mismatch")
    if current.unattended:raise ValueError("Unattended request cannot create an interactive proposal")
    if current.unresolved:raise ValueError("Unresolved target cannot produce an actionable proposal")
    if current.plugin:
        from ..chat.plugins import authorize
        plan=json.loads(row[1])
        for step in plan.get("steps",[]):
            if not authorize(current.plugin,step["tool"],step["args"])[0]:raise ValueError("Proposal exceeds selected plugin scope")
        plan["brain_plugin"]=current.plugin
        serialized=json.dumps(plan,default=str)
        db.execute("UPDATE agent_proposals SET plan_json=? WHERE id=?",(serialized,pid))
        row=(row[0],serialized)
    from . import progression
    worker=progression.ACTIVE.get()
    plan=json.loads(row[1])
    if worker and worker["kind"]=="replan":progression.bind_draft(db,current,pid,plan)
    elif plan.get("brain_replan"):raise ValueError("Autonomous draft requires its exact live lease")
    if current.origin=="direct":
        steps=json.loads(row[1]).get("steps",[])
        if len(steps)!=1 or tuple(call_key(step["tool"],step["args"]) for step in steps)!=current.exact:raise ValueError("Direct proposal does not match reviewed operation")
    if current.objective:
        if not compatible(db,current.objective,row[0]):raise ValueError("Objective is not attached to this session")
        objectives.link(db,current.objective,"proposal",pid)
        if objectives.by_proposal(db,pid)!=current.objective:raise ValueError("Failed objective binding")
    db.execute("INSERT INTO brain_proposal_contracts VALUES(?,?,?,?,?,?,?,?)",
        (pid,current.id,current.session,current.objective,current.request,current.mode,hashlib.sha256(row[1].encode()).hexdigest(),objectives.now()))
    if current.objective:
        version,state=db.execute("SELECT version,state FROM brain_objectives WHERE id=?",(current.objective,)).fetchone()
        if state not in {"active","blocked"}:raise ValueError("Resume the objective before reviewing a new plan")
        db.execute("INSERT INTO brain_proposal_revisions VALUES(?,?)",(pid,version))
        from .planning import bind_proposal as bind_actions
        bind_actions(db,pid,current.objective,current.request,version,json.loads(row[1]))

def proposal_revision(db,pid,goal):
    if not goal:return None
    row=db.execute("""SELECT r.objective_version,o.version,o.state
        FROM brain_proposal_revisions r JOIN brain_proposal_contracts c ON c.proposal_id=r.proposal_id
        JOIN brain_objectives o ON o.id=c.objective_id WHERE r.proposal_id=? AND o.id=?""",(pid,goal)).fetchone()
    if not row or row[0]!=row[1] or row[2] not in {"active","blocked"}:raise ValueError("Objective changed after proposal review; prepare a fresh plan")
    return row[0]

def approved_plan(fn):
    @wraps(fn)
    def run(proposal_id,*args,**kwargs):
        from ..runtime.db import connect
        with closing(connect()) as db:
            if not installed(db):raise ValueError("Brain contract schema unavailable")
            proposal=db.execute("SELECT session_id,plan_json,status FROM agent_proposals WHERE id=?",(proposal_id,)).fetchone()
            if not proposal:raise KeyError("Proposal not found")
            row=db.execute("""SELECT contract_id,session_id,objective_id,request_id,mode,plan_hash
                  FROM brain_proposal_contracts WHERE proposal_id=?""",(proposal_id,)).fetchone()
            if not row:raise ValueError("This proposal predates cognitive enforcement. Prepare a new proposal; do not replay it.")
            if session_key(proposal[0])!=row[1] or hashlib.sha256(proposal[1].encode()).hexdigest()!=row[5]:raise ValueError("Proposal identity or plan changed; review a new proposal")
            if row[2] and (not compatible(db,row[2],proposal[0]) or objectives.by_proposal(db,proposal_id)!=row[2]):
                raise ValueError("Proposal objective lineage changed")
            version=proposal_revision(db,proposal_id,row[2])
            plan=json.loads(proposal[1])
            exact=tuple(call_key(step["tool"],step["args"]) for step in plan["steps"])
            # Existing pre-migration proposals retain their original reviewed hash;
            # materialize the exact graph only for a pending, untouched proposal.
            if row[2] and proposal[2]=="pending" and not db.execute("SELECT 1 FROM brain_planned_actions WHERE proposal_id=?",(proposal_id,)).fetchone():
                from .planning import bind_proposal as bind_actions
                bind_actions(db,proposal_id,row[2],row[3],version,plan)
                db.commit()
            value=ExecutionContract(row[0],row[1],row[2],row[4],"approved",row[3],False,exact,version,plan.get("brain_plugin"),proposal_id=proposal_id if row[2] else None)
        with _activate(value):return fn(proposal_id,*args,**kwargs)
    return run

def validate_scope(db,tool,session,mutating,args=None):
    current=ACTIVE.get()
    if not installed(db):return "Brain execution contract schema unavailable."
    if not isinstance(current,ExecutionContract) or current.origin not in ORIGINS or current.mode not in MODES:return "Missing validated cognitive execution contract."
    if current.session!=session_key(session):return "Cognitive contract belongs to a different session."
    from . import progression
    reason=progression.scope_reason(db,current,tool)
    if reason:return reason
    from . import unattended
    reason=unattended.validate(db,current,tool,args or {},mutating)
    if reason:return reason
    if current.plugin:
        from ..chat.plugins import authorize
        permitted,reason=authorize(current.plugin,tool,args or {})
        if not permitted:return reason
    if tool=="project_checklist_confirm" and (args or {}).get("session_id")!=current.session:return "Checklist belongs to another session."
    if current.objective and not compatible(db,current.objective,session):return "Objective lineage is missing or incompatible."
    if current.objective and current.objective_version is not None:
        row=db.execute("SELECT version,state FROM brain_objectives WHERE id=?",(current.objective,)).fetchone()
        if not row or row[0]!=current.objective_version or row[1] not in {"active","blocked"}:return "Objective revision changed after review."
    if current.unresolved and mutating:return "Unresolved cognitive target; no mutation dispatched."
    if current.exact and call_key(tool,args) not in current.exact:return "Operation is outside the exact cognitive contract."
    if current.origin=="verification" and mutating:return "Verification cannot dispatch mutations."
    if current.mode in ("answer","read") and mutating and tool not in {"desktop_native_connect","desktop_native_launch","desktop_native_launch_script"}:
        return "Resolved operation is read/answer only; no mutation dispatched."
    if current.mode in ("answer","read") and tool=="desktop_native_connect" and (args or {}).get("mode")!="observe":
        return "Read-only resolution cannot authorize window editing."
    return None

def open_dispatch(db,rid,tool,session,mutating,args=None):
    """Bind a dispatch to a verified scope. Unbound audit receipts never authorize handlers."""
    reason=validate_scope(db,tool,session,mutating,args)
    if reason:return reason
    current=ACTIVE.get()
    if current.objective:
        objectives.link(db,current.objective,"receipt",rid)
        if not db.execute("SELECT 1 FROM brain_objective_receipts WHERE objective_id=? AND receipt_id=?",(current.objective,rid)).fetchone():
            return "Failed to bind receipt to objective."
        db.execute("INSERT INTO brain_dispatch VALUES(?,?,?,?)",(rid,current.objective,domain(tool),int(mutating)))
    db.execute("INSERT INTO brain_dispatch_contracts VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
               (rid,current.id,current.session,current.objective,current.origin,current.mode,current.request,tool,args_hash(args),int(mutating),"prepared",objectives.now()))
    if current.objective:bind_dispatch_revision(db,rid,current.objective)
    return None

def bind_dispatch_revision(db,rid,goal):
    db.execute("""INSERT INTO brain_dispatch_revisions SELECT ?,version FROM brain_objectives WHERE id=?""",(rid,goal))

def fresh_observation(db,goal,rid):
    """Evidence must be a claimed read of the current active revision, after writes."""
    from . import outcomes
    return bool(db.execute("""SELECT 1 FROM brain_dispatch_contracts c
        JOIN brain_dispatch_revisions v ON v.receipt_id=c.receipt_id
        JOIN brain_objectives o ON o.id=c.objective_id
        JOIN action_receipts r ON r.id=c.receipt_id
        WHERE c.receipt_id=? AND o.id=? AND o.version=v.objective_version
        AND o.state IN ('active','blocked') AND c.state='dispatched' AND c.mutating=0
        AND r.outcome='succeeded' AND r.verification IS NOT NULL AND r.verification!=''""",(rid,goal)).fetchone()) and outcomes.fresh_clock(db,rid,goal)

def check_dispatch(db,rid,tool,mutating,args=None):
    if not installed(db):return "Brain execution contract schema unavailable."
    row=db.execute("""SELECT contract_id,session_id,objective_id,origin,mode,tool,args_hash,mutating,state
        FROM brain_dispatch_contracts WHERE receipt_id=?""",(rid,)).fetchone()
    if not row:return "Missing durable cognitive dispatch binding."
    current=ACTIVE.get()
    if not current:return "Missing active cognitive scope."
    from . import plan_jobs
    scheduled=plan_jobs.ACTIVE_PLAN.get()
    if scheduled:
        if current.origin!="approved" or current.id!=scheduled["contract_id"] or current.objective!=scheduled["objective_id"]:
            return "Scheduled execution scope does not match its reviewed proposal."
        try:plan_jobs.assert_lease(db,scheduled)
        except ValueError as exc:return str(exc)
    reason=validate_scope(db,tool,current.session,mutating,args)
    if reason:return reason
    if tuple(row[:8])!=(current.id,current.session,current.objective,current.origin,current.mode,tool,args_hash(args),int(mutating)):
        return "Cognitive dispatch identity changed."
    if row[8]!="prepared":return "This dispatch was already claimed; inspect the effect before retrying."
    if current.objective:
        goal=current.objective
        state=db.execute("SELECT state FROM brain_objectives WHERE id=?",(goal,)).fetchone()
        if not state or state[0] in progress.TERMINAL:return "Objective is terminal."
        version=db.execute("SELECT objective_version FROM brain_dispatch_revisions WHERE receipt_id=?",(rid,)).fetchone()
        if not version or not db.execute("SELECT 1 FROM brain_objectives WHERE id=? AND version=?",(goal,version[0])).fetchone():return "Objective revision changed before dispatch."
        if mutating and state[0]=="paused":return "Objective is paused. Resume it explicitly before making changes."
        if mutating and blockers(db,goal):return "Objective has unfinished dependencies."
        from .outcomes import mutation_reason
        reason=mutation_reason(db,goal,tool,args,mutating)
        if reason:return reason
        from .planning import check_call
        _,reason=check_call(db,current,tool,args,mutating)
        if reason:return reason
    return None

def before_dispatch(db,rid,tool,mutating,args=None):
    """Atomic claim immediately before the handler, after independent security checks."""
    reason=check_dispatch(db,rid,tool,mutating,args)
    if reason:return reason
    from . import unattended
    reason=unattended.claim(db,rid,ACTIVE.get(),tool,args or {},mutating)
    if reason:return reason
    from .planning import claim_call
    reason=claim_call(db,ACTIVE.get(),rid,tool,args,mutating)
    if reason:return reason
    if db.execute("UPDATE brain_dispatch_contracts SET state='dispatched' WHERE receipt_id=? AND state='prepared'",(rid,)).rowcount!=1:
        return "Dispatch already claimed."
    from . import outcomes
    outcomes.claim_clock(db,rid,tool,mutating)
    outcomes.claim_effect(db,rid,ACTIVE.get(),tool,args,mutating)
    goal=ACTIVE.get().objective
    if mutating and goal:
        db.execute("UPDATE brain_objective_criteria SET receipt_id=NULL WHERE objective_id=?",(goal,))
        db.execute("DELETE FROM brain_goal_verifications WHERE objective_id=?",(goal,))
    return None

def observe(db,rid,tool,args,result,mutating):
    if not installed(db):return
    row=db.execute("SELECT objective_id FROM brain_dispatch WHERE receipt_id=?",(rid,)).fetchone()
    if not row:return
    current=ACTIVE.get()
    dispatch=db.execute("SELECT tool,args_hash,mutating,state,contract_id,session_id,objective_id FROM brain_dispatch_contracts WHERE receipt_id=?",(rid,)).fetchone()
    if not current or not dispatch or tuple(dispatch)!=(tool,args_hash(args),int(mutating),"dispatched",current.id,current.session,current.objective):return
    goal=row[0]
    from . import outcomes
    receipt=db.execute("SELECT outcome,verification FROM action_receipts WHERE id=?",(rid,)).fetchone()
    if mutating:outcomes.record_mutation(db,rid,result)
    if not receipt or receipt[0]!="succeeded":
        if mutating and (not receipt or receipt[0]!="submitted"):
            revision=db.execute("""SELECT o.version,o.state,v.objective_version FROM brain_objectives o
                JOIN brain_dispatch_revisions v ON v.receipt_id=? WHERE o.id=?""",(rid,goal)).fetchone()
            if revision and revision[0]==revision[2]:
                progress.update_state(db,goal,"blocked")
                if tool in {"desktop_native_connect","desktop_native_action","desktop_native_point"} and revision[1]=="active" and current.origin=="approved":
                    db.execute("INSERT OR IGNORE INTO brain_native_block_revisions VALUES(?,?,?,?)",(rid,goal,revision[0],revision[0]+1))
        return
    if mutating or not result.get("ok") or not receipt[1] or not fresh_observation(db,goal,rid):return
    payload=result.get("result")
    if not isinstance(payload,dict):return
    outcomes.record_terminal(db,rid,tool,args,payload)
    outcomes.observe_recovery(db,goal,rid,tool,args,payload)
    try:arg_text=canonical(args)
    except (ValueError,TypeError):return
    for c in db.execute("""SELECT id,field,expected_json FROM brain_objective_criteria
        WHERE objective_id=? AND tool=? AND args_json=?""",(goal,tool,arg_text)).fetchall():
        try:matched=check_value(tool,c[1],json.loads(c[2]),args,payload)
        except (ValueError,TypeError):matched=False
        if outcomes.record_criterion(db,c[0],rid,goal,tool,args,c[1],json.loads(c[2]),matched):
            db.execute("UPDATE brain_objective_criteria SET receipt_id=? WHERE id=?",(rid if matched else None,c[0]))
    n,verified=db.execute("SELECT COUNT(*),COUNT(receipt_id) FROM brain_objective_criteria WHERE objective_id=?",(goal,)).fetchone()
    reviewed=db.execute("SELECT sealed FROM brain_objective_review WHERE objective_id=?",(goal,)).fetchone()
    if n==1 and n==verified and reviewed and reviewed[0] and not blockers(db,goal) and VERIFY_BATCH.get()!=goal:
        finish_verified(db,goal)

def finish_verified(db,goal):
    n,verified=db.execute("SELECT COUNT(*),COUNT(receipt_id) FROM brain_objective_criteria WHERE objective_id=?",(goal,)).fetchone()
    reviewed=db.execute("SELECT sealed FROM brain_objective_review WHERE objective_id=?",(goal,)).fetchone()
    pending=db.execute("""SELECT 1 FROM brain_objective_checkpoints c JOIN agent_proposals p ON p.id=c.proposal_id
         WHERE c.objective_id=? AND p.status IN ('pending','running') LIMIT 1""",(goal,)).fetchone()
    current=db.execute("SELECT state FROM brain_objectives WHERE id=?",(goal,)).fetchone()
    if not current or current[0] not in {"active","blocked"}:return False
    from .planning import has_unfinished
    from . import outcomes
    if has_unfinished(db,goal) or outcomes.unresolved(db,goal):return False
    if n and n==verified and reviewed and reviewed[0] and not blockers(db,goal) and not pending:
        if not outcomes.criteria_ready(db,goal):return False
        db.execute("""INSERT OR IGNORE INTO brain_goal_verifications
           SELECT objective_id,receipt_id,'readback:'||id,? FROM brain_objective_criteria WHERE objective_id=?""",(objectives.now(),goal))
        progress.update_state(db,goal,"completed")
        return True
    return False


def verify_objective(goal,version,confirm,*,lease_token=None):
    """Explicit fresh readback of all reviewed criteria; never executes a write.

    Native reads remain inside their currently authorized chat, not this global
    queue endpoint. Separate connector reads are not a cross-service transaction.
    """
    from ..runtime.db import connect
    from ..agent import tools
    from .scheduler import assert_lease
    if not confirm:raise ValueError("Explicit verification request required")
    with closing(connect()) as db:
        row=db.execute("SELECT session_id,state,version FROM brain_objectives WHERE id=?",(goal,)).fetchone()
        if not row or row[1] not in {"active","blocked"} or row[2]!=version:raise ValueError("Objective changed, is paused or is terminal")
        if lease_token is not None:assert_lease(db,goal,version,lease_token)
        p=policy(db,goal)
        if not p["criteria_sealed"] or p["blocked_by"]:raise ValueError("Review criteria and resolve dependencies first")
        criteria=p["criteria"]
        if not criteria or len(criteria)>20:raise ValueError("Require 1–20 reviewed conditions")
        if any(c["tool"] not in READBACK or c["tool"].startswith("desktop_") or tools.TOOLS[c["tool"]]["mutating"] for c in criteria):
            raise ValueError("Application readback requires fresh authorization in the original chat")
        session=row[0]
    from contextlib import ExitStack
    with ExitStack() as stack:
        for tool in sorted({domain(c["tool"]):c["tool"] for c in criteria}.values(),key=domain):
            if not stack.enter_context(arbitration(tool)):raise ValueError("Resource is busy; retry verification")
        with closing(connect()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            current=db.execute("SELECT version FROM brain_objectives WHERE id=?",(goal,)).fetchone()
            if not current or current[0]!=version:raise ValueError("Objective changed")
            if lease_token is not None:assert_lease(db,goal,version,lease_token)
            db.execute("UPDATE brain_objective_criteria SET receipt_id=NULL WHERE objective_id=?",(goal,))
        from . import outcomes
        token=VERIFY_BATCH.set(goal)
        batch=outcomes.BATCH.set(uuid.uuid4().hex)
        try:
            with scope(goal=goal,session=session) as contract, _activate(replace(contract,objective_version=version,exact=tuple(call_key(c["tool"],json.loads(c["args_json"])) for c in criteria))):
                for tool,args in dict.fromkeys((c["tool"],c["args_json"]) for c in criteria):
                    if lease_token is not None:
                        with closing(connect()) as db:assert_lease(db,goal,version,lease_token)
                    tools.execute(tool,json.loads(args),approved=False,session_id=session)
        finally:
            outcomes.BATCH.reset(batch)
            VERIFY_BATCH.reset(token)
        with closing(connect()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT version,state FROM brain_objectives WHERE id=?",(goal,)).fetchone()
            if not row or row[0]!=version:raise ValueError("Objective changed during verification")
            if lease_token is not None:assert_lease(db,goal,version,lease_token)
            completed=finish_verified(db,goal)
            return {"completed":completed,"criteria":policy(db,goal)["criteria"]}


def recover(db):
    if not installed(db):return
    from .progression import recover as recover_progression
    recover_progression(db)
    # No stale process lease can grant a write on restart.
    for row in db.execute("""SELECT DISTINCT d.objective_id FROM brain_dispatch d JOIN action_receipts r
        ON r.id=d.receipt_id WHERE r.outcome='running' AND d.mutating=1"""):
        progress.update_state(db,row[0],"blocked")
    from .outcomes import recover as recover_outcomes
    recover_outcomes(db)

@contextmanager
def arbitration(tool):
    lock=_LOCKS[domain(tool)]
    acquired=lock.acquire(blocking=False)
    try:yield acquired
    finally:
        if acquired:lock.release()
