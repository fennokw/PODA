"""End-to-end native chat workflow with synthetic UI evidence and no real mutations."""
from __future__ import annotations
import json
from uuid import uuid4
import pytest
from poda_app import computer_use as native
from poda_app.agent import tools
from poda_app.runtime import inference

APP={"name":"VirtualDJ","bundle":"com.example.virtualdj","pid":4321}
WINDOW={"id":"cg:99","title":"VirtualDJ — Window 99","source":"window-server","width":1200,"height":600}
SHOT={"image":"c3ludGhldGlj","ocr":"Local deck Play","width":1200,"height":600,"window":"cg:99","geometry":"fixture-geometry","tiles":["fixture-tile"]*256}
PROMPT="Play a song in VirtualDJ using its local library."


def events(response):
    response.raise_for_status()
    result=[]
    for block in response.text.split("\n\n"):
        if block.startswith("event: "):
            name,data=block.split("\n",1)
            result.append((name[7:],json.loads(data[6:])))
    return result

def get_event(data,name):
    return next(value for event,value in data if event==name)

@pytest.fixture
def driver(monkeypatch):
    native.stop_all()
    from poda_app.connectors import research
    monkeypatch.setattr(research,"permits_web",lambda message, *, explicit_plugin=False:False)
    calls=[]
    monkeypatch.setattr(native,"binary",lambda:True)
    def call(payload,**kw):
        calls.append(dict(payload))
        op=payload["op"]
        if op=="apps": return {"apps":[APP]}
        if op=="installed": return {"apps":[{"name":APP["name"],"bundle":APP["bundle"]}]}
        if op=="windows": return {"windows":[WINDOW],"screen_recording":True}
        if op=="observe": return {"snapshot":"fixture-state","elements":[],"window":WINDOW["id"],"title":"","graphical":True,"frontmost":False}
        if op=="capture":
            return {**SHOT,"ocr":"Local deck playing 00:10"} if any(x["op"]=="point" for x in calls) else SHOT.copy()
        if op=="point":
            assert payload["geometry"]=="fixture-geometry"
            assert payload["patch"]=="fixture-tile"
            return {"submitted":True,"verified":False,"detail":"Click submitted; check resulting window."}
        raise AssertionError(payload)
    monkeypatch.setattr(native,"guarded",call)
    monkeypatch.setattr(native,"installed_catalog",lambda:native.guarded({"op":"installed"}))
    monkeypatch.setattr(inference,"vision_model",lambda _: "fixture-local-vision")
    def vision(messages,model,**kw):
        assert model=="fixture-local-vision"
        assert messages[-1]["images"]==[SHOT["image"]]
        assert kw["format"]=="json"
        clicked=any(x["op"]=="point" for x in calls)
        value={"action":"done","reason":"The local deck appears to be playing."} if clicked else {"action":"click","x":.5,"y":.6,"reason":"Press the visible local deck Play button"}
        return {"message":{"content":json.dumps(value)}}
    monkeypatch.setattr(inference,"chat",vision)
    yield calls
    native.stop_all()


def work(client):
    sid=str(uuid4())
    client.post("/chat/work",params={"session_id":sid}).raise_for_status()
    return sid


def test_chat_direct_native_untitled_window_no_dashboard(client,driver,monkeypatch):
    sid=work(client)
    from poda_app.chat import router as chat
    monkeypatch.setattr(chat.capability,"sync_ledger",lambda:pytest.fail("Native workflow must not invoke external connector capability checks"))
    monkeypatch.setattr(chat.retrieval,"recall",lambda *a,**k:pytest.fail("No private memory recall is needed for native UI actions"))
    first=events(client.post("/chat/stream",json={"session_id":sid,"message":PROMPT,"use_memory":True}))
    assert any(e=="status" and "PODA requests access" in v.get("detail","") for e,v in first)
    proposal=get_event(first,"proposal")
    step=proposal["steps"][0]
    assert step["tool"]=="desktop_native_connect"
    assert step["args"]["window"]=="cg:99"
    assert step["args"]["mode"]=="graphical"
    assert [c["op"] for c in driver]==["apps","windows"]
    from contextlib import closing
    from poda_app.runtime.db import connect
    with closing(connect()) as db:
        discovered=db.execute("""SELECT c.state,c.origin,c.session_id FROM brain_dispatch_contracts c
            JOIN action_receipts r ON r.id=c.receipt_id
            WHERE r.tool='desktop_native_discover' AND r.session_id=?""",(sid,)).fetchall()
        assert [tuple(row) for row in discovered]==[("dispatched","resolved",sid)]
    assert native.active_session(sid) is None
    assert client.post("/agent/proposals/"+proposal["proposal_id"]+"/approve").json()["status"]=="executed"
    assert native.active_session(sid)["window"]=="cg:99"
    assert native.active_session("different-chat") is None
    second=events(client.post("/chat/stream",json={"session_id":sid,"message":"Continue the original request.","continuation_of":proposal["proposal_id"],"resume_workflow":True}))
    point=get_event(second,"proposal")
    step=point["steps"][0]
    assert step["tool"]=="desktop_native_point"
    args=step["args"]
    assert args["gesture"]=="click" and args["x"]==.5
    assert not any(x["op"]=="point" for x in driver)
    preview=client.get("/computer-use/sessions/"+args["scope"]+"/preview/"+args["visual_id"]).json()
    assert preview["image"]==SHOT["image"]
    # A different chat and a changed coordinate must fail before native input.
    for owner, altered in [("wrong-chat",args),(sid,{**args,"x":.9})]:
        denied=tools.execute_direct("desktop_native_point",altered,approved=True,session_id=owner)
        assert not denied["result"]["ok"]
    assert not any(x["op"]=="point" for x in driver)
    history=client.get(f"/chat/session/{sid}/messages").json()
    assert history["workflows"][0]["steps"][0]["args"]["visual_id"]==args["visual_id"]
    assert SHOT["image"] not in json.dumps(history)
    accepted=client.post("/agent/proposals/"+point["proposal_id"]+"/approve").json()
    assert accepted["status"]=="executed"
    assert accepted["results"][0]["result"]["verified"] is False
    assert len([x for x in driver if x["op"]=="point"])==1
    third=events(client.post("/chat/stream",json={"session_id":sid,"message":"Continue the original request.","continuation_of":point["proposal_id"],"resume_workflow":True}))
    assert not any(e=="proposal" for e,_ in third)
    assert "Local visual observation" in get_event(third,"done")["answer"]
    assert len([x for x in driver if x["op"]=="point"])==1

