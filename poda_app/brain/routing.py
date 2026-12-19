"""Single Brain request-routing policy. No tool execution or permission grants.

Deterministic cues are compatibility inputs to the authoritative Resolution.
Chat consumes a single immutable routing decision after explicit UI controls
and attachment preprocessing; provider handlers consume its selected scope.
"""
from dataclasses import dataclass
import json
import re
from ..chat.artifacts import creates_attachment, external_destination, requested_name

CAPABILITY_PHRASES = [
    "what can you access", "what do you have access", "do you have access", "are you connected", "what are you connected",
    "calendar access", "file access", "your capabilities", "capability ledger", "status report", "what can you do right now",
    "what integrations", "which integrations", "are you able to access", "can you create a file", "can you make a file",
    "can you write a file", "can you edit files", "can you change files", "can you read files", "can you run code",
    "can you execute code", "can you code into a file", "can you save to my desktop", "can you write to my desktop",
    "can you read my email", "can you read my inbox", "can you access my calendar", "what can you do with files",
    "could you do with files", "what could you do", "what can you do", "which files can you", "what files can you",
]

# A message that names a concrete task object is a request, never a capability question — even if it starts with "Can you".
_TASK_CUES = re.compile(
    r"\b(give me|show me|tell me|summar|overview|list|find|look up|look at|check|read my latest|latest|recent|past (day|week|hour)|last (day|week|night|hour)|"
    r"today|tonight|tomorrow|yesterday|this (week|morning|afternoon|evening)|next (week|month)|on (monday|tuesday|wednesday|thursday|friday|saturday|sunday)|"
    r"at what time|what time|when is|due|deadline|assignment|homework|class(es)?|lecture|meeting|schedule for|events? (on|for|i have)|"
    r"from [a-z0-9.]+@|@[a-z0-9.-]+\.[a-z]{2,}|gradescope|canvas|notion calendar|my notion|draft|reply to|send|archive|flag|unflag|mark)\b", re.I)
_STRONG_TASK = re.compile(r"\b(give me|show me|tell me|summar\w*|overview|list( me| my| the)?|find|look up|look at|check my|read my|read the|latest|most recent|draft|reply|send|archive|flag|unflag|mark|at what time|what time|when is|when are|what('s| is) on|what do i have)\b", re.I)
_ABILITY_SHAPE = re.compile(
    r"^\s*(what|which|do|does|are|is|can|could|would|how)\b.{0,40}\byou\b.{0,30}\b(access|connected|capab|able to|allowed|permission|can do|able)\b|"
    r"^\s*(can|could|are you able to|do you know how to|would you be able to)\s+you?\s*(read|see|access|open|edit|create|write|run|execute|send|modify|reach)\b[^?]{0,40}\?\s*$", re.I)

_INFORMATIONAL_OPENERS = re.compile(r"^\s*(what|which|could|can|would|are|is|do|does|how)\b", re.I)
_IMPERATIVE_FILE = re.compile(r"\b(create|make|write|save|put|export|generate|add)\b.{0,80}\b(file|folder|\.py|\.txt|\.md|\.json|\.js|\.html|\.csv|desktop|documents)\b", re.I | re.S)
_IMPERATIVE_EDIT = re.compile(r"\b(edit|change|modify|update|replace|rename|move|refactor|fix)\b.{0,80}\b(file|folder|\.py|\.txt|\.md|\.json|\.js|\.html|\.csv|desktop|documents|/users/|~/)", re.I | re.S)
_IMPERATIVE_READ = re.compile(r"\b(read|open|inspect|look at|scan|list|show me|search)\b.{0,80}\b(file|folder|directory|\.py|\.txt|\.md|\.json|desktop|documents|/users/|~/)", re.I | re.S)
_IMPERATIVE_DELETE = re.compile(r"\b(delete|remove|trash|erase)\b.{0,60}\b(file|folder|\.py|\.txt|\.md|\.json|desktop|documents)\b", re.I | re.S)


