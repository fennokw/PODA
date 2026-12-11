"""Typed provider effects under the same claimed cognitive execution contract.

Direct UI commands bind an exact request. A registered handler can only make
a provider call authorized by its live, already-dispatched parent receipt.
The provider never creates a grant; account/OS/connector permission checks
remain separate. Only hashes of the exact payload are retained here.
"""
from contextlib import contextmanager,nullcontext,closing
from functools import wraps
from inspect import signature
from contextvars import ContextVar
import json
import uuid
from . import execution

HANDLER=ContextVar("brain_registered_handler",default=None)
OPERATIONS={"mail.action","mail.draft","mail.send","software.run","notion.task_mirror",
            "calendar.create","calendar.update","calendar.archive","calendar.fill_missing",
            "notion.probe_create","notion.probe_archive","messages.send","messages.delivery","github.publish","desktop.input","desktop.session","desktop.virtualdj","software.install","software.uninstall","software.discover","sandbox.upload","desktop.observe","records.daily_save","records.daily_remove","records.workload_save","records.workload_delete","records.project_task","records.project_refresh","records.checklist","records.workload_analyze","voice.speak","voice.transcribe","automation.notify"}
EFFECT=ContextVar("brain_provider_effect",default=None)
WIRE=ContextVar("brain_provider_wire",default=None)
CALENDAR=ContextVar("brain_calendar_request",default=None)
CALENDAR_TOOLS={"calendar.create":"notion_calendar_create","calendar.update":"notion_calendar_update","calendar.archive":"notion_calendar_archive"}
CALENDAR_DEFAULTS={"calendar.create":{"end":"","notes":"","commitment":"","area":""},
 "calendar.update":{"title":"","start":"","end":"","commitment":"","area":"","completed":None,"task_kind":None,"event_kind":None},
 "calendar.archive":{},"calendar.fill_missing":{}}

