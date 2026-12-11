"""Optional, explicit VirtualDJ Network Control adapter. No arbitrary scripts or network host.

The official Network Control extension is installed/enabled by the user in
VirtualDJ. PODA never installs it, changes VDJ settings, or guesses a port.
"""
from __future__ import annotations
import hashlib
import http.client
import re
import time
from pathlib import Path
from threading import RLock
from ..runtime.db import get_setting,set_setting
from ..security import keychain
from ..brain import provider_dispatch

BUNDLE="com.atomixproductions.virtualdj"
SERVICE="PODA.VirtualDJ.Local"
ACCOUNT="network-control"
_LOCK=RLock()
# Fixed verbs only. No model-provided script strings or remote URLs.
QUERIES={"get_version","get_browsed_filepath","get_browsed_song 'title'"}
for _deck in (1,2):
    QUERIES.update(f"deck {_deck} {verb}" for verb in ("loaded","play","get_loaded_song 'fullpath'","get_position"))
EXECUTES={f"deck {deck} {verb}" for deck in (1,2) for verb in ("load","play")}

def config():
    try: port=int(get_setting("virtualdj_local_port","80"))
    except ValueError: port=80
    return {"enabled":get_setting("virtualdj_local_enabled","false")=="true","port":port}

def allows_master_approval(scope,args):
    """Optional capability's exact, user-enabled local scope; handler rechecks ticket."""
    return bool(scope and scope.get("bundle")==BUNDLE and scope.get("id")==args.get("scope")
                and args.get("ticket") and config()["enabled"])

MASTER_APPROVAL_CAPABILITIES={"desktop_native_virtualdj_play":allows_master_approval}

def _http(port,token,operation,script=None):
    if not 1<=port<=65535 or operation not in {"identity","query","execute"}:
        raise ValueError("Invalid VirtualDJ loopback configuration.")
    if operation=="query" and script not in QUERIES or operation=="execute" and script not in EXECUTES:
        raise ValueError("Unsupported VirtualDJ operation.")
    if operation=="execute":
        provider_dispatch.consume_wire("virtualdj","POST","/execute",{"port":port,"script":script})
    headers={"Accept":"text/plain, text/html","Connection":"close"}
    if token: headers["Authorization"]="Bearer "+token
    connection=http.client.HTTPConnection("127.0.0.1",port,timeout=3)
    try:
        if operation=="identity":
            connection.request("GET","/",headers=headers)
        else:
            headers["Content-Type"]="text/plain; charset=utf-8"
            connection.request("POST","/"+operation,body=script.encode("utf-8"),headers=headers)
        response=connection.getresponse()
        data=response.read(32769)
        if response.status!=200 or len(data)>32768:
            raise RuntimeError("VirtualDJ local endpoint rejected the request.")
        return data.decode("utf-8",errors="strict").strip()
    finally:
        connection.close()

def _identity(port,token):
    page=_http(port,token,"identity")
    # The official extension's root links its NetworkControlPlugin docs.
    if "virtualdj.com/wiki/networkcontrolplugin" not in page.casefold() and not (
        "virtualdj" in page.casefold() and "network control" in page.casefold()):
        raise RuntimeError("The configured loopback endpoint did not identify itself as VirtualDJ Network Control.")
    version=_http(port,token,"query","get_version")
    if not re.fullmatch(r"20\d{2}(?:[.\s][\w. -]{1,40})?",version):
        raise RuntimeError("VirtualDJ version query could not be verified.")
    return version

def configure(enabled,port,token=None):
    with _LOCK:
        if not enabled:
            set_setting("virtualdj_local_enabled","false")
            keychain.keychain_delete(SERVICE,ACCOUNT)
            return config()
        old=keychain.keychain_get(SERVICE,ACCOUNT) if token is None else token
        version=_identity(port,old)
        if token is not None:
            if token: keychain.keychain_set(SERVICE,ACCOUNT,token)
            else: keychain.keychain_delete(SERVICE,ACCOUNT)
        set_setting("virtualdj_local_port",str(port))
        set_setting("virtualdj_local_enabled","true")
        return {**config(),"version":version}

def _session():
    conf=config()
    if not conf["enabled"]:
        raise PermissionError("VirtualDJ Network Control is not enabled in PODA.")
    token=keychain.keychain_get(SERVICE,ACCOUNT)
    _identity(conf["port"],token)
    return conf["port"],token

def _boolean(value):
    normalized=value.casefold()
    if normalized=="true":return True
    if normalized=="false":return False
    raise RuntimeError("VirtualDJ returned an unexpected state.")

