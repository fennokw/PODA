"""Typed provider effects under the same claimed cognitive execution contract.

Direct UI commands bind an exact request. A registered handler can only make
a provider call authorized by its live, already-dispatched parent receipt.
The provider never creates a grant; account/OS/connector permission checks
remain separate. Only hashes of the exact payload are retained here.
"""
from contextlib import contextmanager,nullcontext
from contextvars import ContextVar
import json
import uuid
from . import execution

HANDLER=ContextVar("brain_registered_handler",default=None)
OPERATIONS={"mail.action","mail.draft","mail.send","software.run","notion.task_mirror"}

def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS brain_provider_dispatches(
        receipt_id TEXT PRIMARY KEY REFERENCES action_receipts(id) ON DELETE CASCADE,
        parent_receipt_id TEXT REFERENCES action_receipts(id) ON DELETE CASCADE,
        operation TEXT NOT NULL,request_hash TEXT NOT NULL,effect_hash TEXT NOT NULL,
        UNIQUE(parent_receipt_id,operation,request_hash))""")
    db.execute("INSERT OR IGNORE INTO schema_migrations VALUES('single-brain-provider-dispatch-v1',?)",
               (execution.objectives.now(),))

@contextmanager
def handler_invocation(rid,tool,args,mutating):
    current=execution.ACTIVE.get()
    if current is None:raise PermissionError("Missing cognitive handler scope")
    invocation={"receipt_id":rid,"tool":tool,"args":json.loads(execution.canonical(args)),
                "mutating":bool(mutating),"session":current.session,"contract_id":current.id}
    token=HANDLER.set(invocation)
    try:yield invocation
    finally:HANDLER.reset(token)

def mail_action_request(account_id,message_id,action,mailbox=None,confirm=False):
    return {"account_id":account_id or None,"message_id":message_id,
            "action":action,"mailbox":mailbox or None,"confirm":bool(confirm)}

def mail_message_request(account_id,to,subject,body,cc,reply,confirm=False):
    return {"account_id":account_id or None,"to":list(to or []),"subject":subject,"body":body,
            "cc":list(cc or []),"reply":reply or None,"confirm":bool(confirm)}

def software_request(name,args,timeout_s=60,want_json=True,enforce_read_only=False):
    return {"name":name,"args":list(args),"timeout_s":max(1,min(int(timeout_s),120)),
            "want_json":bool(want_json),"enforce_read_only":bool(enforce_read_only)}

def _expected(db,parent,operation,request):
    name=parent["tool"];p=parent["args"]
    if operation=="notion.task_mirror":
        from ..connectors.calendar import service as calendar
        return name in {"project_task_update","project_checklist_confirm"} and request.get("task_id")==p.get("task_id") and request.get("source")==calendar.binding() and (calendar._expected.get() is None or request["source"]==calendar._expected.get())
    if operation=="software.run":
        return name in {"software_query","software_cli"} and request==software_request(p["name"],p["args"],p.get("timeout_s",60),True,name=="software_query")
    if operation=="mail.bulk":
        return name=="mail_bulk_apply" and request=={"preview_id":p.get("preview_id")}
    if operation=="mail.action":
        if name=="mail_mark":
            return request==mail_action_request(p.get("account_id"),p["message_id"],p["action"])
        if name=="mail_move":
            return request==mail_action_request(p.get("account_id"),p["message_id"],"move",p["mailbox"])
        if name=="mail_bulk_apply":
            from ..connectors.email.bulk import bound_preview
            row=bound_preview(db,p["preview_id"],parent["session"],parent=parent["receipt_id"])
            if row["status"]!="started":return False
            for item in json.loads(row["items_json"]):
                if (not item.get("read") and request==mail_action_request(item["account_id"],item["id"],"mark_read")) or request==mail_action_request(item["account_id"],item["id"],"move",row["target_mailbox"]):
                    return True
            return False
    if operation in {"mail.draft","mail.send"} and name==operation.replace(".","_"):
        return request==mail_message_request(p.get("account_id"),p.get("to"),p["subject"],p["body"],None,p.get("reply_to_message_id"),operation=="mail.send")
    return False

def _tool_for(operation,request):
    if operation=="notion.task_mirror":return "notion.task_mirror"
    if operation=="software.run":return "software_cli"
    if operation=="mail.action":
        action=request.get("action")
        if action not in {"mark_read","mark_unread","flag","unflag","archive","move","trash"}:
            raise PermissionError("Unsupported mail action")
        return "mail_"+action
    if operation in OPERATIONS:return operation.replace(".","_")
    raise PermissionError("Unknown provider operation")

def require_parent(db,operation,request,mutating):
    parent=HANDLER.get()
    current=execution.ACTIVE.get()
    if not parent or not current or parent["contract_id"]!=current.id or parent["session"]!=current.session:
        raise PermissionError("Provider operation has no live registered parent")
    if mutating and not parent["mutating"]:
        raise PermissionError("Read-only parent cannot dispatch a provider mutation")
    row=db.execute("""SELECT c.contract_id,c.session_id,c.tool,c.args_hash,c.mutating,c.state,r.outcome,r.approved_by_user
        FROM brain_dispatch_contracts c JOIN action_receipts r ON r.id=c.receipt_id WHERE c.receipt_id=?""",
        (parent["receipt_id"],)).fetchone()
    if not row or tuple(row[:7])!=(current.id,current.session,parent["tool"],execution.args_hash(parent["args"]),int(parent["mutating"]),"dispatched","running") or (mutating and not row[7]):
        raise PermissionError("Provider parent has not been dispatched with the required approval")
    reason=execution.validate_scope(db,parent["tool"],current.session,parent["mutating"],parent["args"])
    if reason:raise PermissionError(reason)
    from . import plan_jobs,progress
    scheduled=plan_jobs.ACTIVE_PLAN.get()
    if scheduled:plan_jobs.assert_lease(db,scheduled)
    if current.objective:
        goal=db.execute("SELECT state FROM brain_objectives WHERE id=?",(current.objective,)).fetchone()
        if not goal or goal[0] in progress.TERMINAL or (mutating and (goal[0]=="paused" or execution.blockers(db,current.objective))):
            raise PermissionError("Provider objective is no longer executable")
    if not _expected(db,parent,operation,request):
        raise PermissionError("Provider operation does not match the exact reviewed parent")
    return parent

def bind(db,rid,tool,session,mutating,args,binding):
    current=execution.ACTIVE.get()
    operation,request,effect,direct=binding
    if not current or operation not in OPERATIONS or tool!=_tool_for(operation,request):
        raise PermissionError("Invalid provider operation binding")
    if args!={"operation":operation,"request_hash":execution.args_hash(request),"effect_hash":execution.args_hash(effect)}:
        raise PermissionError("Provider payload changed")
    if direct:
        if current.origin!="direct" or HANDLER.get() is not None:
            raise PermissionError("Direct provider operation cannot replace a handler")
        reason=execution.open_dispatch(db,rid,tool,session,mutating,args)
        if not reason:reason=execution.before_dispatch(db,rid,tool,mutating,args)
        if reason:raise PermissionError(reason)
        parent_id=None
    else:
        parent=require_parent(db,operation,request,mutating)
        if execution.session_key(session)!=current.session:
            raise PermissionError("Provider session mismatch")
        parent_id=parent["receipt_id"]
        if current.objective:
            execution.objectives.link(db,current.objective,"receipt",rid)
            db.execute("INSERT INTO brain_dispatch VALUES(?,?,?,?)",(rid,current.objective,execution.domain(tool),int(mutating)))
        db.execute("INSERT INTO brain_dispatch_contracts VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                   (rid,current.id,current.session,current.objective,current.origin,current.mode,current.request,tool,
                    execution.args_hash(args),int(mutating),"dispatched",execution.objectives.now()))
        if current.objective:execution.bind_dispatch_revision(db,rid,current.objective)
    if parent_id and db.execute("SELECT 1 FROM brain_provider_dispatches WHERE parent_receipt_id=? AND operation=? AND request_hash=?",
                                (parent_id,operation,args["request_hash"])).fetchone():
        raise PermissionError("Provider effect already claimed; inspect before retrying")
    db.execute("INSERT INTO brain_provider_dispatches VALUES(?,?,?,?,?)",
               (rid,parent_id,operation,args["request_hash"],args["effect_hash"]))

@contextmanager
def dispatch(operation,target,request,effect,session=None,*,direct=False,mutating=True,approved=True):
    """Claim before the external effect, retain the parent and never replay."""
    from ..agent import receipts
    tool=_tool_for(operation,request)
    args={"operation":operation,"request_hash":execution.args_hash(request),"effect_hash":execution.args_hash(effect)}
    current=execution.ACTIVE.get()
    if mutating and not approved:raise PermissionError("Provider mutation requires approval")
    if direct:
        if current or HANDLER.get():raise PermissionError("Direct provider command cannot replace a cognitive scope")
        scope=execution._activate(execution.ExecutionContract(uuid.uuid4().hex,execution.session_key(session),None,
              "mutate" if mutating else "read","direct",exact=(execution.call_key(tool,args),)))
    else:
        if not current or not HANDLER.get():raise PermissionError("Provider command requires a reviewed handler or explicit UI request")
        if session is not None and execution.session_key(session)!=current.session:raise PermissionError("Provider session mismatch")
        session=current.session or None
        scope=nullcontext()
    with scope,execution.arbitration(tool) as acquired:
        if not acquired:raise PermissionError("Provider resource busy")
        rid=receipts.open_receipt(tool,target,args,approved=approved,session_id=session,mutating=mutating,
                                  provider_binding=(operation,request,effect,direct))
        try:yield rid
        finally:
            row=receipts.get_receipt(rid)
            if row and row["outcome"]=="running":
                receipts.close_receipt(rid,"unverified","Provider outcome uncertain; inspect before retrying")
