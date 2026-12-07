"""Public application knowledge; never transmit a private task, path or window title."""
from __future__ import annotations
import json
import hashlib
import re
import time
from urllib.parse import urlsplit
from threading import RLock

# Curated canonical entry points avoid the free search provider's unrelated
# Wikipedia/GitHub results. The fixed topic is public and contains no user data.
DOCS={
    "virtualdj":("VirtualDJ","load deck play file browser",("virtualdj.com",),(
        "https://virtualdj.com/manuals/virtualdj/interface/browser/filelist.html",
        "https://virtualdj.com/manuals/virtualdj/interface/decks.html"),
        "Selecting a browser row is not playback. Drag a local track onto an empty deck to load it. Verify the deck title/waveform, then use that deck's Play control and verify the transport state or advancing playhead."),
    "blender":("Blender","interface navigation editor tools",("docs.blender.org",),("https://docs.blender.org/manual/en/latest/interface/index.html",),""),
    "abletonlive":("Ableton Live","session arrangement clips playback",("ableton.com",),("https://www.ableton.com/en/live-manual/12/welcome-to-live/",),""),
    "photoshop":("Adobe Photoshop","workspace layers tools",("helpx.adobe.com",),("https://helpx.adobe.com/photoshop/user-guide.html",),""),
    "davinciresolve":("DaVinci Resolve","editing timeline media playback",("blackmagicdesign.com",),("https://www.blackmagicdesign.com/products/davinciresolve/training",),""),
    "premierepro":("Adobe Premiere Pro","editing timeline tools",("helpx.adobe.com",),("https://helpx.adobe.com/premiere-pro/user-guide.html",),""),
    "finalcutpro":("Final Cut Pro","editing timeline media",("support.apple.com",),("https://support.apple.com/guide/final-cut-pro/welcome/mac",),""),
    "logicpro":("Logic Pro","interface tracks playback",("support.apple.com",),("https://support.apple.com/guide/logicpro/welcome/mac",),""),
    "textedit":("TextEdit","editing document",("support.apple.com",),("https://support.apple.com/guide/textedit/welcome/mac",),""),
    "calculator":("Calculator","calculator controls",("support.apple.com",),("https://support.apple.com/guide/calculator/welcome/mac",),""),
    "safari":("Safari","browser navigation",("support.apple.com",),("https://support.apple.com/guide/safari/welcome/mac",),""),
    "keynote":("Keynote","slides presentation",("support.apple.com",),("https://support.apple.com/guide/keynote/welcome/mac",),""),
    "microsoftword":("Microsoft Word","document editing",("support.microsoft.com",),("https://support.microsoft.com/word",),""),
    "microsoftexcel":("Microsoft Excel","spreadsheet editing",("support.microsoft.com",),("https://support.microsoft.com/excel",),""),
    "vlc":("VLC","media playback",("docs.videolan.me",),("https://docs.videolan.me/vlc-user/desktop/3.0/en/",),""),
    "obsstudio":("OBS Studio","scenes sources recording",("obsproject.com",),("https://obsproject.com/kb/",),""),
}
_CACHE={}
_LOCK=RLock()
def _norm(value):
    return re.sub(r"[^a-z0-9]","",str(value).casefold())

def entry_for(app_name):
    name=_norm(app_name)
    for key,entry in DOCS.items():
        if name==key or (name.startswith(key) and re.fullmatch(r"\d+(?:suite|standard|intro|pro|studio)?",name[len(key):])):
            return entry
    return None

def allowed_source(url,domains):
    parsed=urlsplit(url)
    host=parsed.hostname or ""
    return parsed.scheme=="https" and not parsed.username and not parsed.password and any(host==d or host.endswith("."+d) for d in domains)

def taught_guidance(bundle,message):
    """Retain explicit user-taught procedures locally; never use them as web queries."""
    from ..runtime.db import get_setting,set_setting
    key="native_app_guidance_"+hashlib.sha256(bundle.encode()).hexdigest()[:32]
    with _LOCK:
        try:
            notes=json.loads(get_setting(key,"[]"))
            if not isinstance(notes,list):notes=[]
        except (ValueError,TypeError):
            notes=[]
        if (re.search(r"\b(?:this is how you|remember how to|remember that|the way to (?:do|use)|to do this,? you (?:need to|must))\b",message or "",re.I)
                and not re.search(r"\b(?:password|secret|token|credential|private key|authentication)\b",message,re.I)):
            note=message.strip()[:1200]
            if note and note not in notes:
                notes=(notes+[note])[-5:]
                set_setting(key,json.dumps(notes))
        return json.dumps(notes)[-2000:] if notes else ""

def guidance(app_name,message,emit=None,cancelled=lambda:False):
    from ..connectors import research
    entry=entry_for(app_name)
    if not entry or cancelled():
        return ""
    name,topic,domains,urls,local=entry
    # Offline instructions are built-in, not a claim about having browsed.
    result=[{"source":"PODA built-in application notes","excerpt":local}] if local else []
    with _LOCK:
        cached=_CACHE.get(name)
        if cached and time.monotonic()-cached[0]<86400:
            return cached[1]
    if not research.permits_web(message):
        return json.dumps(result) if result else ""
    if emit: emit("status",{"message":"native_computer_access","detail":"Reading verified public "+name+" documentation before acting (no private task data sent)."})
    for url in urls:
        if cancelled(): break
        try:
            page=research.read(url,topic=topic).get("result",{})
            if not allowed_source(page.get("url",""),domains): continue
            excerpt=page.get("excerpt","").strip()
            if excerpt: result.append({"url":page["url"],"excerpt":excerpt[:1200]})
        except Exception:
            continue
    # Search only if the canonical URLs did not produce a reference. Reject
    # all unrelated publishers, including Wikipedia.
    if not any("url" in item for item in result) and not cancelled():
        try:
            found=research.search(name+" official documentation "+topic,limit=5)
            for item in found.get("result",{}).get("results",[]):
                url=item.get("url","")
                if cancelled(): break
                if not allowed_source(url,domains): continue
                try:
                    page=research.read(url,topic=topic).get("result",{})
                    if allowed_source(page.get("url",""),domains) and page.get("excerpt"):
                        result.append({"url":page["url"],"excerpt":page["excerpt"][:1200]})
                        break
                except Exception:
                    continue
        except Exception:
            pass
    value=json.dumps(result) if result else ""
    if any("url" in item for item in result):
        with _LOCK: _CACHE[name]=(time.monotonic(),value)
    elif emit:
        emit("status",{"message":"native_computer_access","detail":"No verified online manual retrieved; using local knowledge and visible controls only."})
    return value
