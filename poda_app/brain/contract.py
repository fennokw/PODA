"""Validated cognitive resolution, used by execution without granting access."""
import re
from . import graph

FOLLOWUP={"resume","clarification","correction","change_target","cancel"}
GENERIC_APP=re.compile(r"^(?:the )?(?:app(?:lication)?|program|software|window)(?:\b.*)?$",re.I)
REFERENCE_APP=re.compile(r"\b(?:(?:the|that|this|same|other|previous) (?:program|application|app|window)|(?:open|launch|switch to|reopen) (?:it|that|this)\b)",re.I)

def finalize(db,res,allow_history=True):
    from . import objectives
    from ..agent import native_routing
    from . import routing
    c=res.classification or {}
    mode=routing.explicit_mode(res.query)
    if routing.independent_instruction(res.query,mode):
        c={}
        res.classification=None
    res.operation_mode=mode or c.get("operation","unknown")
    # A contradictory semantic classification (answer + mutate) is not a
    # mutation request. Only normalize when no independent domain/action
    # cue exists; explicit tool actions and ambiguous references stay gated.
    if not mode and c.get("intent")=="answer" and res.operation_mode=="mutate" and not routing.looks_like_tool_task(res.query) and not routing.requested_action_intents(res.query):
        res.operation_mode="answer"
    res.resolved_intent=c.get("intent",res.intent)
    if mode=="answer" and routing.independent_instruction(res.query,mode):res.resolved_intent="answer"
    chosen=set(c.get("referents",[]))
    res.referents=[{"type":"experience","id":r["id"],"evidence_ids":[r["id"]]} for r in res.evidence if r["id"] in chosen]
    res.selected_objective_ids=[]
    res.constraints=[]
    if native_routing.background_requested(res.original):res.constraints.append("background_only")
    if c.get("unresolved"):res.unresolved_references.append("ambiguous historical reference")
    goals=[]
    if allow_history and not res.temporal_error and db.execute("SELECT 1 FROM sqlite_master WHERE name='brain_objectives'").fetchone():
        cross=bool(res.time_scope or any(row["id"] in chosen and row["stream_id"]!="session:"+res.session_id for row in res.evidence) or re.search(r"\b(?:another|other|previous) chat\b",res.original,re.I))
        goals=objectives.list_goals(db,None if cross and not res.temporal_stream_only else res.session_id,active_only=True,limit=100)
        if res.time_scope:
            goals=[g for g in goals if db.execute("""SELECT 1 FROM brain_objective_events l JOIN brain_events e ON e.id=l.event_id WHERE l.objective_id=? AND e.state!='deleted' AND julianday(e.occurred_at)>=julianday(?) AND julianday(e.occurred_at)<julianday(?) LIMIT 1""",(g["id"],*res.time_scope)).fetchone()]
        if chosen and res.resolved_intent in FOLLOWUP:
            for goal in goals:
                linked={r[0] for r in db.execute("SELECT event_id FROM brain_objective_events WHERE objective_id=?",(goal["id"],))}
                if linked&chosen:res.selected_objective_ids.append(goal["id"])
        if len(res.selected_objective_ids)>1:
            res.unresolved_references.append("multiple matching objectives")
        if res.resolved_intent=="resume" and not res.selected_objective_ids and not c.get("unresolved") and res.intent=="resume":
            if len(goals)==1:res.selected_objective_ids=[goals[0]["id"]]
            elif len(goals)>1:res.unresolved_references.append("multiple unfinished objectives")
    exact=objectives.explicit_selection(res.original) if allow_history and not res.temporal_error else None
    if exact:
        found=db.execute("SELECT 1 FROM brain_objectives WHERE id=? AND state IN ('active','paused','blocked')",(exact,)).fetchone()
        res.resolved_intent="resume"
        res.selected_objective_ids=[exact] if found else []
        res.unresolved_references=[] if found else ["unknown or terminal objective"]
    explicit=native_routing.literal_application_label(res.original)
    if explicit:
        # A literal name is a lookup label, not a validated OS identity.
        res.routing_hint="native_lookup"
        res.target_label=explicit
    elif allow_history and chosen and (REFERENCE_APP.search(res.original) or res.resolved_intent in FOLLOWUP) and not res.unresolved_references:
        labels=set()
        for row in res.evidence:
            if row["id"] in chosen and row["role"]=="user":
                label=native_routing.literal_application_label(row["content"])
                if label:labels.add(label)
        if len(labels)==1:
            res.target_label=next(iter(labels));res.routing_hint="native_lookup"
        elif len(labels)>1:res.unresolved_references.append("competing application references")
    # Never silently select the last active native grant for an unresolved
    # historical application reference. A literal newly named app wins.
    # An unqualified cross-chat "previous program" has no well-defined
    # global target even if a small model guessed one of several records.
    # A distinguishing task phrase, named source, or exact current stream
    # can disambiguate; global recency alone cannot.
    if not explicit and re.fullmatch(r"\s*(?:please\s+)?(?:open|launch|reopen|switch to|use|inspect|control)\s+(?:the\s+)?(?:previous|last|other|same|earlier)\s+(?:app(?:lication)?|program|window|software)[.!?]?\s*",res.original,re.I):
        local={native_routing.literal_application_label(r["content"]) for r in res.evidence if r["role"]=="user" and r["stream_id"]=="session:"+res.session_id}
        candidates={native_routing.literal_application_label(r["content"]) for r in res.evidence+res.classifier_candidates if r["role"]=="user"}
        local.discard("");candidates.discard("")
        if len(local)!=1 and len(candidates)>1:
            res.target_label="";res.target_bundle="";res.routing_hint=""
            res.selected_objective_ids=[]
            res.unresolved_references.append("competing application references")
    if REFERENCE_APP.search(res.original) and not explicit and not res.target_label and not res.selected_objective_ids:
        if res.operation_mode!="answer" and (res.resolved_intent in FOLLOWUP or re.search(r"\b(?:open|launch|reopen|switch to|control|click|inspect|use)\b",res.original,re.I)):
            res.unresolved_references.append("application identity requires a unique retained user reference")
    res.required_state_refresh=bool(res.target_label or res.selected_objective_ids or res.resolved_intent in FOLLOWUP)
    return res

