"""Exercise the actual chat entry point with deterministic model substitutes."""
import json
from poda_app.chat import router as chat
from poda_app.memory import store
from poda_app.agent import sandbox_files


def events(response):
    result={}
    for block in response.text.split("\n\n"):
        lines=block.splitlines()
        kind=next((x[6:].strip() for x in lines if x.startswith("event:")),None)
        data=next((x[5:].strip() for x in lines if x.startswith("data:")),None)
        if kind and data:result.setdefault(kind,[]).append(json.loads(data))
    return result


def test_capability_question_never_invokes_planner(client,monkeypatch):
    def unexpected(*args,**kwargs):raise AssertionError("Capability question reached planner")
    monkeypatch.setattr(chat.orchestrator,"plan",unexpected)
    response=events(client.post("/chat/stream",json={"message":"Can you write a file?","use_memory":False}))
    assert response["brain_context"][0]["route"]["capability"]
    assert not response["brain_context"][0]["route"]["plan_tools"]
    assert response["brain_context"][0]["active_objective_id"] is None
    assert response["done"]


def test_ambiguous_workspace_target_never_executes(client,monkeypatch):
    session="brain-artifact-ambiguity"
    for name in ("brain-first.md","brain-second.md"):
        sandbox_files.save_content(name,"original")
        store.save_message("assistant","Here is the file.",session_id=session,metadata={"sandbox_file":name})
    def unexpected(*args,**kwargs):raise AssertionError("Ambiguous target reached planner")
    monkeypatch.setattr(chat.orchestrator,"plan",unexpected)
    response=events(client.post("/chat/stream",json={"message":"Change the other file to say new text.","session_id":session,"use_memory":False}))
    assert response["brain_context"][0]["unresolved_references"]
    assert not response["brain_context"][0]["route"]["plan_tools"]
    assert response["done"]
    for name in ("brain-first.md","brain-second.md"):assert sandbox_files.read_bytes(name)==b"original"