def test_model_click_normalizes_inapplicable_drag_scroll_fields(client,driver,monkeypatch):
    # Real vision models can fill optional fields even for click. Normalize
    # before the proposal is reviewed; never discard approved wire differences.
    def vision(messages,model,**kw):
        return {"message":{"content":json.dumps({"action":"click","x":.5,"y":.6,
            "x2":.5,"y2":.6,"delta":1,"reason":"Press the visible Play button"})}}
    monkeypatch.setattr(inference,"chat",vision)
    sid=work(client)
    first=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":PROMPT})),"proposal")
    assert client.post("/agent/proposals/"+first["proposal_id"]+"/approve").json()["status"]=="executed"
    second=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":"Continue","continuation_of":first["proposal_id"],"resume_workflow":True})),"proposal")
    args=second["steps"][0]["args"]
    assert args["gesture"]=="click" and args.get("x2") is None and args.get("y2") is None and args["delta"]==0
    assert not any(c["op"]=="point" for c in driver)
    accepted=client.post("/agent/proposals/"+second["proposal_id"]+"/approve").json()
    assert accepted["status"]=="executed",accepted
    inputs=[c for c in driver if c["op"]=="point"]
    assert len(inputs)==1 and "x2" not in inputs[0] and "y2" not in inputs[0] and inputs[0]["delta"]==0

def test_stop_invalidates_pending_application_grant(client,driver):
    sid=work(client)
    first=events(client.post("/chat/stream",json={"session_id":sid,"message":PROMPT}))
    prop=get_event(first,"proposal")
    client.post("/computer-use/stop-all").raise_for_status()
    approved=client.post("/agent/proposals/"+prop["proposal_id"]+"/approve").json()
    assert approved["status"]=="failed"
    assert not any(x["op"]=="observe" for x in driver)

def test_stop_invalidates_reviewed_graphical_action(client,driver):
    sid=work(client)
    first=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":PROMPT})),"proposal")
    assert client.post("/agent/proposals/"+first["proposal_id"]+"/approve").json()["status"]=="executed"
    second=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":"Continue","continuation_of":first["proposal_id"],"resume_workflow":True})),"proposal")
    client.post("/computer-use/stop-all").raise_for_status()
    assert client.post("/agent/proposals/"+second["proposal_id"]+"/approve").json()["status"]=="failed"
    assert not any(x["op"]=="point" for x in driver)

def test_graphical_validation_and_intent(driver):
    # The app name is identified by an actual catalog fixture, not a hardcoded brand rule.
    assert native.intent("Play a song in VirtualDJ")
    assert not native.intent("How do I play a song in VirtualDJ?")
    assert not native._valid_point(native.Point(visual_id="test",x=.5,y=.5,gesture="drag"))
    assert native._valid_point(native.Point(visual_id="test",x=.5,y=.5,gesture="drag",x2=.8,y2=.7))
    assert not native._valid_point(native.Point(visual_id="test",x=.5,y=.5,gesture="scroll",delta=100))


def test_delegated_chat_continues_without_step_approval(client,driver):
    sid=work(client)
    first=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":PROMPT})),"proposal")
    grant=client.post("/agent/proposals/"+first["proposal_id"]+"/approve?auto_ok=true").json()
    assert grant["status"]=="executed"
    assert grant["delegation_granted"] is True
    assert native.active_session(sid)["delegated"] is True
    second=events(client.post("/chat/stream",json={"session_id":sid,"message":"Continue",
                  "continuation_of":first["proposal_id"],"resume_workflow":True}))
    assert not any(e=="proposal" for e,_ in second)
    assert any(e=="status" and "Delegated:" in v.get("detail","") for e,v in second)
    assert "Local visual observation" in get_event(second,"done")["answer"]
    points=[x for x in driver if x["op"]=="point"]
    assert len(points)==1 and points[0]["delegated"] is True
    assert native.active_session("different-chat") is None
    client.post("/computer-use/stop-all").raise_for_status()
    assert native.active_session(sid) is None


def test_delegation_requires_review_for_risky_or_ambiguous_actions(client,driver):
    sid=work(client)
    first=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":PROMPT})),"proposal")
    assert client.post("/agent/proposals/"+first["proposal_id"]+"/approve?auto_ok=true").json()["delegation_granted"]
    # Generate a preview only, without running the delegated loop.
    from poda_app.agent import native_workflow
    planned=native_workflow.plan(PROMPT,sid,"PODA Native",previous_steps=first["steps"])
    step=planned["steps"][0]
    assert step["tool"]=="desktop_native_point"
    assert native.delegation_allowed(sid,step,PROMPT)
    assert not native.delegation_allowed("different-chat",step,PROMPT)
    assert not native.delegation_allowed(sid,step,"Move a file")
    assert not native.delegation_allowed(sid,{**step,"args":{**step["args"],"reason":"Delete a file"}},PROMPT)
    assert not native.delegation_allowed(sid,{**step,"args":{**step["args"],"gesture":"drag"}},PROMPT)
    client.post("/computer-use/stop-all").raise_for_status()
    assert not native.delegation_allowed(sid,step,PROMPT)
    assert not any(x["op"]=="point" for x in driver)


def test_closed_application_requires_launch_then_window_approval(client,driver,monkeypatch):
    original=native.guarded
    launched=False
    def call(payload,**kw):
        nonlocal launched
        if payload["op"]=="apps" and not launched:
            driver.append(dict(payload))
            return {"apps":[]}
        if payload["op"]=="launch":
            assert payload["bundle"]==APP["bundle"]
            driver.append(dict(payload))
            launched=True
            return {"bundle":APP["bundle"],"pid":APP["pid"],"submitted":True,"verified":True,"detail":"Process running."}
        return original(payload,**kw)
    monkeypatch.setattr(native,"guarded",call)
    sid=work(client)
    first=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":PROMPT})),"proposal")
    assert first["steps"][0]["tool"]=="desktop_native_launch"
    assert not launched and not any(x["op"]=="observe" for x in driver)
    assert client.post("/agent/proposals/"+first["proposal_id"]+"/approve").json()["status"]=="executed"
    assert launched and not any(x["op"]=="observe" for x in driver)
    second=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":"Continue",
                  "continuation_of":first["proposal_id"],"resume_workflow":True})),"proposal")
    assert second["steps"][0]["tool"]=="desktop_native_connect"
    assert second["steps"][0]["args"]["pid"]==APP["pid"]
    assert not any(x["op"]=="observe" for x in driver)

def test_permission_reset_is_limited_to_poda_computer_use(client,driver,monkeypatch):
    from types import SimpleNamespace
    calls=[]
    def reset(args,**kw):
        calls.append(args)
        return SimpleNamespace(returncode=0,stdout="reset",stderr="")
    monkeypatch.setattr(native.subprocess,"run",reset)
    response=client.post("/computer-use/permissions/reset")
    response.raise_for_status()
    assert response.json()["restart_required"]
    assert len(calls)==6
    assert {tuple(a) for a in calls}=={
        ("/usr/bin/tccutil","reset",service,bundle)
        for service in ("Accessibility","PostEvent","ScreenCapture")
        for bundle in ("com.fennokw.poda","com.fennokw.poda.native")}