def is_capability_query(text: str) -> bool:
    """True only for questions ABOUT PODA's abilities. Any concrete task object (a date, an account, 'give me an overview',
    'latest email', 'events tomorrow') makes it a request that must be served, not answered with the ledger."""
    lower = " ".join((text or "").lower().split())
    if not lower:
        return False
    strong_task = _STRONG_TASK.search(lower)
    if requested_name(text) and not lower.startswith(("what ", "how ", "can you create a file?", "can you make a file?", "can you write a file?")):
        return False
    if any(p in lower for p in CAPABILITY_PHRASES) and not strong_task:
        return True
    if _TASK_CUES.search(lower):
        return False
    return bool(_ABILITY_SHAPE.search(lower)) and len(lower.split()) <= 14


def requested_action_intents(text: str) -> set[str]:
    lower = " ".join((text or "").lower().split())
    intents: set[str] = set()
    informational = bool(_INFORMATIONAL_OPENERS.match(lower)) and "?" in lower and not re.search(r"\b(please|now|go ahead)\b", lower)
    if informational or is_capability_query(lower):
        return intents  # questions about ability are not requests to act
    # Domain-aware dispatch: "move those emails to a folder" is a mailbox
    # operation, NOT an edit of files on the user's Desktop. Generic "file"
    # mentions alone are never proof of a filesystem side effect.
    mail_object = bool(re.search(r"\b(e-?mails?|inbox|mailbox|messages? from|senders?|subjects?)\b", lower))
    local_object = bool(re.search(r"\b(desktop|finder|filesystem|local files?|computer files?|disk|hard drive|source code|directory)\b|(?:~/|/users/)[^\s]+|\b[\w.-]+\.(?:py|txt|md|json|js|csv|pdf)\b", lower))
    route_to_mail = mail_object and not local_object
    chat_download = bool(requested_name(text))
    if not route_to_mail and _IMPERATIVE_FILE.search(lower) and (external_destination(lower) or (not chat_download and re.search(r"\b(?:folder|directory)\b", lower))):
        # Chat downloads are separate from writes to user-selected paths.
        intents.add("file_create")
    if not route_to_mail and _IMPERATIVE_EDIT.search(lower):
        intents.add("file_edit")
    if not route_to_mail and (not chat_download or local_object) and _IMPERATIVE_READ.search(lower):
        intents.add("file_read")
    if not route_to_mail and _IMPERATIVE_DELETE.search(lower):
        intents.add("file_delete")
    if any(t in lower for t in ["run this code", "execute this code", "run the script", "execute the script", "run python", "execute python", "run this file", "run the tests", "run pytest"]):
        intents.add("code_execute")
    if any(t in lower for t in ["send an email", "send email", "email them", "reply to", "forward this email"]):
        intents.add("email_send")
    if (mail_object and re.search(r"\b(move|mark|archive|label|flag|unflag|delete|trash|organize|sort)\b", lower)
            or any(t in lower for t in ["archive the email", "delete the email", "label the email", "mark as read", "move the email"])):
        intents.add("email_modify")
    if any(t in lower for t in ["read my email", "read my inbox", "check my inbox", "search my email", "search my inbox"]):
        intents.add("email_read")
    calendar_destination = re.search(r"\b(?:to|in|on|into)\s+(?:my |the )?(?:notion|calendar|to[- ]?do list)\b", lower)
    if ((not chat_download or calendar_destination) and re.search(r"\b(add|put|schedule|create|book)\b.{0,40}\b(calendar|notion|to[- ]?do list|event)\b", lower)
            or any(t in lower for t in ["create a calendar event", "create a notion page", "add a task to notion", "mark it done in notion", "update the notion page"])):
        intents.add("calendar_write")
    if any(t in lower for t in ["read my calendar", "check my calendar", "what's on my calendar", "what is on my calendar", "what's in my notion", "what is in my notion"]):
        intents.add("calendar_read")
    return intents