def _track_hash(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def _selected(query):
    path=query("get_browsed_filepath")
    if not path or not Path(path).is_absolute() or not Path(path).is_file():
        raise RuntimeError("No selected local media file; select a local track in VirtualDJ.")
    return path

def _state(query,deck):
    loaded=_boolean(query(f"deck {deck} loaded"))
    playing=_boolean(query(f"deck {deck} play"))
    path=query(f"deck {deck} get_loaded_song 'fullpath'") if loaded else ""
    return loaded,playing,path

def prepare():
    with _LOCK:
        port,token=_session()
        query=lambda script:_http(port,token,"query",script)
        selected=_selected(query)
        title=query("get_browsed_song 'title'")[:160] or Path(selected).stem[:160]
        states={deck:_state(query,deck) for deck in (1,2)}
        for deck,(loaded,playing,path) in states.items():
            if playing and path==selected:
                return {"deck":deck,"track_hash":_track_hash(selected),"title":title,"already_playing":True}
        if any(playing for _,playing,_ in states.values()):
            raise RuntimeError("A deck is already playing. No competing playback was started.")
        deck=next((i for i,(loaded,_,_) in states.items() if not loaded),None)
        if deck is None:
            deck=next((i for i,(_,_,path) in states.items() if path==selected),None)
        if deck is None:
            raise RuntimeError("Both decks are occupied. No track was replaced.")
        return {"deck":deck,"track_hash":_track_hash(selected),"title":title,"already_playing":False}

def play_selected(deck,track_hash,cancelled):
    from contextlib import closing
    from ..runtime.db import connect
    from . import receipts
    with closing(connect()) as db:
        parent=provider_dispatch.require_live_handler(db,True)
        if parent["tool"]!="desktop_native_virtualdj_play" or parent["args"].get("deck")!=deck or parent["args"].get("track_hash")!=track_hash:
            raise PermissionError("VirtualDJ selection differs from the reviewed cognitive operation.")
    with _LOCK:
        port,token=_session()
        def query(script):
            if cancelled():raise RuntimeError("Computer Use stopped; inspect VirtualDJ before retrying.")
            return _http(port,token,"query",script)
        def execute(script):
            if cancelled():raise RuntimeError("Computer Use stopped; no further commands sent.")
            request={"args":parent["args"],"script":script}
            payload={"port":port,"script":script}
            with provider_dispatch.dispatch("desktop.virtualdj",str(deck),request,payload) as rid:
                with provider_dispatch.wire_effect("virtualdj","POST","/execute",payload,rid):
                    accepted=_boolean(_http(port,token,"execute",script))
                if not accepted:
                    raise RuntimeError("VirtualDJ rejected the operation; inspect state before retrying.")
                receipts.close_receipt(rid,"submitted","VirtualDJ accepted the exact command; separate state readback is required.")
        if deck not in (1,2):
            raise ValueError("Unsupported deck.")
        selected=_selected(query)
        if _track_hash(selected)!=track_hash:
            raise RuntimeError("Selected track changed after approval. No input sent.")
        states={d:_state(query,d) for d in (1,2)}
        loaded,playing,path=states[deck]
        if any(v[1] for d,v in states.items() if d!=deck) or (loaded and path!=selected):
            raise RuntimeError("Deck state changed after approval. No input sent.")
        if not loaded:
            if _selected(query)!=selected:
                raise RuntimeError("Track selection changed. No input sent.")
            execute(f"deck {deck} load")
            deadline=time.monotonic()+4
            while time.monotonic()<deadline:
                loaded,playing,path=_state(query,deck)
                if loaded and path==selected:break
                time.sleep(.2)
            if not loaded or path!=selected:
                raise RuntimeError("Loaded track could not be verified. Playback was not started.")
        if not playing:
            execute(f"deck {deck} play")
        return verify(deck,track_hash,cancelled,connection=(port,token))

def verify(deck,track_hash,cancelled,connection=None):
    with _LOCK:
        port,token=connection or _session()
        def query(script):
            if cancelled():raise RuntimeError("Computer Use stopped; inspect VirtualDJ.")
            return _http(port,token,"query",script)
        loaded,playing,path=_state(query,deck)
        if not loaded or not playing or _track_hash(path)!=track_hash:
            return {"verified":False,"deck":deck,"detail":"The selected track is not verified as playing."}
        first=query(f"deck {deck} get_position")
        time.sleep(.75)
        last=query(f"deck {deck} get_position")
        loaded2,playing2,path2=_state(query,deck)
        def position(value):
            match=re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*%?\s*",value)
            return float(match.group(1)) if match else None
        a,b=position(first),position(last)
        verified=bool(loaded2 and playing2 and path2==path and a is not None and b is not None and b>a)
        return {"verified":verified,"deck":deck,"track_hash":track_hash if verified else None,"detail":("VirtualDJ reports the exact selected track loaded, playing, and its playhead advancing." if verified else "VirtualDJ reports playback but advancing playhead could not be verified.")+" Physical audio output was not measured."}
