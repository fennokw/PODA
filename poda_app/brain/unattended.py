"""Occurrence-bound unattended cognitive authority.

A persisted schedule or authenticated inbound message supplies authority, not
the planner's approval boolean. Keep private prompt text out of Brain history.
"""
from contextlib import contextmanager,closing
from contextvars import ContextVar
from dataclasses import dataclass,field
import hashlib
import json
from ..runtime.db import connect,now_iso

ACTIVE=ContextVar("brain_unattended_occurrence",default=None)


@dataclass(frozen=True)
class Occurrence:
    kind:str
    identity:str
    revision:str
    session:str
    source:str
    command:str=field(repr=False)
    mail_accounts:tuple=()
    config_json:str=field(default="",repr=False)
    message_id:str=""


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS brain_unattended_runs(
        identity TEXT PRIMARY KEY, kind TEXT NOT NULL, source TEXT NOT NULL,
        revision TEXT NOT NULL, session TEXT NOT NULL UNIQUE, command_hash TEXT NOT NULL,
        created_at TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_unattended_claims(
        receipt_id TEXT PRIMARY KEY REFERENCES action_receipts(id) ON DELETE CASCADE,
        identity TEXT NOT NULL REFERENCES brain_unattended_runs(identity),
        tool TEXT NOT NULL, args_hash TEXT NOT NULL, mutating INTEGER NOT NULL)""")
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS brain_unattended_mutation_once
        ON brain_unattended_claims(identity,tool,args_hash) WHERE mutating=1""")
    db.execute("INSERT OR IGNORE INTO schema_migrations VALUES('single-brain-unattended-v1',?)",(now_iso(),))


def live(db,occ):
    if occ.kind=="daily":
        schedule_id,run_id=occ.source.split(":",1)
        row=db.execute("""SELECT r.status,r.schedule_revision,p.enabled,p.updated_at,p.prompt,
             p.mail_account_ids_json,p.mail_account_id
             FROM daily_prompt_runs r JOIN daily_prompts p ON p.id=r.prompt_id
             WHERE r.id=? AND p.id=?""",(run_id,schedule_id)).fetchone()
        if not row or tuple(row[:4])!=("running",occ.revision,1,occ.revision):return False
        accounts=json.loads(row[5] or "[]") or ([row[6]] if row[6] else [])
        return row[4]==occ.command and tuple(accounts)==occ.mail_accounts
    from ..connectors.messaging import remote,chat_commands
    setting=remote._SETTING if occ.kind=="remote" else chat_commands._KEY
    row=db.execute("SELECT value FROM settings WHERE key=?",(setting,)).fetchone()
    config=json.loads(row[0] or "{}") if row else {}
    if occ.kind=="monitor":config=config.get(occ.source) or {}
    expected=json.loads(occ.config_json)
    # The cursor is the only field the poller may change without a new
    # permission revision. The accepted occurrence must be its exact row.
    return bool(config.get("revision")==occ.revision and
        (occ.kind!="remote" or config.get("enabled")) and
        config.get("provider","apple")+"|"+config.get("chat_id","")==occ.source and
        str(config.get("cursor"))==occ.message_id and
        {k:v for k,v in config.items() if k!="cursor"}==
        {k:v for k,v in expected.items() if k!="cursor"})


@contextmanager
def _activate(occ,recoverable=False):
    from . import execution
    if ACTIVE.get() or execution.ACTIVE.get():raise PermissionError("Nested unattended authority is forbidden")
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        if not live(db,occ):raise PermissionError("Unattended source or revision is no longer active")
        row=db.execute("SELECT kind,source,revision,session,command_hash FROM brain_unattended_runs WHERE identity=?",(occ.identity,)).fetchone()
        expected=(occ.kind,occ.source,occ.revision,occ.session,digest(occ.command))
        if row:
            if not recoverable or tuple(row)!=expected:raise PermissionError("Unattended occurrence already claimed")
        else:db.execute("INSERT INTO brain_unattended_runs VALUES(?,?,?,?,?,?,?)",(occ.identity,*expected,now_iso()))
    token=ACTIVE.set(occ)
    try:yield occ
    finally:ACTIVE.reset(token)


def daily(run_id,task):
    accounts=json.loads(task.get("mail_account_ids_json") or "[]") or ([task["mail_account_id"]] if task.get("mail_account_id") else [])
    return _activate(Occurrence("daily","daily:"+run_id,task["updated_at"],"daily-"+run_id,
                    task["id"]+":"+run_id,task["prompt"],tuple(accounts)),recoverable=True)