_ACTION_CUES = re.compile(r"\b(github|repository|repositories|web|online|file|folder|directory|desktop|documents|\.py|\.txt|\.md|\.json|\.js|\.html|\.csv|read|list|search|create|write|save|edit|change|modify|fix|refactor|run|execute|test|pytest|script|notion|calendar|to[- ]?do|remember|recall|earlier|previously|discuss(?:ed)?|talk(?:ed)?|mention(?:ed)?|remind|told|conversation|last time|what did (?:we|i) say|email|e-mail|inbox|mail|mailbox|message from|iMessage|text messages?|texts?|GroupMe|WhatsApp|Instagram|unread|newsletter|reply to|draft|flag|archive|schedule|agenda|events?|classes|class|lecture|recitation|assignment|homework|workload|projects?|tasks?|estimate|estimating|how long|time budget|study plan|due|deadline|exam|quiz|today|tonight|tomorrow|this week|next week|weekend|what do i have|what's on|every day|every morning|every afternoon|every evening|every weekday|daily update|daily brief|recurring|notify me)\b", re.I)

def looks_like_tool_task(message):
    return bool(_ACTION_CUES.search(message or "") or "https://" in (message or ""))

MAIL_TOPIC = re.compile(r"\b(email|emails|e-mail|inbox|mailbox|messages|meeting requests?|schedule(?:d)? tasks?|follow[- ]?ups?|what should i (?:check|reply))\b", re.I)
MAIL_ACTION = re.compile(r"\b(send|draft|reply to|forward|delete|archive|move|mark (?:as )?read|flag)\b", re.I)
MAIL_SEARCH = re.compile(r"\b(search|find|look through|check|review|summari[sz]e|overview|anything|which|what|did you find|show|list|give|tell|identify|prioriti[sz]e|rank|top|most important)\b", re.I)
FOLLOWUP = re.compile(r"\b(did you find|what did you find|any emails|anything i should|what about those|any results|did it find)\b", re.I)
CROSS_APP_WRITE = re.compile(
    r"\b(?:add|create|put|record|book|schedule|write|insert|update|move|change|sync|send)\b"
    r".{0,160}\b(?:calendar|notion|event|meetings?|appointments?|tasks?|projects?)\b"
    r"|\b(?:calendar|notion|events?)\b.{0,90}\b(?:add|create|update|sync|schedule)\b",
    re.I | re.S,
)

def is_compound_request(message: str) -> bool:
    """Keep read-only mail shortcut out of multi-stage read-then-write requests."""
    return bool(MAIL_TOPIC.search(message or "") and CROSS_APP_WRITE.search(message or ""))


_EXTERNAL_READ = re.compile(r"\b(?:my|our|connected) (?:calendar|inbox|e-?mail|notion|workload|projects?)\b|\b(?:search|check|read|pull|fetch|look up)\b.{0,40}\b(?:inbox|notion|calendar|e-?mails?|workload)\b", re.I)

def needs_separate_tools(message: str, intents: set[str], *, uploaded: bool = False) -> bool:
    local = {"file_create", "file_edit", "file_read"} if uploaded else set()
    return bool(external_destination(message) or intents - local or _EXTERNAL_READ.search(message))


def web_route(message,*,explicit_plugin=False):
    from ..connectors import research
    return research.should_plan(message,explicit_plugin=explicit_plugin)


def recovery_web_route(message):
    from ..connectors import research
    return research.permits_web(message)


def mail_read(message):
    if re.search(r"\b(?:iMessage|text messages?|texts?|GroupMe|WhatsApp|Instagram)\b",message,re.I) and not re.search(r"\b(?:e-?mails?|inbox|mailbox)\b",message,re.I):
        return False
    return bool(not MAIL_ACTION.search(message) and not is_compound_request(message) and MAIL_TOPIC.search(message) and MAIL_SEARCH.search(message))

_MUTATIONS={"file_create","file_edit","file_delete","code_execute","email_send","email_modify","calendar_write"}
_REFERENCE=re.compile(r"\b(?:it|that|those|this|the other|the same|earlier|previous(?:ly)?|again|last time|before that|resume|continue|unfinished)\b",re.I)
_ADVICE=re.compile(r"^\s*(?:how (?:do|can|could|should|would) (?:i|we)\b|what (?:would|could) happen if\b)",re.I)