def apply_native_target(res,message,apps):
    """Match exact name only against freshly observed OS records."""
    from ..agent.native_routing import exact_app_name,contextual_app_matches
    if res and res.unresolved_references:
        return []
    if res and res.target_label and res.routing_hint=="native_lookup":
        return [a for a in apps if exact_app_name(res.target_label,a) and (not res.target_bundle or a.get("bundle")==res.target_bundle)]
    return contextual_app_matches(message,apps)


def native_requested(res,message,session,*,plugin=None,previous=None,ephemeral=False,practice=False,intent=None):
    """One native routing decision; discovery is a capability, not authority.

    Explicit UI selection and reviewed continuation are stronger than inferred
    routing. An ambiguous reference may never select a previous application.
    """
    if ephemeral or practice or not message or res.unresolved_references:
        return False
    if plugin:
        return plugin=="desktop"
    if previous:
        return bool(previous.get("plan",{}).get("native"))
    if res.refresh_only:
        return True
    if res.operation_mode=="answer":
        return False
    if res.routing_hint=="native_lookup" and res.target_label and res.referents:
        return True
    from ..agent import native_routing
    if native_routing.launcher_request(message) or native_routing.project_launcher_name(message):
        return True
    if intent is not None:
        return bool(intent(message,session))
    from ..computer_use import intent as native_intent
    from ..agent import tools
    from .execution import scope
    from time import monotonic
    if res.session_id != session:
        return False
    def probe(name):
        if name not in {"desktop_native_discover","desktop_native_installed"}:
            raise ValueError("Not an application identity observation")
        entry=res.native_preflight.get(name)
        if entry and entry[0]==message and monotonic()-entry[1]<=5:
            return entry[2]["result"]["result"]
        with scope(res):
            reply=tools.execute(name,{},session_id=session)
        if not reply["result"].get("ok"):
            raise RuntimeError("Native identity observation unavailable")
        res.native_preflight[name]=(message,monotonic(),reply)
        return reply["result"]["result"]
    requested=bool(native_intent(message,session,probe=probe))
    if not requested:
        res.native_preflight.clear()
    return requested

def take_native_preflight(res,message,session,name):
    """Consume a fresh, same-request name observation once.

    Names are routing evidence only; the native planner still observes the
    exact PID/window and obtains independent authorization before any input.
    """
    from time import monotonic
    if res is None or res.session_id!=session:
        return None
    entry=res.native_preflight.pop(name,None)
    if entry and entry[0]==message and monotonic()-entry[1]<=5:
        return entry[2]
    return None


def native_followup(res,message,session,*,intent=None):
    """Resolve explicit retry/launcher clarification using only scoped user evidence."""
    if res.unresolved_references or res.operation_mode=="answer":
        return message
    from ..agent.native_routing import resolve_followup
    if not res.history_allowed:return message
    turns=res.user_turns
    if res.classification:
        selected={r["id"] for r in res.referents if r["type"]=="experience"}
        turns=[r["content"] for r in res.evidence if r["id"] in selected and r["role"]=="user" and r["stream_id"]=="session:"+session]
    resolved=resolve_followup(message,turns)
    return resolved if resolved!=message and native_requested(res,resolved,session,intent=intent) else message


def native_read_only(res,message):
    if res and res.refresh_only:
        return True
    if res and res.operation_mode in {"answer","read","mutate"}:
        return res.operation_mode!="mutate"
    return bool(re.search(r"\b(?:inspect|read|show|look at|check)\b",message,re.I) and
        not re.search(r"\b(?:play|edit|click|change|modify|adjust|type|control|load|select|drag|scroll|write)\b",message,re.I))