def test_stalled_background_click_recovers_without_blind_repetition(client,driver,monkeypatch):
    from poda_app.agent import native_workflow
    original=native.guarded
    def unchanged(payload,**kw):
        if payload["op"]=="capture":
            driver.append(dict(payload))
            return SHOT.copy()
        return original(payload,**kw)
    monkeypatch.setattr(native,"guarded",unchanged)
    monkeypatch.setattr(native_workflow,"_public_help",lambda *a,**k:"")
    monkeypatch.setattr(inference,"chat",lambda *a,**k:{"message":{"content":json.dumps(
        {"action":"click","x":.5,"y":.6,"reason":"Press the visible local deck Play button"})}})
    sid=work(client)
    first=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":PROMPT+" Allow foreground control if needed."})),"proposal")
    assert client.post("/agent/proposals/"+first["proposal_id"]+"/approve?auto_ok=true").json()["delegation_granted"]
    second=events(client.post("/chat/stream",json={"session_id":sid,"message":"Continue",
                  "continuation_of":first["proposal_id"],"resume_workflow":True}))
    checkpoint=get_event(second,"proposal")
    assert checkpoint["steps"][0]["foreground_required"] is True
    assert any(e=="status" and "No observable interface change" in v.get("detail","") for e,v in second)
    assert len([x for x in driver if x["op"]=="point"])==1
    denied=client.post("/agent/proposals/"+checkpoint["proposal_id"]+"/approve")
    assert denied.status_code==409
    assert len([x for x in driver if x["op"]=="point"])==1
    allowed=client.post("/agent/proposals/"+checkpoint["proposal_id"]+"/approve?foreground=true").json()
    assert allowed["status"]=="executed"
    assert [x for x in driver if x["op"]=="point"][-1]["foreground"] is True

def test_frame_delta_distinguishes_observed_change():
    before={"geometry":"g","tiles":["a"]*256,"ocr":"folder"}
    assert not native._progress_changed(native._frame_delta(before,before))
    assert native._progress_changed(native._frame_delta(before,{**before,"ocr":"folder song"}))
    assert native._progress_changed(native._frame_delta(before,{**before,"tiles":["b"]*2+["a"]*254}))


def test_stalled_click_recovers_with_different_visible_action(client,driver,monkeypatch):
    original=native.guarded
    def capture_state(payload,**kw):
        if payload["op"]=="capture":
            driver.append(dict(payload))
            count=sum(x["op"]=="point" for x in driver)
            return {**SHOT,"ocr":"Track loaded and playing 00:10"} if count>=2 else SHOT.copy()
        return original(payload,**kw)
    monkeypatch.setattr(native,"guarded",capture_state)
    def vision(messages,*a,**k):
        count=sum(x["op"]=="point" for x in driver)
        context=messages[-1]["content"]
        if count>=2:
            value={"action":"done","reason":"Track loaded and playing 00:10 is visible."}
        elif "RECOVERY:" in context:
            value={"action":"click","x":.7,"y":.6,"reason":"Select the visible alternate Play control"}
        else:
            value={"action":"click","x":.5,"y":.6,"reason":"Press the visible local deck Play button"}
        return {"message":{"content":json.dumps(value)}}
    monkeypatch.setattr(inference,"chat",vision)
    sid=work(client)
    first=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":PROMPT})),"proposal")
    assert client.post("/agent/proposals/"+first["proposal_id"]+"/approve?auto_ok=true").json()["delegation_granted"]
    second=events(client.post("/chat/stream",json={"session_id":sid,"message":"Continue",
                  "continuation_of":first["proposal_id"],"resume_workflow":True}))
    assert not any(e=="proposal" for e,_ in second)
    assert "Local visual observation" in get_event(second,"done")["answer"]
    assert [x["x"] for x in driver if x["op"]=="point"]==[.5,.7]


def test_native_public_recovery_search_never_sends_private_task(monkeypatch):
    from poda_app.agent import native_workflow,app_knowledge
    from poda_app.connectors import research
    app_knowledge._CACHE.clear()
    queries=[]
    reads=[]
    monkeypatch.setattr(research,"permits_web",lambda message, *, explicit_plugin=False:True)
    def search(query,limit):
        queries.append(query)
        return {"result":{"results":[{"url":"https://en.wikipedia.org/wiki/Logic_Pro"},{"url":"https://virtualdj.com/manuals/virtualdj/test.html"}]}}
    def read(url,topic):
        reads.append((url,topic))
        if url.endswith("test.html"):
            return {"result":{"url":url,"excerpt":"Public playback help"}}
        raise RuntimeError("Fixture official manual unavailable")
    monkeypatch.setattr(research,"search",search)
    monkeypatch.setattr(research,"read",read)
    private="Find a song in "+"/".join(["","Users","private-person","private-folder"])
    assert "Public playback help" in native_workflow._public_help("VirtualDJ",private)
    assert queries==["VirtualDJ official documentation load deck play file browser"]
    assert all("virtualdj.com" in url and "private-person" not in topic for url,topic in reads)
    assert native_workflow._public_help("Confidential internal application",private)==""
    assert len(queries)==1
    app_knowledge._CACHE.clear()


def test_explicit_command_launcher_then_window_authorization(client,driver,monkeypatch,tmp_path):
    from poda_app.agent import grants
    from types import SimpleNamespace
    script=tmp_path/"Start-Mac.command"
    script.write_text("#!/bin/bash\nexit 0\n")
    script.chmod(0o700)
    monkeypatch.setattr(grants,"resolve",lambda path,need:(script,{}))
    calls=[]
    monkeypatch.setattr(native.subprocess,"run",lambda args,**kw:(calls.append(args) or SimpleNamespace(returncode=0,stderr="")))
    sid=work(client)
    prompt="Open VirtualDJ using "+str(script)+" and play a song"
    first=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":prompt})),"proposal")
    assert first["steps"][0]["tool"]=="desktop_native_launch_script"
    assert calls==[]
    approval=client.post("/agent/proposals/"+first["proposal_id"]+"/approve").json()
    assert approval["status"]=="executed"
    assert calls==[["/usr/bin/open","-g","-a","Terminal",str(script)]]
    second=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":"Continue","continuation_of":first["proposal_id"],"resume_workflow":True})),"proposal")
    assert second["steps"][0]["tool"]=="desktop_native_connect"
    assert not any(x["op"]=="observe" for x in driver)


