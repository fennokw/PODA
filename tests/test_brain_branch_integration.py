"""Actual Brain/Chat API branch creation, canonical ingestion and projection."""
from contextlib import closing
import json
from uuid import uuid4
from poda_app.memory import store
from poda_app.runtime.db import connect
from poda_app.brain import context,topology

def test_branch_creation_and_real_chat_ingestion(client,monkeypatch):
    from poda_app.chat import router as chat
    parent=str(uuid4())
    first=store.save_message("user","Source reference: blue optics bench",session_id=parent,provenance="work-discussion",defer_memory=True)
    source=store.save_message("assistant","Selected optical calibration answer",session_id=parent,provenance="work-discussion",metadata={"reply_to_event_id":first},defer_memory=True)
    later=store.save_message("user","AFTER_BRANCH_POINT",session_id=parent,provenance="work-discussion",defer_memory=True)
    with closing(connect()) as db:
        original=[tuple(x) for x in db.execute("SELECT id,sequence_no,previous_event_id FROM brain_events WHERE stream_id=? ORDER BY sequence_no",("session:"+parent,))]
    created=client.post(f"/brain/events/{source}/branch")
    assert created.is_success,created.text
    branch=created.json()
    child=branch["session_id"]
    assert child!=parent and branch["authorization_changed"] is False
    assert branch["branch_origin"]["source_event_id"]==source
    assert client.get(f"/chat/session/{child}/header").json()["branch_origin"]["source_session_id"]==parent
    assert client.get(f"/chat/session/{child}/messages").json()["messages"]==[]
    r=context.resolve("Explain the calibration","Explain the calibration",child,classify=False)
    assert [e["id"] for e in r.branch_evidence]==[source,first]
    assert later not in r.trace()["branch_event_ids"]
    assert "Selected optical calibration answer" in r.prompt()
    assert "AFTER_BRANCH_POINT" not in r.prompt()
    assert not r.selected_objective_ids and not r.objectives
    # Actual router, not a direct insertion: a real gate answer needs no model.
    def unexpected(*a,**k):raise AssertionError("A capability question must not plan tools")
    monkeypatch.setattr(chat.orchestrator,"plan",unexpected)
    response=client.post("/chat/stream",json={"message":"Can you write a file?","session_id":child,"use_memory":False})
    assert response.is_success,response.text
    frames={}
    for block in response.text.split("\n\n"):
        if block.startswith("event: ") and "\ndata: " in block:
            event,payload=block.split("\ndata: ",1);frames[event[7:]]=json.loads(payload)
    assert "done" in frames,response.text
    root=frames["session"]["user_message_id"]
    timeline=client.get("/brain/timeline",params={"session_id":child}).json()
    assert timeline["branch_origin"]["source_event_id"]==source
    assert timeline["events"][0]["id"]==root
    assert timeline["events"][0]["previous_event_id"] is None
    assert timeline["events"][0]["relations"][0]["parent_id"]==source
    assert timeline["events"][0]["relations"][0]["kind"]=="BRANCHED_FROM"
    assert timeline["events"][1]["relations"][0]["parent_id"]==root
    with closing(connect()) as db:
        assert [tuple(x) for x in db.execute("SELECT id,sequence_no,previous_event_id FROM brain_events WHERE stream_id=? ORDER BY sequence_no",("session:"+parent,))]==original
        assert any(e["kind"]=="BRANCHED_FROM" and e["dst"]=="event:"+source for e in topology.neighborhood(db,"event:"+root)["edges"])
        assert not db.execute("SELECT 1 FROM agent_proposals WHERE session_id=?",(child,)).fetchone()
    assert client.post("/brain/events/nonexistent-branch-source/branch").status_code==404
    assert client.post(f"/brain/events/{source}/forget",json={"confirm":True}).is_success
    assert client.post(f"/brain/events/{source}/branch").status_code==404
    assert context.resolve("Explain calibration","Explain calibration",child,classify=False).branch_evidence==[]
    assert client.get("/brain/timeline",params={"session_id":child}).json()["events"][0]["relations"][0]["parent_state"]=="deleted"


def test_branch_evidence_reaches_actual_chat_system_prompt(client,monkeypatch):
    from poda_app.chat import router as chat
    parent=str(uuid4())
    source=store.save_message("assistant","BRANCH_SELECTED_EVIDENCE: optical reference",session_id=parent,provenance="work-discussion",defer_memory=True)
    store.save_message("assistant","LATER_UNSELECTED_EVIDENCE",session_id=parent,provenance="work-discussion",defer_memory=True)
    child=client.post(f"/brain/events/{source}/branch").json()["session_id"]
    monkeypatch.setattr(chat.models,"resolve",lambda *a,**kw:{"model":"test","profile":"fast","num_ctx":8192,"options":{}})
    monkeypatch.setattr(chat.orchestrator,"tool_prerequisites_exist",lambda *_:False)
    seen=[]
    async def stream(messages,model,**kwargs):
        seen.extend(messages)
        yield {"message":{"content":"Fixture response"},"done":True}
    monkeypatch.setattr(chat.inference,"chat_stream",stream)
    response=client.post("/chat/stream",json={"message":"Explain wave interference in one sentence.","session_id":child,"use_memory":True})
    assert response.is_success,response.text
    assert "event: done" in response.text,response.text
    system="\n".join(str(m.get("content","")) for m in seen if m.get("role")=="system")
    assert "BRANCH_SELECTED_EVIDENCE" in system
    assert source in system
    assert "LATER_UNSELECTED_EVIDENCE" not in system
    assert "Parent history does not transfer approval, objectives, or authority." in system