def explicit_mode(message):
    """Deterministic high-certainty instructions outrank speculative classification."""
    if is_capability_query(message) or _ADVICE.search(message or ""):return "answer"
    actions=requested_action_intents(message)
    if actions & _MUTATIONS or is_compound_request(message):return "mutate"
    if mail_read(message):return "read"
    from ..agent.native_routing import literal_application_label
    # A literal request to open an application is itself an action; whether
    # the named program exists is separately established by native discovery.
    if literal_application_label(message):return "mutate"
    return None

def independent_instruction(message,mode):
    return bool(mode and not _REFERENCE.search(message or ""))

def mail_followup(message):
    # New searches with explicit dates, senders or accounts are independent.
    return bool(re.fullmatch(r"\s*(?:and\s+)?(?:what did you find|did you find(?: anything)?|what about those(?: emails)?|any results|did it find(?: anything)?|anything i should (?:check|reply to)|any emails)[.!?]*\s*",message or "",re.I))

def prior_mail(db,res,message):
    """Select a prior receipted search only from applicable user evidence.
    A generic follow-up after an unrelated question cannot revive stale mail.
    """
    if not res.history_allowed or res.unresolved_references or not mail_followup(message):
        return {}
    rows=[x for x in (res.recent_users or res.evidence) if x["role"]=="user" and x["stream_id"]=="session:"+res.session_id]
    chosen={x["id"] for x in res.referents if x["type"]=="experience"}
    if res.classification:
        rows=[x for x in res.evidence if x["id"] in chosen and x["role"]=="user" and x["stream_id"]=="session:"+res.session_id]
    elif rows:
        rows=[max(rows,key=lambda x:x["sequence_no"])]
    if len(rows)!=1 or not (mail_read(rows[0]["content"]) or is_compound_request(rows[0]["content"]) or mail_followup(rows[0]["content"])):
        return {}
    # Only a claimed successful dispatch for that exact source turn is
    # eligible. Legacy/unbound receipts do not establish a referent.
    found=db.execute("""SELECT r.id,r.args_json,d.args_hash FROM action_receipts r
      JOIN brain_dispatch_contracts d ON d.receipt_id=r.id
      WHERE r.session_id=? AND d.session_id=? AND d.request_id=? AND d.state='dispatched'
      AND r.tool='mail_search' AND r.outcome='succeeded' AND r.verification IS NOT NULL AND r.verification!=''
      ORDER BY r.started_at DESC LIMIT 25""",(res.session_id,res.session_id,rows[0]["id"])).fetchall()
    if not found:return {}
    from .execution import args_hash
    try:
        choices=[]
        for rid,raw,digest in found:
            args=json.loads(raw)
            if not isinstance(args,dict) or args_hash(args)!=digest:
                res.unresolved_references.append("prior mail scope cannot be verified against dispatch")
                return {}
            choices.append((rid,args))
    except (TypeError,ValueError):
        res.unresolved_references.append("invalid prior mail scope")
        return {}
    if len({json.dumps(args,sort_keys=True) for _,args in choices})!=1 or len(found)==25:
        res.unresolved_references.append("multiple prior mail search scopes")
        return {}
    rid,args=choices[0]
    event_id=rows[0]["id"]
    if event_id not in chosen:
        res.referents.append({"type":"experience","id":event_id,"evidence_ids":[event_id]})
    return {"receipt_id":rid,"event_id":event_id,"args":args}

def attachment_retry(res,message):
    from ..chat import artifacts
    if res.unresolved_references or not artifacts.is_attachment_retry(message):return message
    chosen={x["id"] for x in res.referents if x["type"]=="experience"}
    candidates=[x for x in (res.evidence if res.classification else (res.recent_users or res.evidence)) if x["role"]=="user" and x["stream_id"]=="session:"+res.session_id and not artifacts.is_attachment_retry(x["content"])]
    if res.classification:candidates=[x for x in candidates if x["id"] in chosen]
    elif not res.history_allowed:candidates=[x for x in res.recent_users if x["role"]=="user" and x["stream_id"]=="session:"+res.session_id and not artifacts.is_attachment_retry(x["content"])]
    if not candidates:return message
    prior=max(candidates,key=lambda x:x["sequence_no"])
    text=prior["content"]
    if requested_name(text) and not is_capability_query(text) and not requested_action_intents(text):
        if prior["id"] not in chosen:res.referents.append({"type":"experience","id":prior["id"],"evidence_ids":[prior["id"]]})
        return text
    return message