def test_broad_access_is_not_blanket_auto_approval(tmp_path,monkeypatch):
    from poda_app.agent import grants
    settings={}
    monkeypatch.setattr(grants,"get_setting",lambda key,default=None:settings.get(key,default))
    monkeypatch.setattr(grants,"set_setting",lambda key,value:settings.__setitem__(key,value))
    grants.set_broad_access(True)
    (tmp_path/"a.txt").write_text("test")
    args={"src":str(tmp_path/"a.txt"),"dst":str(tmp_path/"b.txt")}
    assert grants.routine_local_action("fs_write",{"path":str(tmp_path/"new.txt")})
    assert not grants.routine_local_action("fs_write",{"path":str(tmp_path/"new.txt"),"overwrite":True})
    assert not grants.routine_local_action("run_python",{"cwd":str(tmp_path)})
    assert not grants.routine_local_action("mail_send",{})
    assert not grants.remembered_approval("chat-one","fs_move",args)
    assert grants.remember_approval("chat-one","fs_move",args,"chat")
    assert grants.remembered_approval("chat-one","fs_move",args)
    assert not grants.remembered_approval("chat-two","fs_move",args)
    assert not grants.remembered_approval("chat-one","fs_move",{**args,"dst":str(tmp_path/"other"/"b.txt")})
    assert not grants.remembered_approval("chat-one","fs_trash",{"path":args["src"]})
    grants.set_broad_access(False)
    grants.set_broad_access(True)
    assert not grants.remembered_approval("chat-one","fs_move",args)


@pytest.mark.parametrize("prefix",["Open up VJ Studio in ","Open VJ Studio using ","Please launch VJ Studio via ","Start VJ Studio from "])
def test_literal_launcher_routing_variants(prefix,tmp_path):
    path=str(tmp_path/"VJ Studio"/"Start-Mac.command")
    prompt=prefix+path+" and click into the rehearsal venue"
    assert native.launcher_request(prompt)==path
    assert native.launcher_app_name(prompt)=="VJ Studio"
    assert native.intent(prompt)
    assert native.launcher_request("Explain how to open "+path) is None
    assert native.launcher_request("Open https://example.org/Start-Mac.command") is None


def test_closed_virtual_dj_spaced_name_matches_installed_bundle(client,driver,monkeypatch):
    original=native.guarded
    launched=False
    def call(payload,**kw):
        nonlocal launched
        if payload["op"]=="apps" and not launched:
            return {"apps":[]}
        if payload["op"]=="launch":
            assert payload["bundle"]==APP["bundle"]
            launched=True
            return {"bundle":APP["bundle"],"pid":APP["pid"],"submitted":True,"verified":True,"detail":"Application process running."}
        return original(payload,**kw)
    monkeypatch.setattr(native,"guarded",call)
    sid=work(client)
    first=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":"Open up Virtual DJ and play a song for me"})),"proposal")
    assert first["steps"][0]["tool"]=="desktop_native_launch"
    assert not launched
    assert client.post("/agent/proposals/"+first["proposal_id"]+"/approve").json()["status"]=="executed"
    assert launched


def test_custom_electron_launcher_resolves_window_by_title(client,driver,monkeypatch,tmp_path):
    from poda_app.agent import grants
    from types import SimpleNamespace
    launcher=tmp_path/"VJ Studio"/"Start-Mac.command"
    launcher.parent.mkdir()
    launcher.write_text("#!/bin/bash\nexit 0\n")
    launcher.chmod(0o700)
    monkeypatch.setattr(grants,"resolve",lambda path,need:(__import__("pathlib").Path(path).resolve(),{}))
    calls=[]
    monkeypatch.setattr(native.subprocess,"run",lambda args,**kw:(calls.append(args) or SimpleNamespace(returncode=0,stderr="")))
    electron={"name":"Electron","bundle":"com.github.Electron","pid":8765}
    venue={**WINDOW,"title":"VJ Studio"}
    original=native.guarded
    def call(payload,**kw):
        if payload["op"]=="apps": return {"apps":[electron]}
        if payload["op"]=="find_window":
            assert payload["label"]=="VJ Studio"
            assert payload["project_root"]==str(launcher.parent.resolve())
            return {"apps":[{**electron,"matched_window":venue}]}
        if payload["op"]=="windows":
            assert payload["bundle"]==electron["bundle"]
            return {"windows":[venue],"screen_recording":True}
        return original(payload,**kw)
    monkeypatch.setattr(native,"guarded",call)
    sid=work(client)
    prompt="Open up VJ Studio in "+str(launcher)+" and click into the rehearsal venue"
    first=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":prompt})),"proposal")
    assert first["steps"][0]["tool"]=="desktop_native_launch_script"
    assert not calls
    assert client.post("/agent/proposals/"+first["proposal_id"]+"/approve").json()["status"]=="executed"
    assert calls==[["/usr/bin/open","-g","-a","Terminal",str(launcher)]]
    second=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":"Continue","continuation_of":first["proposal_id"],"resume_workflow":True})),"proposal")
    assert second["steps"][0]["tool"]=="desktop_native_connect"
    assert second["steps"][0]["args"]["bundle"]==electron["bundle"]
    assert second["steps"][0]["args"]["pid"]==electron["pid"]
    assert not any(x["op"]=="observe" for x in driver)


def test_occlusion_preflight_preserves_scope_and_requests_foreground(client,driver,monkeypatch):
    from fastapi import HTTPException
    original=native.guarded
    attempted=[]
    def call(payload,**kw):
        if payload["op"]=="point":
            attempted.append(payload)
            if not payload.get("foreground"):
                raise HTTPException(409,"NO_INPUT_RETRY:occluded: Target is covered. No input sent.")
        return original(payload,**kw)
    monkeypatch.setattr(native,"guarded",call)
    sid=work(client)
    first=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":PROMPT+" Allow foreground control if needed."})),"proposal")
    assert client.post("/agent/proposals/"+first["proposal_id"]+"/approve?auto_ok=true").json()["delegation_granted"]
    second=events(client.post("/chat/stream",json={"session_id":sid,"message":"Continue","continuation_of":first["proposal_id"],"resume_workflow":True}))
    checkpoint=get_event(second,"proposal")
    assert checkpoint["steps"][0]["foreground_required"]
    assert len(attempted)==1
    assert not any(x["op"]=="point" for x in driver)
    assert native.active_session(sid)["delegated"]
    assert client.post("/agent/proposals/"+checkpoint["proposal_id"]+"/approve").status_code==409
    assert len(attempted)==1
    accepted=client.post("/agent/proposals/"+checkpoint["proposal_id"]+"/approve?foreground=true").json()
    assert accepted["status"]=="executed"
    assert len(attempted)==2 and attempted[-1]["foreground"]