def calendar_arguments(operation,args):
    return {**CALENDAR_DEFAULTS[operation],**args}


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS brain_provider_dispatches(
        receipt_id TEXT PRIMARY KEY REFERENCES action_receipts(id) ON DELETE CASCADE,
        parent_receipt_id TEXT REFERENCES action_receipts(id) ON DELETE CASCADE,
        operation TEXT NOT NULL,request_hash TEXT NOT NULL,effect_hash TEXT NOT NULL,
        UNIQUE(parent_receipt_id,operation,request_hash))""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_provider_wire_claims(
        receipt_id TEXT PRIMARY KEY REFERENCES action_receipts(id) ON DELETE CASCADE,
        provider TEXT NOT NULL, method TEXT NOT NULL, path_hash TEXT NOT NULL, payload_hash TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_provider_deliveries(
        source TEXT NOT NULL, occurrence_hash TEXT NOT NULL,
        receipt_id TEXT NOT NULL UNIQUE REFERENCES action_receipts(id) ON DELETE CASCADE,
        PRIMARY KEY(source,occurrence_hash))""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_local_effect_claims(
        receipt_id TEXT NOT NULL REFERENCES action_receipts(id) ON DELETE CASCADE,
        stage TEXT NOT NULL,payload_hash TEXT NOT NULL,
        PRIMARY KEY(receipt_id,stage))""")
    db.execute("INSERT OR IGNORE INTO schema_migrations VALUES('single-brain-local-effects-v1',?)",(execution.objectives.now(),))
    db.execute("INSERT OR IGNORE INTO schema_migrations VALUES('single-brain-provider-delivery-v1',?)",(execution.objectives.now(),))
    db.execute("INSERT OR IGNORE INTO schema_migrations VALUES('single-brain-provider-wire-v1',?)",(execution.objectives.now(),))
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
    if operation=="desktop.input":
        from .. import computer_use as native
        return request.get("args")==p and native.matches_cognitive_input(name,p,request["payload"],request.get("scope"),parent["session"])
    if operation=="desktop.virtualdj":
        return name=="desktop_native_virtualdj_play" and request.get("args")==p and request.get("script") in {f"deck {p['deck']} load", f"deck {p['deck']} play"}
    if operation=="github.publish":
        return (name=="github_publish_patch" and request.get("args")==p
                and request.get("stage") in {"tree","commit","ref","pull"})
    if operation=="messages.send":
        return name=="messages_send" and request==p
    if operation in CALENDAR_TOOLS:
        from ..connectors.calendar import service as calendar
        return (name==CALENDAR_TOOLS[operation] and request.get("args")==calendar_arguments(operation,p)
                and request.get("source")==calendar.binding() and calendar._expected.get()==request["source"])
    if operation=="notion.task_mirror":
        from ..connectors.calendar import service as calendar
        return name in {"project_task_update","project_checklist_confirm"} and request.get("task_id")==p.get("task_id") and request.get("source")==calendar.binding() and (calendar._expected.get() is None or request["source"]==calendar._expected.get())
    if operation=="software.run":
        if name=="software_skill":return request==software_request(p["name"],["--help"],20,False,True)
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
    if operation in CALENDAR_DEFAULTS or operation in {"messages.send","messages.delivery"}:return operation
    if operation in {"notion.probe_create","notion.probe_archive"}:return operation
    if operation=="notion.task_mirror":return "notion.task_mirror"
    if operation=="github.publish":return "github_publish_patch"
    if operation in {"desktop.input","desktop.session","desktop.virtualdj","software.install","software.uninstall","software.discover"}:return operation.replace(".","_")
    if operation=="software.run":return "software_cli"
    if operation=="mail.action":
        action=request.get("action")
        if action not in {"mark_read","mark_unread","flag","unflag","archive","move","trash"}:
            raise PermissionError("Unsupported mail action")
        return "mail_"+action
    if operation in OPERATIONS:return operation.replace(".","_")
    raise PermissionError("Unknown provider operation")

def require_live_handler(db,mutating):
    """Validate the durable dispatch at the actual handler boundary, not only at planning."""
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
        version=db.execute("SELECT objective_version FROM brain_dispatch_revisions WHERE receipt_id=?",(parent["receipt_id"],)).fetchone()
        if not version or not db.execute("SELECT 1 FROM brain_objectives WHERE id=? AND version=?",(current.objective,version[0])).fetchone():raise PermissionError("Provider objective revision changed")
        goal=db.execute("SELECT state FROM brain_objectives WHERE id=?",(current.objective,)).fetchone()
        if not goal or goal[0] in progress.TERMINAL or (mutating and (goal[0]=="paused" or execution.blockers(db,current.objective))):
            raise PermissionError("Provider objective is no longer executable")
    return parent


def require_parent(db,operation,request,mutating):
    parent=require_live_handler(db,mutating)
    if not _expected(db,parent,operation,request):
        raise PermissionError("Provider operation does not match the exact reviewed parent")
    return parent

def require_effect(operation,*,mutating=None):
    """Recheck the exact durable provider scope immediately before a local effect."""
    from ..runtime.db import connect
    entry=EFFECT.get()
    current=execution.ACTIVE.get()
    if not entry or entry[1]!=operation or not current:
        raise PermissionError("Local effect has no matching cognitive provider receipt")
    rid,_,request,effect=entry
    with closing(connect()) as db:
        row=db.execute("""SELECT c.contract_id,c.session_id,c.state,c.mutating,r.outcome,r.approved_by_user,p.request_hash,p.effect_hash,p.parent_receipt_id
            FROM brain_dispatch_contracts c JOIN action_receipts r ON r.id=c.receipt_id
            JOIN brain_provider_dispatches p ON p.receipt_id=c.receipt_id WHERE c.receipt_id=?""",(rid,)).fetchone()
        if not row or tuple(row[:3])!=(current.id,current.session,"dispatched") or row[4]!="running" or (row[3] and not row[5]) or (mutating is not None and bool(row[3])!=mutating) or tuple(row[6:8])!=(execution.args_hash(request),execution.args_hash(effect)):
            raise PermissionError("Local provider receipt changed before execution")
        if row[8]:
            parent=require_parent(db,operation,request,bool(row[3]))
            if parent["receipt_id"]!=row[8]:raise PermissionError("Local provider parent changed")
        elif current.origin!="direct" or HANDLER.get() is not None:
            raise PermissionError("Local direct provider scope is not valid")
    return request,effect


def claim_local_effect(stage,payload,validate,*,mutating=True):
    """Fence an exact materialized local effect with the live registered parent.
    
    Validation is deterministic and independent of the model, and the claim
    is committed before the operating-system call. Never reuse a claim.
    """
    from ..runtime.db import connect
    from .unattended import recheck_handler
    recheck_handler(HANDLER.get())
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        parent=require_live_handler(db,mutating)
        if not parent.get("local_used") or not validate(parent):
            raise PermissionError("Materialized local effect differs from reviewed operation")
        if db.execute("SELECT 1 FROM brain_local_effect_claims WHERE receipt_id=? AND stage=?",(parent["receipt_id"],stage)).fetchone():
            raise PermissionError("Local effect was already claimed; inspect before retrying")
        db.execute("INSERT INTO brain_local_effect_claims VALUES(?,?,?)",(parent["receipt_id"],stage,execution.args_hash(payload)))
        if stage=="file_replace" and mutating:
            from .outcomes import materialized_file
            materialized_file(db,parent["receipt_id"],parent["tool"],payload["target"],payload["sha256"])
    return parent


def claim_artifact(receipt_id,args):
    """A rendered artifact can consume only its exact approved receipt, once."""
    from ..runtime.db import connect
    current=execution.ACTIVE.get()
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        if not current or current.origin!="artifact" or HANDLER.get() is not None:
            raise PermissionError("Missing rendered artifact scope")
        reason=execution.validate_scope(db,"sandbox_write",current.session,True,args)
        if reason:raise PermissionError(reason)
        row=db.execute("""SELECT c.contract_id,c.session_id,c.tool,c.args_hash,c.state,c.mutating,r.outcome,r.approved_by_user
            FROM brain_dispatch_contracts c JOIN action_receipts r ON r.id=c.receipt_id WHERE c.receipt_id=?""",(receipt_id,)).fetchone()
        if not row or tuple(row)!=(current.id,current.session,"sandbox_write",execution.args_hash(args),"dispatched",1,"running",1):
            raise PermissionError("Artifact receipt does not authorize these bytes")
        if current.objective:
            rev=db.execute("""SELECT v.objective_version,o.version,o.state FROM brain_dispatch_revisions v
                JOIN brain_objectives o ON o.id=? WHERE v.receipt_id=?""",(current.objective,receipt_id)).fetchone()
            if not rev or rev[0]!=rev[1] or rev[2] not in {"active","blocked"}:raise PermissionError("Artifact objective changed")
        if db.execute("SELECT 1 FROM brain_local_effect_claims WHERE receipt_id=? AND stage='workspace_store'",(receipt_id,)).fetchone():
            raise PermissionError("Artifact already claimed")
        db.execute("INSERT INTO brain_local_effect_claims VALUES(?,?,?)",(receipt_id,"workspace_store",execution.args_hash(args)))


def local_handler(tool, *, mutating=True):
    """One-use exact argument fence for registered local tool entry points.
    
    Independent filesystem/execute/OS grants are still checked by each tool.
    A handler cannot manufacture a direct approval or call another tool.
    """
    def decorate(fn):
        sig=signature(fn)
        @wraps(fn)
        def run(*args,**kwargs):
            from ..runtime.db import connect
            from .unattended import recheck_handler
            recheck_handler(HANDLER.get())
            supplied=sig.bind(*args,**kwargs)
            supplied.apply_defaults()
            with closing(connect()) as db:
                parent=require_live_handler(db,mutating)
                if parent["tool"]!=tool or parent.get("local_used"):
                    raise PermissionError("Local tool has no unused matching cognitive receipt")
                expected=sig.bind(**parent["args"])
                expected.apply_defaults()
                if execution.canonical(dict(supplied.arguments))!=execution.canonical(dict(expected.arguments)):
                    raise PermissionError("Local tool arguments differ from reviewed operation")
                parent["local_used"]=True
            return fn(*args,**kwargs)
        return run
    return decorate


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
        from .outcomes import claim_clock
        claim_clock(db,rid,tool,mutating)
    if parent_id and db.execute("SELECT 1 FROM brain_provider_dispatches WHERE parent_receipt_id=? AND operation=? AND request_hash=?",
                                (parent_id,operation,args["request_hash"])).fetchone():
        raise PermissionError("Provider effect already claimed; inspect before retrying")
    if operation=="messages.delivery":
        if not direct or request.get("source") not in {"daily","remote","monitor","notification"} or not request.get("occurrence"):
            raise PermissionError("Invalid delegated delivery identity")
        if db.execute("SELECT 1 FROM brain_provider_deliveries WHERE source=? AND occurrence_hash=?",
                      (request["source"],execution.args_hash(request["occurrence"]))).fetchone():
            raise PermissionError("Delivery occurrence was already claimed; inspect before retrying")
        db.execute("INSERT INTO brain_provider_deliveries VALUES(?,?,?)",
                   (request["source"],execution.args_hash(request["occurrence"]),rid))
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
        from .unattended import ACTIVE as unattended_active
        if current or HANDLER.get() or unattended_active.get():raise PermissionError("Direct provider command cannot replace a cognitive scope")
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
        token=EFFECT.set((rid,operation,request,effect))
        try:yield rid
        finally:
            EFFECT.reset(token)
            row=receipts.get_receipt(rid)
            if row and row["outcome"]=="running":
                receipts.close_receipt(rid,"unverified","Provider outcome uncertain; inspect before retrying")


def calendar_operation(operation,*,notion_only=False):
    """Bind a typed calendar request to the active provider before any write.

    Nested Notion implementation calls inherit the same claim, not a new grant.
    UI callers must explicitly enter the direct path. All model calls need a
    live matching parent and the original destination binding.
    """
    def decorate(fn):
        @wraps(fn)
        def run(*args,direct=False,**kwargs):
            from ..connectors.calendar import service as calendar
            from ..agent import receipts
            try:
                params=signature(fn).bind(*args,**kwargs)
                params.apply_defaults()
                values=calendar_arguments(operation,dict(params.arguments))
                with calendar._lock:
                    nested=CALENDAR.get()
                    if nested:
                        if direct or nested["operation"]!=operation or nested["args"]!=values or nested["source"]["provider"]!="notion" or not notion_only:
                            raise PermissionError("Calendar operation differs from the claimed request")
                        return fn(*args,**kwargs)
                    cap=calendar._require(True,"can_insert_content" if operation=="calendar.create" else "can_update_content")
                    source={"provider":cap["provider"],"data_source_id":cap.get("data_source_id") or ""}
                    if notion_only and source["provider"]!="notion":raise PermissionError("Notion is not the selected calendar")
                    request={"source":source,"args":values}
                    if not direct and calendar._expected.get()!=source:
                        raise PermissionError("Calendar destination was not bound by the reviewed plan")
                    with dispatch(operation,values.get("page_id") or source["data_source_id"],request,request,direct=direct) as rid:
                        token=CALENDAR.set({"operation":operation,**request})
                        try:
                            with calendar.bound(source):
                                result=fn(*args,**kwargs)
                            observed=result.get("result") or {}
                            ok=bool(result.get("ok"))
                            verified=ok and (observed.get("verified") is True or observed.get("duplicate") is True or observed.get("archived") is True)
                            # A verified no-op (fill missing with no changes) is safe.
                            outcome="succeeded" if verified else "unverified"
                            if not verified and ok:result={**result,"ok":False,"error":"Calendar write was not verified; inspect before retrying."}
                            receipt=receipts.close_receipt(rid,outcome,result.get("verification") if verified else None,
                                error=result.get("error"))
                            return {**result,"receipt":receipt}
                        finally:CALENDAR.reset(token)
            except Exception as exc:
                return {"ok":False,"result":None,"error":str(exc),"verification":"not confirmed"}
        return run
    return decorate

def _current_receipt(rid=None):
    entry=EFFECT.get()
    if rid is None and entry:rid=entry[0]
    if not rid:raise PermissionError("External mutation requires a claimed cognitive receipt")
    return rid

@contextmanager
def ui_effect(rid,operation,request,effect):
    if EFFECT.get() is not None:raise PermissionError("Nested UI provider effect")
    token=EFFECT.set((rid,operation,request,effect))
    try:yield
    finally:EFFECT.reset(token)

def _wire_target(entry,provider,method,path,payload):
    from urllib.parse import quote
    from ..connectors.calendar import service as calendar
    from ..connectors.notion import mapping,state
    _,operation,request,effect=entry
    method=method.upper()
    if operation=="desktop.input":
        from .. import computer_use as native
        if provider!="desktop_native" or method!="CALL" or path!=payload.get("op") or effect!=payload or request.get("payload")!=payload:
            return False
        parent=HANDLER.get()
        return (native.matches_cognitive_input(parent["tool"],parent["args"],payload,request.get("scope"),parent["session"]) if parent
                else native.matches_ui_input(payload,request.get("scope")))
    if operation=="desktop.virtualdj":
        from ..agent import virtualdj_local
        return (provider=="virtualdj" and method=="POST" and path=="/execute" and request.get("script")==payload.get("script")
                and payload==effect and virtualdj_local.config()["enabled"] and virtualdj_local.config()["port"]==payload.get("port"))
    if operation=="github.publish":
        from ..connectors.github import service
        args=request["args"];stage=request["stage"]
        if service.status()["repo"].casefold()!=args["repo"].casefold() or not service.status()["write"] or service.egress.offline_mode():
            raise PermissionError("GitHub repository grant changed")
        paths={"tree":"/git/trees","commit":"/git/commits","ref":"/git/refs","pull":"/pulls"}
        if provider!="github" or method!="POST" or path!=args["repo"]+paths[stage] or effect!={"path":path,"payload":payload}:return False
        parent=HANDLER.get()
        chain=parent.get("github_chain",{}) if parent else {}
        if stage=="tree":
            if payload.get("base_tree")!=chain.get("base_tree"):return False
            entries=payload.get("tree",[])
            return (set(payload)=={"base_tree","tree"} and service.SHA.fullmatch(payload["base_tree"]) is not None
                    and len(entries)==len(args["changes"])
                    and all(set(e)=={"path","content","mode","type"} and e["type"]=="blob" and e["mode"] in {"100644","100755"} for e in entries)
                    and [{"path":e["path"],"content":e["content"]} for e in entries]==args["changes"])
        if stage=="commit":
            return (set(payload)=={"message","tree","parents"} and payload["message"]==args["title"]
                    and payload["parents"]==[args["expected_base"]] and service.SHA.fullmatch(payload["tree"]) is not None and payload["tree"]==chain.get("tree"))
        if stage=="ref":
            return set(payload)=={"ref","sha"} and payload["ref"]=="refs/heads/"+args["branch"] and service.SHA.fullmatch(payload["sha"]) is not None and payload["sha"]==chain.get("commit")
        return bool(chain.get("commit") and chain.get("ref")==chain["commit"]) and payload=={"title":args["title"],"head":args["branch"],"base":args["base"],"draft":True,"body":service.DRAFT_BODY}
    if operation in {"mail.action","mail.draft","mail.send"}:
        from ..connectors.email import service
        acct=service.get_account(effect["account_id"])
        if acct["id"]!=effect["account_id"] or acct["provider"]!=effect["provider"]:
            raise PermissionError("Mail account identity changed")
        service._require_read(acct)
        if not acct.get("allow_send" if operation=="mail.send" else "allow_modify"):
            raise PermissionError("Mail permission changed")
        native=acct["provider"]==service.NATIVE_PROVIDER
        if provider!=("mail_native" if native else "mail_imap") or method!="CALL":return False
        account=acct["account_name"] if native else acct["address"]
        if operation=="mail.action":
            action=effect["action"]
            expected={"account":account,"mailbox":effect["mailbox"],"native_id":effect["native_id"]}
            if action in {"mark_read","mark_unread","flag","unflag"}:
                return path=="set_flags" and payload=={**expected,"read":action=="mark_read" if action.startswith("mark_") else None,"flagged":action=="flag" if not action.startswith("mark_") else None}
            if action=="trash" and native:return path=="trash" and payload==expected
            return path=="move" and payload=={**expected,"target":effect["destination"]}
        expected={"account":account,"subject":effect["subject"],"body":effect["body"],"to":effect["to"],"cc":effect["cc"]}
        if native:return path=="draft" and payload=={**expected,"sender":None,"send":operation=="mail.send"}
        return path==("send" if operation=="mail.send" else "draft") and payload=={**expected,"in_reply_to":effect["reply"]}
    if operation in {"messages.send","messages.delivery"}:
        from ..connectors.messaging import service
        selected=effect["provider"];chat=effect["conversation_id"];body=effect["text"]
        if service.egress.offline_mode() or not service.allowed(selected,chat,"write"):
            raise PermissionError("Message grant changed")
        if selected=="apple":
            return provider=="apple_messages" and method=="SEND" and path==chat and payload=={"text":body}
        message=(payload or {}).get("message",{})
        return selected=="groupme" and provider=="groupme" and method=="POST" and path==f"groups/{chat}/messages" and message.get("text")==body and bool(message.get("source_guid"))
    if operation in CALENDAR_DEFAULTS:
        source=request["source"];args=request["args"]
        if not calendar.matches(source):raise PermissionError("Calendar destination changed")
        calendar._require(True,"can_insert_content" if operation=="calendar.create" else "can_update_content")
        create=operation=="calendar.create";archive=operation=="calendar.archive"
        if source["provider"]=="notion":
            if provider!="notion":return False
            if create:return method=="POST" and path=="/pages" and (payload or {}).get("parent",{}).get("data_source_id")==source["data_source_id"]
            return method=="PATCH" and path=="/pages/"+args["page_id"] and (not archive or payload=={"in_trash":True})
        if source["provider"]=="google":
            expected="calendars/"+quote(source["data_source_id"],safe="")+"/events"
            if not create:expected+="/"+quote(args["page_id"],safe="")
            return provider=="google_calendar" and method==("POST" if create else "DELETE" if archive else "PATCH") and path==expected+"?sendUpdates=none"
        return False
    if provider!="notion":return False
    if operation.startswith("notion.probe_"):
        cfg=state.get_config() or {}
        if operation=="notion.probe_create":
            return method=="POST" and path=="/pages" and payload==effect and payload["parent"]["data_source_id"]==cfg.get("data_source_id")
        return method=="PATCH" and path=="/pages/"+effect["page_id"] and payload=={"in_trash":True} and effect["data_source_id"]==cfg.get("data_source_id")
    if operation=="notion.task_mirror":
        if not calendar.matches(request["source"]):raise PermissionError("Task mirror destination changed")
        page=effect.get("page_id")
        mapping.require_write("update" if page else "insert")
        if page:return method=="PATCH" and path=="/pages/"+page and payload=={"properties":effect["properties"]}
        return method=="POST" and path=="/pages" and payload=={"parent":{"type":"data_source_id","data_source_id":effect["source"]},"properties":effect["properties"]}
    create=operation in {"notion.create_event","notion.create_page"}
    cfg=mapping.require_write("insert" if create else "update")
    if create:return method=="POST" and path=="/pages" and payload==effect and payload["parent"]["data_source_id"]==cfg["data_source_id"]
    return method=="PATCH" and path=="/pages/"+request["page_id"] and request["data_source_id"]==cfg["data_source_id"] and payload==effect

@contextmanager
def wire_effect(provider,method,path,payload,rid=None):
    """Bind the exact wire request once, before a provider may see it.

    Hashes only; the temporary in-memory token is never reusable. Even if
    a network call times out, its claim cannot be submitted a second time.
    """
    from ..runtime.db import connect
    from .unattended import recheck_handler
    recheck_handler(HANDLER.get())
    rid=_current_receipt(rid)
    current=execution.ACTIVE.get()
    entry=EFFECT.get()
    if not current or WIRE.get() is not None or not entry or entry[0]!=rid:raise PermissionError("Invalid nested provider effect")
    if not _wire_target(entry,provider,method,path,payload):raise PermissionError("Wire target differs from reviewed operation")
    key=(provider,method.upper(),execution.args_hash(path),execution.args_hash(payload))
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("""SELECT c.contract_id,c.session_id,c.state,c.mutating,r.outcome,r.approved_by_user,c.tool
           FROM brain_dispatch_contracts c JOIN action_receipts r ON r.id=c.receipt_id WHERE c.receipt_id=?""",(rid,)).fetchone()
        if not row or tuple(row[:6])!=(current.id,current.session,"dispatched",1,"running",1):
            raise PermissionError("Wire effect lacks a live approved receipt")
        permitted=(provider=="notion" and (row[6].startswith("notion.") or row[6].startswith("calendar."))) or (provider=="google_calendar" and row[6].startswith("calendar.")) or (provider in {"apple_messages","groupme"} and row[6] in {"messages.send","messages.delivery"}) or (provider in {"mail_native","mail_imap"} and entry[1] in {"mail.action","mail.draft","mail.send"})
        permitted=permitted or (provider=="github" and row[6]=="github_publish_patch" and entry[1]=="github.publish")
        permitted=permitted or (provider=="desktop_native" and row[6]=="desktop_input" and entry[1]=="desktop.input") or (provider=="virtualdj" and row[6]=="desktop_virtualdj" and entry[1]=="desktop.virtualdj")
        if not permitted:raise PermissionError("Receipt does not authorize this provider")
        if HANDLER.get() is not None:require_parent(db,entry[1],entry[2],True)
        if db.execute("SELECT 1 FROM brain_provider_wire_claims WHERE receipt_id=?",(rid,)).fetchone():
            raise PermissionError("External effect already claimed; inspect before retrying")
        db.execute("INSERT INTO brain_provider_wire_claims VALUES(?,?,?,?,?)",(rid,*key))
    token=WIRE.set({"key":key,"used":False,"entry":entry,"contract":current.id})
    try:yield
    finally:WIRE.reset(token)

def consume_wire(provider,method,path,payload):
    from .unattended import recheck_handler
    recheck_handler(HANDLER.get())
    value=WIRE.get()
    key=(provider,method.upper(),execution.args_hash(path),execution.args_hash(payload))
    if not value or value["used"] or value["key"]!=key:
        raise PermissionError("External mutation differs from the single claimed provider request")
    current=execution.ACTIVE.get()
    if not current or current.id!=value["contract"] or EFFECT.get()!=value["entry"] or not _wire_target(value["entry"],provider,method,path,payload):raise PermissionError("Provider authorization changed before send")
    value["used"]=True

def consume_transport(provider,method,path,payload):
    """The HTTP boundary must receive the already consumed exact wire claim once."""
    from .unattended import recheck_handler
    recheck_handler(HANDLER.get())
    value=WIRE.get()
    key=(provider,method.upper(),execution.args_hash(path),execution.args_hash(payload))
    current=execution.ACTIVE.get()
    if not value or not value["used"] or value.get("transport_used") or value["key"]!=key or not current or current.id!=value["contract"] or EFFECT.get()!=value["entry"] or not _wire_target(value["entry"],provider,method,path,payload):
        raise PermissionError("Unbound or repeated provider transport")
    value["transport_used"]=True


def notion_create(client,payload,rid=None):
    with wire_effect("notion","POST","/pages",payload,rid):
        return client.create_page(payload)

def notion_update(client,page_id,payload,rid=None):
    with wire_effect("notion","PATCH","/pages/"+page_id,payload,rid):
        return client.update_page(page_id,payload)


def mail_transport(provider):
    """Guard the native/IMAP mutation entry itself, including direct raw calls."""
    def decorate(fn):
        @wraps(fn)
        def run(*args,**kwargs):
            values=signature(fn).bind(*args,**kwargs)
            values.apply_defaults()
            payload=dict(values.arguments)
            if provider=="mail_native":
                path=payload["script"];payload=payload["args"] or {}
                if path not in {"set_flags","move","trash","draft"}:return fn(*args,**kwargs)
            else:
                path=fn.__name__
                payload["account"]=payload.pop("address")
                if "uid" in payload:payload["native_id"]=payload.pop("uid")
                if "cc" in payload:payload["cc"]=payload["cc"] or []
            with wire_effect(provider,"CALL",path,payload):
                consume_wire(provider,"CALL",path,payload)
                return fn(*args,**kwargs)
        return run
    return decorate