@dataclass(frozen=True)
class Intent:
    message:str
    actions:tuple
    capability:bool
    tool_task:bool
    mail_read:bool
    mail_compound:bool
    objective_task:bool

def inspect_request(res,message,*,native=False,plugin=None,mail_history=None):
    actions=tuple(sorted(requested_action_intents(message)))
    capability=is_capability_query(res.original) and not actions and not plugin and not native
    compound=is_compound_request(message)
    mail=mail_read(message) or bool(mail_history and mail_followup(message))
    if mail_followup(message) and re.search(r"\bthose\s+emails\b",message,re.I) and not mail_history:
        mail=False
        if not res.unresolved_references:res.unresolved_references.append("no verified prior mail scope for those emails")
    if plugin and plugin!="mail":mail=compound=False
    if res.unresolved_references or capability:mail=compound=False
    tool_task=looks_like_tool_task(message)
    objective=bool(message and not res.unresolved_references and not capability and
        res.operation_mode!="answer" and (native or actions or compound or plugin or tool_task))
    if capability:res.operation_mode="answer"
    elif mail and not compound and res.operation_mode=="unknown":res.operation_mode="read"
    return Intent(message,actions,capability,tool_task,mail,compound,objective)

@dataclass(frozen=True)
class Route:
    message:str
    capability:bool
    actions:tuple
    tool_task:bool
    mail_read:bool
    mail_compound:bool
    native:bool
    web:bool
    separate_tools:bool
    direct:bool
    plan_tools:bool
    prior_mail_receipt:str|None=None
    artifact_event:str|None=None
    artifact_name:str|None=None
    recovery_web:bool=False
    plugin:str|None=None

def decide(res,message,*,native=False,plugin=None,discussion_mode="",sandbox_target=False,
           uploaded=False,archive=False,exact_reexport=False,ephemeral=False,previous=False,
           resume=False,practice=False,folder_progress=False,mail_history=None,intent=None):
    if res.route is not None:raise ValueError("Request routing is already resolved")
    intent=intent or inspect_request(res,message,native=native,plugin=plugin,mail_history=mail_history)
    if intent.message!=message:raise ValueError("Routing intent belongs to another request")
    actions,capability,tool_task,mail,compound=intent.actions,intent.capability,intent.tool_task,intent.mail_read,intent.mail_compound
    web=bool(message and not capability and not res.unresolved_references and not practice and not native and plugin in (None,"web") and not exact_reexport and web_route(message,explicit_plugin=plugin=="web" or discussion_mode=="research"))
    separate=bool(native or plugin or web or needs_separate_tools(message,set(actions),uploaded=uploaded))
    name=requested_name(message)
    structured_export=bool(name and name.rsplit(".",1)[-1].lower() in {"csv","tsv","json"}
                           and creates_attachment(message) and not actions and not sandbox_target
                           and not folder_progress and not mail and not compound)
    direct=bool(not ephemeral and not previous and not separate and (uploaded or archive and not sandbox_target or structured_export))
    plan=bool(resume or (not direct and not previous and (native or plugin or web or discussion_mode in {"build","research"} or sandbox_target or tool_task or folder_progress or re.search(r"\b(?:click|window|type into|minimi[sz]e|accessibility)\b",message,re.I))))
    if not message or capability or res.unresolved_references or practice or (res.operation_mode=="answer" and _ADVICE.search(message) and not plugin):
        plan=False
        mail=False
        compound=False
    recovery=bool(plan and not native and not plugin and not web and recovery_web_route(message))
    res.route=Route(message,capability,actions,tool_task,mail,compound,bool(native),web,separate,direct,plan,(mail_history or {}).get("receipt_id"),res.artifact_event,res.artifact_name,recovery,plugin)
    res.query=message
    return res.route