def test_uncertain_input_error_is_not_recoverable(client,driver,monkeypatch):
    from fastapi import HTTPException
    original=native.guarded
    attempted=[]
    def call(payload,**kw):
        if payload["op"]=="point":
            attempted.append(payload)
            raise HTTPException(409,"First click sent; second click cancelled.")
        return original(payload,**kw)
    monkeypatch.setattr(native,"guarded",call)
    sid=work(client)
    first=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":PROMPT})),"proposal")
    assert client.post("/agent/proposals/"+first["proposal_id"]+"/approve?auto_ok=true").json()["delegation_granted"]
    second=events(client.post("/chat/stream",json={"session_id":sid,"message":"Continue","continuation_of":first["proposal_id"],"resume_workflow":True}))
    assert not any(e=="proposal" for e,_ in second)
    assert len(attempted)==1 and native.active_session(sid) is None
    assert "not verified" in get_event(second,"done")["answer"]


def test_named_project_launcher_discovers_real_file_not_source_fixture(client,driver,monkeypatch,tmp_path):
    from poda_app.agent import grants
    root=tmp_path/"Desktop"
    project=root/"VJ-Studio-main"
    project.mkdir(parents=True)
    launcher=project/"Start-Mac.command"
    launcher.write_text("#!/bin/bash\nexit 0\n")
    launcher.chmod(0o700)
    installer=project/"Install-Mac.command"
    installer.write_text("#!/bin/bash\nexit 0\n")
    installer.chmod(0o700)
    unrelated=root/"PODA-main"/"tests"
    unrelated.mkdir(parents=True)
    (unrelated/"example.py").write_text("example = 'VJ Studio/Start-Mac.command'")
    monkeypatch.setattr(grants,"list_grants",lambda:[{"root_path":str(root),"allow_execute":True,"target_kind":"directory"}])
    monkeypatch.setattr(grants,"broad_access_enabled",lambda:False)
    monkeypatch.setattr(grants,"resolve",lambda path,need:(__import__("pathlib").Path(path).resolve(),{}))
    assert [x["path"] for x in native.discover_project_launchers("VJ Studio")]==[str(launcher)]
    sid=work(client)
    prompt="Open up VJ Studio using the command file in the folder for VJ Studio and then navigate to the Delts Lighting Venue and click into it and describe to me what you see."
    first=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":prompt})),"proposal")
    assert first["steps"][0]["tool"]=="desktop_native_launch_script"
    assert first["steps"][0]["args"]["path"]==str(launcher)


def test_repeated_stale_preflight_escalates_instead_of_third_background_retry(client,driver,monkeypatch):
    from fastapi import HTTPException
    original=native.guarded
    attempted=[]
    def call(payload,**kw):
        if payload["op"]=="point":
            attempted.append(payload)
            if not payload.get("foreground"):
                raise HTTPException(409,"NO_INPUT_RETRY:stale: Control fingerprint changed. No input sent.")
        return original(payload,**kw)
    monkeypatch.setattr(native,"guarded",call)
    sid=work(client)
    first=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":PROMPT+" Allow foreground control if needed."})),"proposal")
    assert client.post("/agent/proposals/"+first["proposal_id"]+"/approve?auto_ok=true").json()["delegation_granted"]
    second=events(client.post("/chat/stream",json={"session_id":sid,"message":"Continue","continuation_of":first["proposal_id"],"resume_workflow":True}))
    checkpoint=get_event(second,"proposal")
    assert checkpoint["steps"][0]["foreground_required"]
    assert len(attempted)==2
    assert any(e=="status" and "Control fingerprint changed" in v.get("detail","") for e,v in second)
    assert client.post("/agent/proposals/"+checkpoint["proposal_id"]+"/approve?foreground=true").json()["status"]=="executed"
    assert attempted[-1]["foreground"] is True


def test_graphical_http_route_uses_action_handler():
    from poda_app import computer_use
    matching=[route for route in computer_use.router.routes if route.path=="/computer-use/sessions/{key}/point"]
    assert len(matching)==1 and matching[0].endpoint is computer_use.graphical_action


def test_foreground_is_one_action_only_and_capture_never_activates(client,driver,monkeypatch):
    from fastapi import HTTPException
    original=native.guarded
    attempted=[]
    detail="NO_INPUT_RETRY:occluded: target=99, covering=Example pid=555 window=12 layer=0, point=40,70. No input sent."
    def call(payload,**kw):
        if payload["op"]=="point":
            attempted.append(dict(payload))
            raise HTTPException(409,detail)
        if payload["op"]=="capture":
            assert not payload.get("prepare_foreground")
        return original(payload,**kw)
    monkeypatch.setattr(native,"guarded",call)
    sid=work(client)
    first=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":PROMPT+" Allow foreground control if needed.","record_diagnostics":True})),"proposal")
    # Connection cannot grant permanent foreground permission.
    assert client.post("/agent/proposals/"+first["proposal_id"]+"/approve?foreground=true").status_code==409
    assert client.post("/agent/proposals/"+first["proposal_id"]+"/approve?auto_ok=true").json()["delegation_granted"]
    second=events(client.post("/chat/stream",json={"session_id":sid,"message":"Continue","continuation_of":first["proposal_id"],"resume_workflow":True,"record_diagnostics":True}))
    checkpoint=get_event(second,"proposal")
    assert checkpoint["steps"][0]["foreground_required"]
    assert len(attempted)==1 and not attempted[0]["foreground"]
    assert client.post("/agent/proposals/"+checkpoint["proposal_id"]+"/approve?foreground=true").json()["status"]=="failed"
    assert len(attempted)==2 and attempted[1]["foreground"]
    assert native.FOREGROUND_SCOPE.get() is None
    third=events(client.post("/chat/stream",json={"session_id":sid,"message":"Continue","continuation_of":checkpoint["proposal_id"],"resume_workflow":True,"record_diagnostics":True}))
    assert len(attempted)==2
    assert "covering=Example" in get_event(third,"done")["answer"]
    report=client.get("/chat/session/"+sid+"/diagnostics").json()
    assert report["schema"]=="poda.chat.diagnostic.v1"
    assert len(report["recorded_runs"])==3
    assert any(r["tool"]=="desktop_native_point" and "covering=Example" in r["error"] for r in report["receipts"])
    assert all("session_id" not in r or r["session_id"]==sid for r in report["receipts"])


