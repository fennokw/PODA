"""Pure local application routing and preflight classifications. No OS access or dependencies."""
import re

TCC_BUNDLES = ("com.fennokw.poda", "com.fennokw.poda.native")

def launch_text(message):
    return re.sub(r"^\s*(?:(?:ok(?:ay)?|sure|yes|alright|now)[,.!]?\s+)+","",message or "",flags=re.I)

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
