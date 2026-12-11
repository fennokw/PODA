"""Pure local application routing and preflight classifications. No OS access or dependencies."""
import re

TCC_BUNDLES = ("com.fennokw.poda", "com.fennokw.poda.native")

def launch_text(message):
    return re.sub(r"^\s*(?:(?:ok(?:ay)?|sure|yes|alright|now|perfect|great|thanks)[,.!]?\s+)+","",message or "",flags=re.I)

def project_launcher_name(message):
    """Explicit request to run a named app via a .command file, not source text."""
    text=launch_text(message)
    match=re.match(r"^\s*(?:please\s+)?(?:open|launch|start|run)\s+(?:up\s+)?(.{1,100}?)\s+(?:using|via|with|from|in)\s+(?:the\s+)?(?:(?:[\w.-]+)?\.command\b|command\s+(?:file|launcher)\b)",text,re.I)
    if not match: return ""
    return match.group(1).strip("\"“”' ")

def background_requested(message):
    """Explicit user preference; never infer foreground permission from UI text."""
    return bool(re.search(r"\b(?:in the background|background[- ]only|work in background|without (?:stealing|taking|changing) (?:my )?focus|without bringing (?:it|the (?:app|window)) (?:forward|to the foreground)|do not (?:activate|focus|bring forward))\b",message or "",re.I))

def launcher_request(message):
    """Extract a literal launcher only from an explicit current launch request."""
    message=launch_text(message)
    if not re.match(r"^\s*(?:please\s+)?(?:open|launch|start|run)\b",message,re.I):
        return None
    # Supports open up NAME in PATH, using/via/with PATH, direct PATH,
    # quoted names, and paths containing spaces. Never interpret shell syntax.
    candidates=list(re.finditer(r"""(?<![\w:/])(?:["“'](?P<quoted>(?:/|~/)[^\n"”']+?\.command)["”']|(?P<plain>(?:/|~/)[^\n"”']+?\.command)(?=\s|$|[.,;]))""",message,re.I))
    if len(candidates)!=1: return None
    m=candidates[0]
    path=m.group("quoted") or m.group("plain")
    if any(ch in path for ch in "\r\n\x00"): return None
    return path

def launcher_app_name(message):
    message=launch_text(message)
    path=launcher_request(message)
    if not path: return project_launcher_name(message)
    prefix=message[:message.index(path)].strip().rstrip("\"“'")
    prefix=re.sub(r"^\s*(?:please\s+)?(?:open|launch|start|run)(?:\s+up)?(?:\s+|$)","",prefix,flags=re.I)
    prefix=re.sub(r"\s+(?:in|using|via|with|from|at)\s*$","",prefix,flags=re.I).strip("\"“”' ")
    return prefix[:120]

def _app_names(app):
    names=[app.get("name",""),*(app.get("aliases") or [])]
    aliases=[]
    for n in names:
        if not isinstance(n,str): continue
        aliases.append(n)
        # Versioned application bundles can also be named by their product.
        aliases.append(re.sub(r"\s+\d+(?:\.\d+)*(?:\s+(?:suite|standard|lite|intro|pro))?$","",n,flags=re.I))
    return list(dict.fromkeys(n for n in aliases if len(re.sub(r"[^\w]","",n))>=3))

def app_name_matches(message,app):
    if app.get("bundle") in TCC_BUNDLES: return False
    for name in _app_names(app):
        # Flexible spacing/punctuation, but preserve whole-name boundaries.
        tokens=re.findall(r"[^\W_]",name,flags=re.UNICODE)
        if len(tokens)<3: continue
        pattern=r"(?<!\w)"+r"[\s._-]*".join(re.escape(t) for t in tokens)+r"(?!\w)"
        if re.search(pattern,message,re.I): return True
    return False

def preflight_failure(error):
    match=re.search(r"NO_INPUT_RETRY:(geometry|stale|busy|occluded):",str(error or ""))
    return match.group(1) if match else None



def project_folder_matches(name,folder):
    norm=lambda value: re.sub(r"[^\w]","",value.casefold()).replace("_","")
    wanted=norm(name)
    actual=norm(folder)
    return len(wanted)>=3 and actual in {wanted,wanted+"main",wanted+"master",wanted+"develop",wanted+"dev",wanted+"source"}


def explicit_launch_target(message):
    """Identify the object of a launch verb, not names elsewhere in the task."""
    text=launch_text(message)
    m=re.match(r"^\s*(?:please\s+)?(?:open|launch|start|switch to)\s+(?:up\s+)?(?:the\s+)?([^/\n]{1,100}?)(?=\s+(?:and\b|then\b|using\b|via\b|with\b|from\b|in\b)|[.!?,;]|$)",text,re.I)
    if not m: return ""
    raw=m.group(1).strip().strip("\"“”' ")
    if _generic_application_label(raw):return ""
    name=re.sub(r"\s+(?:app|application|program|software)$","",raw,flags=re.I).strip("\"“”' ")
    if re.search(r"\b(?:file|folder|document|website|browser tab|link|email|calendar|settings|menu|page|track|song|deck|it|this|that)\b",name,re.I): return ""
    return name

def exact_app_name(name,app):
    if app.get("bundle") in TCC_BUNDLES: return False
    norm=lambda x: re.sub(r"[\W_]","",x.casefold())
    return any(norm(name)==norm(n) for n in _app_names(app))