def test_explicit_background_followup_cannot_inherit_foreground(client,driver,monkeypatch):
    sid=work(client)
    first=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":PROMPT})),"proposal")
    assert client.post("/agent/proposals/"+first["proposal_id"]+"/approve").json()["status"]=="executed"
    # Simulate a legacy session that previously enabled foreground capture.
    native.active_session(sid)["foreground"]=True
    response=events(client.post("/chat/stream",json={"session_id":sid,"message":"Do this in the background. Just play a song on it in the background"}))
    checkpoint=get_event(response,"proposal")
    assert native.active_session(sid)["background_only"]
    assert all(not x.get("prepare_foreground") for x in driver if x["op"]=="capture")
    assert client.post("/agent/proposals/"+checkpoint["proposal_id"]+"/approve?foreground=true").status_code==409
    assert client.post("/agent/proposals/"+checkpoint["proposal_id"]+"/approve").json()["status"]=="executed"
    point=next(x for x in driver if x["op"]=="point")
    assert point["delegated"] and not point["foreground"]


def test_background_only_blocks_foreground_fallback_after_occlusion(client,driver,monkeypatch):
    from fastapi import HTTPException
    original=native.guarded
    attempted=[]
    def call(payload,**kw):
        if payload["op"]=="point":
            attempted.append(dict(payload))
            assert not payload["foreground"]
            raise HTTPException(409,"NO_INPUT_RETRY:occluded: Target has no onscreen surface. No input sent.")
        return original(payload,**kw)
    monkeypatch.setattr(native,"guarded",call)
    sid=work(client)
    first=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":PROMPT+" Do this in the background."})),"proposal")
    assert client.post("/agent/proposals/"+first["proposal_id"]+"/approve?auto_ok=true").json()["delegation_granted"]
    response=events(client.post("/chat/stream",json={"session_id":sid,"message":"Continue","continuation_of":first["proposal_id"],"resume_workflow":True}))
    assert len(attempted)==1 and not any(e=="proposal" for e,_ in response)
    assert "Background-only" in get_event(response,"done")["answer"]


def test_chat_diagnostics_ordinary_chat_redaction_and_clear(client):
    from poda_app.chat.diagnostics import Recording
    from poda_app.memory import store
    from poda_app.agent import receipts
    sid=str(uuid4())
    other=str(uuid4())
    store.save_message("user","Diagnostic ordinary chat example",session_id=sid,provenance="ordinary-chat",defer_memory=True)
    store.save_message("user","Other chat",session_id=other,provenance="ordinary-chat",defer_memory=True)
    rid=receipts.open_receipt("example_tool",None,{"password":"not-a-real-secret","path":"~/example"},session_id=sid)
    receipts.close_receipt(rid,"failed","not executed",error="example failure")
    rec=Recording(True,sid,"fixture-trace","Diagnostic example")
    rec.record("thought",{"token":"Visible local model thought text"})
    rec.record("proposal",{"steps":[{"args":{"ticket":"private-ticket","password":"private-password"}}]})
    rec.save()
    report=client.post("/chat/session/"+sid+"/diagnostics",json={"visible_transcript":[{"role":"user","content":"Current visible chat"}]}).json()
    assert report["messages"][0]["content"]=="Diagnostic ordinary chat example"
    assert report["receipts"][0]["args"]["password"]=="[REDACTED]"
    assert report["visible_transcript"][0]["content"]=="Current visible chat"
    assert report["recorded_runs"][0]["payload"]["events"][0]["data"]["text"]=="Visible local model thought text"
    assert "private-ticket" not in json.dumps(report)
    assert "Other chat" not in json.dumps(report)
    assert client.delete("/chat/session/"+sid+"/diagnostics").json()["cleared"]
    assert client.get("/chat/session/"+sid+"/diagnostics").json()["recorded_runs"]==[]


def test_independent_background_chat_grants_do_not_revoke_each_other(driver):
    a,b=str(uuid4()),str(uuid4())
    one=native.SessionRequest(bundle=APP["bundle"],pid=APP["pid"],window="cg:99",mode="graphical",objective="Play a song")
    two=native.SessionRequest(bundle="com.example.editor",pid=5432,window="cg:100",mode="graphical",objective="Inspect the document")
    first=native._start(one,a,replace=True)["session"]
    assert native.enable_delegation(a,first["id"])
    second=native._start(two,b,replace=True)["session"]
    assert native.active_session(a)["id"]==first["id"]
    assert native.active_session(a)["delegated"]
    assert native.active_session(b)["id"]==second["id"]
    # Same process cannot be independently mutated by different chats.
    from fastapi import HTTPException
    with pytest.raises(HTTPException):
        native._start(one,b,replace=True)
    assert native.active_session(b)["id"]==second["id"]
    native.stop_all()
    assert native.active_session(a) is None and native.active_session(b) is None


def test_failed_connect_recommends_fresh_authorization(client,driver,monkeypatch):
    from fastapi import HTTPException
    original=native.guarded
    def call(payload,**kw):
        if payload["op"]=="observe" and payload.get("request_permissions"):
            raise HTTPException(409,"Selected graphical window identity no longer exists for the approved process. No input sent; rediscover the window.")
        return original(payload,**kw)
    monkeypatch.setattr(native,"guarded",call)
    sid=work(client)
    first=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":PROMPT})),"proposal")
    accepted=client.post("/agent/proposals/"+first["proposal_id"]+"/approve").json()
    assert accepted["status"]=="failed" and accepted["recoverable_preflight"]
    second=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":"Continue","continuation_of":first["proposal_id"],"resume_workflow":True})),"proposal")
    assert second["steps"][0]["tool"]=="desktop_native_connect"
    assert native.active_session(sid) is None
    assert not any(x["op"]=="point" for x in driver)

def test_master_approval_drives_native_task_and_resets(client,driver):
    from poda_app.agent import approval_policy
    assert not client.get("/agent/master-approval").json()["enabled"]
    assert client.put("/agent/master-approval",json={"enabled":True}).json()["enabled"]
    sid=work(client)
    response=events(client.post("/chat/stream",json={"session_id":sid,"message":PROMPT}))
    assert not any(e=="proposal" for e,_ in response)
    assert any(x["op"]=="point" and not x["foreground"] for x in driver)
    assert "playing" in get_event(response,"done")["answer"]
    assert client.put("/agent/master-approval",json={"enabled":False}).json()["enabled"] is False
    assert not approval_policy.state()["enabled"]