def message(kind,cfg,message_id,command):
    if kind not in {"remote","monitor"}:raise ValueError("Unknown message entry")
    if not command or len(command)>2000 or not str(message_id).isdigit():raise PermissionError("Invalid authenticated message occurrence")
    source=cfg.get("provider","apple")+"|"+cfg["chat_id"]
    identity=kind+":"+digest(source+"|"+cfg["revision"]+"|"+str(message_id))
    return _activate(Occurrence(kind,identity,cfg["revision"],identity,source,command,
                     config_json=json.dumps(cfg,sort_keys=True),message_id=str(message_id)))


def validate(db,contract,tool,args,mutating):
    occ=ACTIVE.get()
    if not contract.unattended and not occ and not contract.session.startswith(("daily-","remote:","monitor:")):return None
    if not occ or contract.unattended!=occ.identity or contract.session!=occ.session or contract.origin!="resolved":
        return "Missing matching unattended cognitive occurrence."
    try:
        if not live(db,occ):return "Unattended source or revision changed."
    except (ValueError,TypeError,KeyError):return "Invalid unattended source."
    if tool.startswith(("desktop","github","software_")) or tool in {"messages_send","daily_updates_create"}:
        return "Operation is not available to unattended requests."
    if occ.kind=="daily" and occ.mail_accounts and tool.startswith("mail_") and args.get("account_id") not in occ.mail_accounts:
        return "Mail account is outside the automation selection."
    return None


def authorize_call(tool,args,mutating):
    """Independent live permission check outside the receipt DB writer lock."""
    occ=ACTIVE.get()
    if not occ:return None
    with closing(connect()) as db:
        if not live(db,occ):return "Unattended source or revision changed."
    if occ.kind=="daily":
        if mutating:
            from ..daily_updates.permissions import authorize
            ok,reason=authorize(occ.source.split(":",1)[0],occ.revision,tool,args)
            return None if ok else reason
        return None
    from ..connectors.messaging import remote,chat_commands,service
    cfg=json.loads(occ.config_json)
    provider=cfg.get("provider","apple")
    from ..security.egress import offline_mode
    if offline_mode() or not service.allowed(provider,cfg["chat_id"],"read") or not service.allowed(provider,cfg["chat_id"],"write"):
        return "Conversation authorization was revoked."
    if occ.kind=="remote":
        if tool=="notion_agenda" and not mutating:return None
        ok,reason=remote._authorized(cfg,occ.command,tool,args)
        return None if ok else reason
    if tool not in chat_commands.allowed_tools(cfg):return "Outside monitored conversation tool scope."
    ok,reason=chat_commands._guard(cfg,tool,args)
    return None if ok else reason


def recheck_handler(parent):
    """Revalidate independent grants at the effect boundary, outside writer locks."""
    if ACTIVE.get() and parent:
        reason=authorize_call(parent["tool"],parent["args"],parent["mutating"])
        if reason:raise PermissionError(reason)


def claim(db,rid,contract,tool,args,mutating):
    occ=ACTIVE.get()
    if not occ:return None
    from .execution import args_hash
    if mutating and occ.kind=="remote" and db.execute("SELECT 1 FROM brain_unattended_claims WHERE identity=? AND mutating=1",(occ.identity,)).fetchone():
        return "Only one remote mutation per authenticated occurrence."
    if mutating and db.execute("SELECT 1 FROM brain_unattended_claims WHERE identity=? AND tool=? AND args_hash=? AND mutating=1",(occ.identity,tool,args_hash(args))).fetchone():
        return "Unattended mutation already claimed; inspect before retrying."
    db.execute("INSERT INTO brain_unattended_claims VALUES(?,?,?,?,?)",(rid,occ.identity,tool,args_hash(args),int(mutating)))
    return None


def resolve_request(command):
    """Resolve and select the model once, before an unattended planner runs."""
    from . import context,routing
    occurrence=ACTIVE.get()
    session=occurrence.session if occurrence else ""
    res=context.resolve(command,command,session,use_memory=False,ephemeral=True,classify=False)
    res.unattended=True
    routing.decide(res,command,ephemeral=True)
    profile=routing.select_model(res,"auto","balanced")
    return res,profile["model"]