def contextual_app_matches(message,apps):
    """An explicit launch object or named 'in APP' suffix outranks incidental terms."""
    target=launcher_app_name(message) or explicit_launch_target(message)
    if target: return [a for a in apps if exact_app_name(target,a)]
    text=launch_text(message).rstrip(" .!?")
    found=[]
    for app in apps:
        if app.get("bundle") in TCC_BUNDLES: continue
        for name in _app_names(app):
            pattern=r"[\s._-]*".join(re.escape(t) for t in re.findall(r"[^\W_]",name))
            if not pattern: continue
            m=re.search(r"\b(?:in|using|on|with)\s+(?:the\s+)?"+pattern+r"(?:\s+(?:app|application))?(?:\s+(?:\[)?(\d+)(?:\])?)?(?=\s*(?:[,.!?;]|$|\band\b|\bthen\b|\busing\b|\bwith\b|\bwithout\b|\bfrom\b))",text,re.I)
            if m and (not m.group(1) or str(app.get("pid"))==m.group(1)):
                found.append(app); break
    return found

def launcher_clarification(message):
    """User-authored folder reference, not assistant-generated shell code."""
    text=launch_text(message)
    if not re.search(r"\b(?:open|launch|start|run|execute|look)\b",text,re.I) or not re.search(r"(?:\.command\b|\bcommand\s+file\b|\bstart\s+command\b)",text,re.I): return ""
    m=re.search(r"\b(?:in|inside)\s+(?:the\s+)?([A-Za-z0-9][A-Za-z0-9 _.-]{1,80}?)\s+(?:folder|file|directory|project)\b",text,re.I)
    return m.group(1).strip() if m else ""

def retry_request(message):
    return bool(re.fullmatch(r"\s*(?:please\s+)?(?:try again|retry(?: it)?|continue(?: the (?:original )?(?:task|workflow|request))?|(?:yes[,.!]?\s+)?(?:you are allowed to run it[.!]?\s*)?(?:now\s+)?run it(?: and do what i said)?|do what i said)[.!]?\s*",message,re.I))

def resolve_followup(message,prior_user_turns):
    """Resolve only explicit retries/launcher clarifications from same-chat user turns."""
    if not (retry_request(message) or launcher_clarification(message) or project_launcher_name(message)):
        return message
    project=launcher_clarification(message) or project_launcher_name(message)
    if retry_request(message):
        for prior in prior_user_turns:
            if retry_request(prior): continue
            if launcher_clarification(prior) or project_launcher_name(prior) or launcher_request(prior):
                return resolve_followup(prior,prior_user_turns[prior_user_turns.index(prior)+1:])
            return prior
        return message
    if launcher_request(message): return message
    if not project: return message
    # Preserve the original requested venue/operations on a launcher correction.
    for prior in prior_user_turns:
        name=explicit_launch_target(prior)
        if name and re.sub(r"[\W_]","",name.casefold())==re.sub(r"[\W_]","",project.casefold()) and not (project_launcher_name(prior) or launcher_request(prior)):
            tail=re.search(r"\b(?:and|then)\b.*",prior,re.I|re.S)
            return "Open "+project+" using the command file"+(" "+tail.group(0) if tail else "")+"\nLatest user clarification: "+message
    if project_launcher_name(message): return message
    return "Open "+project+" using the command file.\nLatest user clarification: "+message

def parse_visual_proposal(raw):
    """Strict JSON, optionally fenced. Never extract arbitrary embedded commands."""
    import json
    if not isinstance(raw,str): raise ValueError("Missing vision response")
    value=raw.strip()
    if value.startswith("```"):
        value=re.sub(r"^```(?:json)?\s*","",value,flags=re.I)
        value=re.sub(r"\s*```$","",value)
    obj=json.loads(value)
    if not isinstance(obj,dict) or obj.get("action") not in {"click","double_click","drag","scroll","key","type","done","blocked"}:
        raise ValueError("Unsupported vision action")
    return obj


def needs_visual_refinement(proposal,progress):
    """Refine an ungrounded small/uncertain target, regardless of application."""
    if proposal.get("action")!="click" or type(proposal.get("target_id")) is int:return False
    x,y=proposal.get("x"),proposal.get("y")
    if not all(type(v) in (int,float) and .01<v<.99 for v in (x,y)):return False
    if proposal.get("refine") is not True:return False
    for old in (progress or [])[-3:]:
        if old.get("changed") or old.get("target_tiles_changed") or old.get("ocr_changed"):continue
        if old.get("gesture",old.get("action"))!="click":continue
        ox,oy=old.get("x"),old.get("y")
        if type(ox) in (int,float) and type(oy) in (int,float) and abs(x-ox)<.035 and abs(y-oy)<.035:return False
    return True


# Generic noun phrases are references, never application names or PID grants.
_GENERIC_LABEL=re.compile(r"^(?:(?:the|that|this|same|other|previous|last|earlier|prior|original|another)\s+)*(?:app(?:lication)?|program|software|window)(?:\b.*)?$",re.I)
_DEICTIC_LABEL=re.compile(r"^(?:(?:the|that|this)\s+)?(?:it|that|this|other|one|previous|last|earlier|prior|same|original|another)$",re.I)

def _generic_application_label(label):
    return bool(_GENERIC_LABEL.fullmatch(label.strip()) or _DEICTIC_LABEL.fullmatch(label.strip()))

def literal_application_label(message):
    """Return a literal user-authored launch label, never a historical pronoun."""
    label=launcher_app_name(message) or explicit_launch_target(message)
    return label if label and not _generic_application_label(label) else ""