def test_background_default_does_not_offer_foreground_after_no_effect(client,driver,monkeypatch):
    from poda_app.agent import native_workflow
    original=native.guarded
    def unchanged(payload,**kw):
        if payload["op"]=="capture":
            driver.append(dict(payload))
            return SHOT.copy()
        return original(payload,**kw)
    monkeypatch.setattr(native,"guarded",unchanged)
    monkeypatch.setattr(inference,"chat",lambda *a,**k:{"message":{"content":json.dumps(
        {"action":"click","x":.5,"y":.6,"reason":"Press the visible local deck Play button"})}})
    sid=work(client)
    first=get_event(events(client.post("/chat/stream",json={"session_id":sid,"message":PROMPT})),"proposal")
    client.post("/agent/proposals/"+first["proposal_id"]+"/approve?auto_ok=true").raise_for_status()
    response=events(client.post("/chat/stream",json={"session_id":sid,"message":"Continue","continuation_of":first["proposal_id"],"resume_workflow":True}))
    assert not any(e=="proposal" for e,_ in response)
    assert len([p for p in driver if p["op"]=="point"])==1
    assert "without taking foreground control" in get_event(response,"done")["answer"]


def test_native_explanation_question_does_not_dispatch():
    assert not native.intent('Why were you not able to finish the function and why did you need foreground access so often? Do you not have an independent ability to "click through" my device without taking control of my actual mouse and keyboard for a bit?', "chat")


def test_drag_endpoints_and_scoped_keyboard_validation():
    from poda_app.agent.native_workflow import _same_control
    a={"gesture":"drag","x":.3,"y":.7,"x2":.4,"y2":.3}
    assert _same_control(a,dict(a))
    assert not _same_control(a,{**a,"x2":.7})
    assert native._valid_point(native.Point(visual_id="v",x=.5,y=.5,gesture="key",key="space"))
    assert not native._valid_point(native.Point(visual_id="v",x=.5,y=.5,gesture="key",key="cmd+q"))
    assert native._valid_point(native.Point(visual_id="v",x=.5,y=.5,gesture="type",text="local text"))

def test_master_policy_does_not_approve_protected_operations():
    from poda_app.agent import approval_policy
    approval_policy.set_enabled(True)
    try:
        def proposed(tool,**extra):
            return {"status":"pending","session_id":"interactive","plan":{"steps":[{"tool":tool,**extra}]}}
        assert approval_policy.permits(proposed("fs_edit"))
        for tool in ("fs_trash","fs_move","run_python","github_publish_patch"):
            assert not approval_policy.permits(proposed(tool))
        assert not approval_policy.permits(proposed("fs_edit",foreground_required=True))
        p=proposed("fs_edit")
        p["session_id"]="daily-1"
        assert not approval_policy.permits(p)
    finally:
        approval_policy.set_enabled(False)


def test_virtualdj_adapter_validates_selected_track_and_real_progress(client,driver,tmp_path,monkeypatch):
    from poda_app.agent import virtualdj_local as vdj
    song=tmp_path/"synthetic.wav"
    song.write_bytes(b"fixture")
    selected=str(song)
    states={1:[False,False,""],2:[False,False,""]}
    position=[0]
    executed=[]
    monkeypatch.setattr(vdj,"_session",lambda:(8765,None))
    monkeypatch.setattr(vdj,"config",lambda:{"enabled":True,"port":8765})
    monkeypatch.setattr(vdj.time,"sleep",lambda _:None)
    def request(port,token,operation,script=None):
        assert port==8765 and token is None
        if operation=="query":
            if script=="get_browsed_filepath": return selected
            if script=="get_browsed_song 'title'": return "Synthetic fixture"
            _,d,verb=script.split(" ",2)
            state=states[int(d)]
            if verb=="loaded": return str(state[0]).lower()
            if verb=="play": return str(state[1]).lower()
            if verb=="get_loaded_song 'fullpath'": return state[2]
            if verb=="get_position":
                position[0]+=1
                return str(position[0])+"%"
        if operation=="execute":
            from poda_app.brain.provider_dispatch import consume_wire
            consume_wire("virtualdj","POST","/execute",{"port":port,"script":script})
            assert script in vdj.EXECUTES
            executed.append(script)
            _,d,verb=script.split(" ",2)
            state=states[int(d)]
            if verb=="load": state[:]=[True,False,selected]
            elif verb=="play": state[1]=True
            return "true"
        raise AssertionError((operation,script))
    monkeypatch.setattr(vdj,"_http",request)
    target=vdj.prepare()
    assert target["deck"]==1
    with pytest.raises(PermissionError):
        vdj.play_selected(1,"wrong-hash",lambda:False)
    sid=work(client)
    session=native._start(native.SessionRequest(bundle=vdj.BUNDLE,pid=APP["pid"],window=WINDOW["id"],mode="graphical"),sid)["session"]["id"]
    def play(track_hash):
        args={"scope":session,"deck":1,"track_hash":track_hash}
        args["ticket"]=native.issue_ticket(sid,"virtualdj_play",args)
        return tools.execute_direct("desktop_native_virtualdj_play",args,approved=True,session_id=sid)
    wrong=play("wrong-hash")
    assert not wrong["result"]["ok"] and "Selected track changed" in wrong["result"]["error"]
    assert not executed
    checked=play(target["track_hash"])
    assert checked["receipt"]["outcome"]=="succeeded", checked
    assert checked["result"]["result"]["verified"]
    assert executed==["deck 1 load","deck 1 play"]
    assert vdj.prepare()["already_playing"]


def test_virtualdj_adapter_rejects_unknown_server(monkeypatch):
    from poda_app.agent import virtualdj_local as vdj
    monkeypatch.setattr(vdj,"_http",lambda *a,**k:"Unrelated localhost HTTP server")
    with pytest.raises(RuntimeError,match="did not identify"):
        vdj._identity(80,None)


def test_master_explicit_launcher_runs_without_manual_checkpoint(client,driver,monkeypatch,tmp_path):
    from poda_app.agent import grants
    from types import SimpleNamespace
    script=tmp_path/"Start-Mac.command"
    script.write_text("#!/bin/bash\nexit 0\n")
    script.chmod(0o700)
    monkeypatch.setattr(grants,"resolve",lambda path,need:(script,{}))
    launches=[]
    monkeypatch.setattr(native.subprocess,"run",lambda args,**kw:(launches.append(args) or SimpleNamespace(returncode=0,stderr="")))
    sid=work(client)
    client.put("/agent/master-approval",json={"enabled":True}).raise_for_status()
    response=events(client.post("/chat/stream",json={"session_id":sid,"message":"Open VirtualDJ using "+str(script)+" and play a song"}))
    assert launches==[["/usr/bin/open","-g","-a","Terminal",str(script)]]
    assert not any(e=="proposal" for e,_ in response)
    assert any(x["op"]=="point" for x in driver)
    assert "playing" in get_event(response,"done")["answer"]


