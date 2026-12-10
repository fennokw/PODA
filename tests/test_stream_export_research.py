"""Regression coverage for long-running replies, faithful exports and public research."""
from __future__ import annotations

import asyncio
import json
from uuid import uuid4
import pytest
from fastapi.responses import StreamingResponse

from poda_app.chat import artifacts, runs
from poda_app.chat.router import ChatRequest, sse
from poda_app.connectors import research, desktop_access, voice


def test_markdown_keeps_all_sections_and_inner_code_fences():
    body="# Full plan\n\n## First\n\n```python\nprint(1)\n```\n\n## Second\n\n```js\nconsole.log(2);\n```\n\n## Final\nAll done.\n"
    wrapped="```markdown\n"+body+"```"
    assert artifacts.generated_source(wrapped,"plan.md")== (body,"auto")
    assert artifacts.generated_source(body,"plan.md")== (body,"auto")
    assert artifacts.generated_source("````markdown\n"+body+"````","plan.md")== (body,"auto")
    assert artifacts.generated_source("# Plan\n\n```mermaid\nflowchart TD\nA --> B\n```\n\n## End\n","plan.md")[0].endswith("## End\n")
    assert artifacts.previous_reply_export("Give me a downloadable .md file.")
    assert artifacts.previous_reply_export("Export the previous answer as Markdown.")
    assert not artifacts.previous_reply_export("Give me a modified full .md file with more detail.")
    assert not artifacts.previous_reply_export("Give me a full .md file about buckling.")


def test_exact_reexport_does_not_regenerate_or_use_clipped_context(client,monkeypatch):
    from poda_app.chat import router as chat
    from poda_app.memory import store
    from poda_app.agent import sandbox_files
    sid="export-regression-"+str(uuid4())
    client.post("/chat/work",params={"session_id":sid}).raise_for_status()
    complete="# Long plan\n\n"+("All of the research and instructions.\n"*400)+"\n## Last section\nKeep this final sentence.\n"
    store.save_message("user","Write a plan",session_id=sid,defer_memory=True)
    store.save_message("assistant",complete,session_id=sid,metadata={"completed":True},defer_memory=True)
    async def no_inference(*a,**kw):
        pytest.fail("Exact exports must not regenerate from a lossy context window")
        yield {}
    monkeypatch.setattr(chat.inference,"chat_stream",no_inference)
    result=client.post("/chat/stream",json={"session_id":sid,"message":"Export the previous answer as Markdown.","use_memory":False})
    result.raise_for_status()
    frames={}
    for frame in result.text.split("\n\n"):
        if frame.startswith("event: "):
            name, data=frame.split("\n",1)
            frames[name[7:]]=json.loads(data[6:])
    assert frames["done"]["answer"]==complete
    name=frames["done"]["download"]["sandbox_file"]
    assert sandbox_files.read_bytes(name)==complete.encode("utf-8")


def test_automatic_web_respects_permission_offline_and_opt_out(monkeypatch):
    state={"enabled":True,"search":True,"automatic":True}
    monkeypatch.setattr(research,"status",lambda:state)
    monkeypatch.setattr(research.egress,"offline_mode",lambda:False)
    for prompt in ("Weather in Boston tomorrow","Brainstorm recent open-source alternatives","What is the current price?","Find documentation for llama.cpp"):
        assert research.should_plan(prompt)
    assert not research.should_plan("Read my inbox and summarize my emails")
    assert not research.should_plan("Do not browse. What is the latest release?",explicit_plugin=True)
    state["automatic"]=False
    assert not research.should_plan("Weather in Boston tomorrow")
    assert research.should_plan("Look up Boston weather")
    assert research.should_plan("Boston weather",explicit_plugin=True)
    state["enabled"]=False
    assert not research.should_plan("Look up Boston weather",explicit_plugin=True)
    state["enabled"]=True
    monkeypatch.setattr(research.egress,"offline_mode",lambda:True)
    assert not research.should_plan("Look up Boston weather",explicit_plugin=True)
    with pytest.raises(PermissionError):
        research.public_query("private@example.com")
    with pytest.raises(PermissionError):
        research.public_query("api_key: abcdef")