def action_block_required(res,message):
    return bool(res.unresolved_references and (res.operation_mode=="mutate" or requested_action_intents(message) or looks_like_tool_task(message) or mail_followup(message)))

def select_model(res,mode,thinking_level):
    """The model selector receives only the sealed effective request."""
    from ..runtime import models
    if res.route is None or res.route.message!=res.query:raise ValueError("Missing current resolved route")
    profile=models.resolve(res.route.message,mode,thinking_level)
    res.model_profile={k:profile[k] for k in ("profile","model","num_ctx") if k in profile}
    return profile


def _assistant_candidates(res):
    """Read-only, same-stream records already obtained by the resolver."""
    records=[x for x in res.recent_assistants if x["stream_id"]=="session:"+res.session_id]
    selected={x["id"] for x in res.referents if x["type"]=="experience"}
    if res.classification and selected:
        # A selected user request can identify its immediately following reply.
        records=[x for x in records if x["id"] in selected or x.get("previous_event_id") in selected]
    elif res.classification and res.classification.get("referents"):
        return []
    return records

def _bind_artifact(res,record,name=None):
    if record:
        res.artifact_event=record["id"]
        if not any(x["id"]==record["id"] for x in res.referents):
            res.referents.append({"type":"experience","id":record["id"],"evidence_ids":[record["id"]]})
    res.artifact_name=name

def _other_target(message):
    return bool(re.search(r"\b(?:other|different|earlier|older|first|second)\s+(?:\w+\s+)?(?:file|document|pdf|spreadsheet|workbook|script|reply|diagram|chart)\b",message,re.I))

def artifact_reply(res,message,*,diagram=False):
    if res.unresolved_references:return None
    records=_assistant_candidates(res)
    if diagram:
        matches=[]
        for row in records:
            blocks=re.findall(r"(?:^|\n)[ \t]*\x60\x60\x60mermaid[ \t]*\n(.*?)\n[ \t]*\x60\x60\x60",row["content"],re.I|re.S)
            if blocks:matches.append((row,blocks[-1].strip()[:32000]))
        if not matches:return None
        if _other_target(message) and len(matches)>1:
            res.unresolved_references.append("multiple possible diagrams; specify the original reply")
            return None
        row,body=matches[0]
        _bind_artifact(res,row)
        return body
    if not records:return None
    if _other_target(message) and len(records)>1:
        res.unresolved_references.append("multiple possible replies; specify the original reply")
        return None
    row=records[0]
    _bind_artifact(res,row)
    return row

def workspace_target(res,message,names):
    """Resolve the exact local artifact; inventory supplies existence, not intent."""
    from ..chat import artifacts
    if external_destination(message) or res.unresolved_references:return False,None
    named=[name for name in names if re.search(r"(?<![\w./\\])"+re.escape(name)+r"(?![\w./\\])",message,re.I)]
    if len(named)>1 and artifacts.refers_to_workspace(message,None,names):
        res.unresolved_references.append("multiple named workspace files; specify the exact target")
        return False,None
    if len(named)==1 and artifacts.refers_to_workspace(message,None,names):
        _bind_artifact(res,None,named[0])
        return True,named[0]
    records=[x for x in _assistant_candidates(res) if x.get("sandbox_file") in names]
    recent=records[0]["sandbox_file"] if records else None
    requested=artifacts.refers_to_workspace(message,recent,names)
    if not requested:return False,None
    distinct={x["sandbox_file"] for x in records}
    if _other_target(message) and len(distinct)!=1:
        res.unresolved_references.append("ambiguous workspace file; specify its exact filename")
        return False,None
    if recent:
        _bind_artifact(res,records[0],recent)
    return requested,recent


def validate_target(route,tool,args):
    """A planner can refine a concrete operation, not replace its resolved target."""
    if route and route.artifact_name and tool in {"sandbox_read","sandbox_write"}:
        if args.get("path")!=route.artifact_name:
            return False,"Tool target differs from the Brain-selected workspace filename."
    return True,""