def test_master_ax_stale_preflight_recovers_and_reports_visible_count(client,driver,monkeypatch):
    from fastapi import HTTPException
    from poda_app.runtime import models
    electron={"name":"VJ Studio","bundle":"com.github.Electron","pid":8765}
    venue={**WINDOW,"title":"VJ Studio"}
    button={"id":"0.1","title":"Lighting setup","description":"","role":"AXButton","enabled":True,"writable":False,"actions":["AXPress"],"value":""}
    count={"id":"0.2","title":"Delts Lighting Venue: 7 fixtures","description":"","role":"AXStaticText","enabled":True,"writable":False,"actions":[],"value":""}
    actions=[]
    original=native.guarded
    def call(payload,**kw):
        op=payload["op"]
        if op=="apps":return {"apps":[electron]}
        if op=="windows":return {"windows":[venue],"screen_recording":True}
        if op=="observe":
            return {"snapshot":"updated" if "point" in actions else "old","elements":[count] if "point" in actions else [button],"window":venue["id"],"title":venue["title"],"graphical":True,"frontmost":False}
        if op=="action":
            actions.append("action")
            raise HTTPException(409,"Interface changed or element unavailable. Observe again.")
        if op=="point":
            actions.append("point")
            return {"submitted":True,"verified":False,"detail":"Submitted"}
        return original(payload,**kw)
    monkeypatch.setattr(native,"guarded",call)
    monkeypatch.setattr(models,"resolve",lambda *a,**k:{"model":"fixture-local-vision"})
    def infer(messages,model,**kw):
        if "images" in messages[-1]:
            result={"action":"click","x":.5,"y":.6,"reason":"Open visible Lighting setup"}
        elif "point" in actions:
            result={"action":"done","reason":"The Delts Lighting Venue has 7 fixtures.","evidence_id":"0.2","evidence_quote":"Delts Lighting Venue: 7 fixtures"}
        else:
            result={"action":"press","element":"0.1","text":"irrelevant","reason":"Open lighting setup"}
        return {"message":{"content":json.dumps(result)}}
    monkeypatch.setattr(inference,"chat",infer)
    sid=work(client)
    client.put("/agent/master-approval",json={"enabled":True}).raise_for_status()
    response=events(client.post("/chat/stream",json={"session_id":sid,"message":"Open VJ Studio and tell me how many fixtures are in Delts Lighting Venue"}))
    assert not any(e=="proposal" for e,_ in response)
    assert actions==["action","point"]
    assert "7 fixtures" in get_event(response,"done")["answer"]


def test_zoom_control_coordinates_are_relative_to_original_window():
    from PIL import Image
    from io import BytesIO
    import base64
    buf=BytesIO()
    Image.new("RGB",(1000,500)).save(buf,format="PNG")
    image,transform=native._zoom_control(base64.b64encode(buf.getvalue()).decode(),.33,.45)
    left,top,width,height=transform
    assert left+width*.5==pytest.approx(.33,abs=.002)
    assert top+height*.5==pytest.approx(.45,abs=.003)
    assert max(Image.open(BytesIO(base64.b64decode(image))).size)>=1000


def test_followup_with_incidental_phrase_stays_in_virtualdj(client,driver,monkeypatch):
    phrase={"name":"PHRASE","bundle":"com.phrase.desktop","pid":47735}
    original=native.guarded
    def call(payload,**kw):
        if payload["op"]=="apps":return {"apps":[APP,phrase]}
        if payload["op"]=="installed":return {"apps":[APP,phrase]}
        return original(payload,**kw)
    monkeypatch.setattr(native,"guarded",call)
    sid=work(client)
    client.put("/agent/master-approval",json={"enabled":True}).raise_for_status()
    events(client.post("/chat/stream",json={"session_id":sid,"message":PROMPT}))
    scope=native.active_session(sid)["id"]
    driver.clear()
    response=events(client.post("/chat/stream",json={"session_id":sid,"message":"Perfect. Now find another song at the same bpm and press play at the end of a phrase (on the beat grid)."}))
    assert native.active_session(sid)["id"]==scope
    assert not any(x["op"]=="launch" for x in driver)
    assert any(x["op"]=="capture" and x["bundle"]==APP["bundle"] for x in driver)
    assert not any(e=="proposal" for e,_ in response)


def test_unknown_electron_project_uses_native_launcher_not_generic_planner(client,driver,monkeypatch,tmp_path):
    from poda_app.agent import grants
    from types import SimpleNamespace
    root=tmp_path/"VJ-Studio-main"
    root.mkdir()
    script=root/"Start-Mac.command"
    script.write_text("#!/bin/bash\nexit 0\n")
    script.chmod(0o700)
    monkeypatch.setattr(grants,"resolve",lambda path,need:(__import__("pathlib").Path(path).resolve(),{}))
    monkeypatch.setattr(native,"discover_project_launchers",lambda name:[native.launcher_metadata(str(script))] if name=="VJ Studio" else [])
    launches=[]
    monkeypatch.setattr(native.subprocess,"run",lambda args,**kw:(launches.append(args) or SimpleNamespace(returncode=0,stderr="")))
    original=native.guarded
    electron={"name":"Electron","bundle":"com.github.Electron","pid":8765}
    venue={**WINDOW,"title":"VJ Studio"}
    def call(payload,**kw):
        if payload["op"]=="apps":return {"apps":[APP]+([electron] if launches else [])}
        if payload["op"]=="find_window":
            assert payload["label"]=="VJ Studio"
            return {"apps":[{**electron,"matched_window":venue}]} if launches else {"apps":[]}
        if payload["op"]=="windows" and payload["bundle"]==electron["bundle"]:
            return {"windows":[venue],"screen_recording":True}
        return original(payload,**kw)
    monkeypatch.setattr(native,"guarded",call)
    sid=work(client)
    client.put("/agent/master-approval",json={"enabled":True}).raise_for_status()
    response=events(client.post("/chat/stream",json={"session_id":sid,"message":"Open up VJ Studio and navigate to the Delts Venue and press play"}))
    assert launches==[["/usr/bin/open","-g","-a","Terminal",str(script)]]
    assert native.active_session(sid)["bundle"]==electron["bundle"]
    assert not any(e=="proposal" for e,_ in response)
    assert any(x["op"]=="point" and x["bundle"]==electron["bundle"] for x in driver)


def test_malformed_vision_response_reobserves_without_blind_input(client,driver,monkeypatch):
    attempts=[]
    original=inference.chat
    def infer(messages,model,**kw):
        attempts.append(1)
        if len(attempts)==1:
            return {"message":{"content":"Invalid JSON response"}}
        return original(messages,model,**kw)
    monkeypatch.setattr(inference,"chat",infer)
    sid=work(client)
    client.put("/agent/master-approval",json={"enabled":True}).raise_for_status()
    response=events(client.post("/chat/stream",json={"session_id":sid,"message":PROMPT}))
    assert len(attempts)>=3
    assert len([x for x in driver if x["op"]=="point"])==1
    assert "playing" in get_event(response,"done")["answer"]