def test_weather_provider_uses_real_forecast_and_reports_resolved_city(monkeypatch):
    monkeypatch.setattr(research,"status",lambda:{"enabled":True,"search":False,"automatic":True})
    monkeypatch.setattr(research.egress,"offline_mode",lambda:False)
    calls=[]
    class Response:
        def __init__(self,data): self.data=data
        def raise_for_status(self): pass
        def json(self): return self.data
    def request(service,method,url,**kw):
        calls.append((service,url))
        if service=="public_weather_geo":
            return Response({"results":[{"name":"Boston","admin1":"Massachusetts","country":"United States","latitude":42.36,"longitude":-71.06}]})
        return Response({"timezone":"America/New_York","daily":{"time":["2026-11-30"],"temperature_2m_max":[41]}})
    monkeypatch.setattr(research.egress,"guarded_request",request)
    result=research.weather("Boston",2)
    assert result["result"]["resolved_place"]["admin1"]=="Massachusetts"
    assert result["result"]["daily"]["time"]==["2026-11-30"]
    assert [item[0] for item in calls]==["public_weather_geo","public_weather_forecast"]
    assert "forecast_days=2" in calls[1][1]


def test_server_missing_terminal_event_is_not_reported_as_completed(client,monkeypatch):
    async def fake(req,request):
        async def chunks():
            yield sse("token",{"token":"partial"})
        return StreamingResponse(chunks())
    monkeypatch.setattr(runs,"chat_stream",fake)
    async def check():
        started=await runs.create_run(ChatRequest(message="Synthetic test response"))
        run=runs._lookup(started["run_id"])
        await run.task
        assert run.state=="failed"
        assert any(frame.startswith("event: error") for _,frame in run.events)
    asyncio.run(check())


def test_desktop_grants_and_voice_are_fail_closed(client, monkeypatch):
    monkeypatch.setattr(desktop_access,"settings",lambda:{"supported":True,"enabled":True,"apps":["Calendar"]})
    monkeypatch.setattr(desktop_access,"_script",lambda *a:pytest.fail("Out-of-scope app must not be inspected"))
    with pytest.raises(PermissionError):
        desktop_access.inspect("Mail")
    with pytest.raises(PermissionError):
        desktop_access.act("Calendar","","click","OK")
    from poda_app.agent import tools
    result=tools.execute_direct("desktop_action",{"app":"Calendar","window":"","action":"click","element":"OK"},approved=True)
    assert not result["result"]["ok"]
    assert "window" in result["result"]["error"].lower()
    monkeypatch.setattr(voice,"whisper_binary",lambda:"")
    with pytest.raises(ValueError):
        voice.transcribe_wav(b"invalid")


def test_memory_recount_does_not_mark_fresh_surface_stale(client):
    from poda_app.memory import store,surface
    from poda_app.runtime.db import connect,one
    from contextlib import closing
    with closing(connect()) as db,db:
        sid=surface.create_surface(db,{"parent_id":store.CONVERSATION_CLOUD,"title":"Synthetic freshness"})
        db.execute("UPDATE memory_nodes SET stale=0 WHERE id=?",(sid,))
        surface.refresh_counts(db,sid)
        assert one(db,"SELECT stale FROM memory_nodes WHERE id=?",(sid,))["stale"]==0
        surface.refresh_counts(db,sid,changed=True)
        assert one(db,"SELECT stale FROM memory_nodes WHERE id=?",(sid,))["stale"]==1
        db.execute("DELETE FROM memory_links WHERE source_id=? OR target_id=?",(sid,sid))
        db.execute("DELETE FROM memory_nodes WHERE id=?",(sid,))
