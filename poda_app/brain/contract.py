"""Validated cognitive resolution, used by execution without granting access."""
import re
from . import graph

FOLLOWUP={"resume","clarification","correction","change_target","cancel"}
GENERIC_APP=re.compile(r"^(?:the )?(?:app(?:lication)?|program|software|window)(?:\b.*)?$",re.I)
REFERENCE_APP=re.compile(r"\b(?:the (?:program|application|app|window)|same (?:program|application|app|window))\b",re.I)

def finalize(db,res,allow_history=True):
    from . import objectives
    from ..agent import native_routing
    c=res.classification or {}
    res.operation_mode=c.get("operation","unknown")
    res.resolved_intent=c.get("intent",res.intent)
    chosen=set(c.get("referents",[]))
    res.referents=[{"type":"experience","id":r["id"],"evidence_ids":[r["id"]]} for r in res.evidence if r["id"] in chosen]
    res.selected_objective_ids=[]
    res.constraints=[]
    if native_routing.background_requested(res.original):res.constraints.append("background_only")
    if c.get("unresolved"):res.unresolved_references=["ambiguous historical reference"]
    goals=[]
    if allow_history and db.execute("SELECT 1 FROM sqlite_master WHERE name='brain_objectives'").fetchone():
        cross=bool(res.time_scope or any(row["id"] in chosen and row["stream_id"]!="session:"+res.session_id for row in res.evidence) or re.search(r"\b(?:another|other|previous) chat\b",res.original,re.I))
        goals=objectives.list_goals(db,None if cross else res.session_id,active_only=True,limit=30)
        if chosen and res.resolved_intent in FOLLOWUP:
            for goal in goals:
                linked={r[0] for r in db.execute("SELECT event_id FROM brain_objective_events WHERE objective_id=?",(goal["id"],))}
                if linked&chosen:res.selected_objective_ids.append(goal["id"])
        if len(res.selected_objective_ids)>1:
            res.unresolved_references.append("multiple matching objectives")
        if res.resolved_intent=="resume" and len(goals)==1 and not res.selected_objective_ids and not c.get("unresolved"):
            res.selected_objective_ids=[goals[0]["id"]]
    exact=objectives.explicit_selection(res.original) if allow_history else None
    if exact:
        found=db.execute("SELECT 1 FROM brain_objectives WHERE id=? AND state IN ('active','paused','blocked')",(exact,)).fetchone()
        res.resolved_intent="resume"
        res.selected_objective_ids=[exact] if found else []
        res.unresolved_references=[] if found else ["unknown or terminal objective"]
    explicit=native_routing.launcher_app_name(res.original) or native_routing.explicit_launch_target(res.original)
    if explicit and not GENERIC_APP.match(explicit):
        # A literal name is a lookup label, not a validated OS identity.
        res.routing_hint="native_lookup"
        res.target_label=explicit
    elif allow_history and chosen and (REFERENCE_APP.search(res.original) or res.resolved_intent in FOLLOWUP) and not res.unresolved_references:
        labels=set()
        for row in res.evidence:
            if row["id"] in chosen and row["role"]=="user":
                label=native_routing.launcher_app_name(row["content"]) or native_routing.explicit_launch_target(row["content"])
                if label and not GENERIC_APP.match(label):labels.add(label)
        if len(labels)==1:
            res.target_label=next(iter(labels));res.routing_hint="native_lookup"
        elif len(labels)>1:res.unresolved_references.append("competing application references")
    res.required_state_refresh=bool(res.target_label or res.selected_objective_ids or res.resolved_intent in FOLLOWUP)
    return res

def apply_native_target(res,message,apps):
    """Match exact name only against freshly observed OS records."""
    from ..agent.native_routing import exact_app_name,contextual_app_matches
    if res and res.target_label and res.routing_hint=="native_lookup":
        return [a for a in apps if exact_app_name(res.target_label,a) and (not res.target_bundle or a.get("bundle")==res.target_bundle)]
    return contextual_app_matches(message,apps)
