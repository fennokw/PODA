"""Paired speculative decoding qualification, without changing explicit settings."""
from statistics import median

def recommend(trials):
    """Only select a faster mode with matched exact outputs and three pairs."""
    control=trials.get("none",[])
    if len(control)<3 or any(not x.get("correct") or x.get("seconds",0)<=0 for x in control):
        return "none"
    baseline=median(x["seconds"] for x in control)
    eligible={"none":baseline}
    for mode in ("ngram-simple","ngram-cache"):
        rows=trials.get(mode,[])
        if len(rows)!=len(control) or any(not x.get("correct") or x.get("seconds",0)<=0 for x in rows):
            continue
        speed=median(x["seconds"] for x in rows)
        if speed<=baseline*.90:
            eligible[mode]=speed
    return min(eligible,key=eligible.get)

def identity(item,prefs,context):
    from pathlib import Path
    import hashlib,json
    from .llama_install import RELEASE
    p=Path(item["path"]); s=p.stat()
    return hashlib.sha256(json.dumps([item["id"],str(p),s.st_size,s.st_mtime_ns,RELEASE,int(context),
        *[prefs[k] for k in ("backend","gpu_layers","cache_k","cache_v","flash_attention")]]).encode()).hexdigest()

def select(item,prefs,context):
    if prefs["speculation"]!="auto":
        return prefs["speculation"]
    import json
    from .db import get_setting
    try:
        recorded=json.loads(get_setting("speculation_qualification","{}"))
        return recommend(recorded.get(identity(item,prefs,context),{}))
    except (OSError,ValueError,KeyError,TypeError,RuntimeError):
        return "none"
