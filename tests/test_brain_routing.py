"""Exercise the actual chat entry point with deterministic model substitutes."""
import json
from poda_app.chat import router as chat
from poda_app.memory import store
from poda_app.agent import sandbox_files, tools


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
        assert tools.execute_direct("sandbox_write",{"path":name,"content":"original"},approved=True)["result"]["ok"]
        store.save_message("assistant","Here is the file.",session_id=session,metadata={"sandbox_file":name})
    def unexpected(*args,**kwargs):raise AssertionError("Ambiguous target reached planner")
    monkeypatch.setattr(chat.orchestrator,"plan",unexpected)
    response=events(client.post("/chat/stream",json={"message":"Change the other file to say new text.","session_id":session,"use_memory":False}))
    assert response["brain_context"][0]["unresolved_references"]
    assert response["brain_context"][0]["active_objective_id"] is None
    assert not response["brain_context"][0]["route"]["plan_tools"]
    assert response["done"]
    for name in ("brain-first.md","brain-second.md"):assert sandbox_files.read_bytes(name)==b"original"


def test_real_receipt_scope_inherits_only_verified_arguments(client,monkeypatch):
    from contextlib import closing
    from poda_app.brain import context,execution
    from poda_app.agent import tools
    from poda_app.chat import mail_fulfillment
    from poda_app.runtime.db import connect
    session="brain-mail-receipt-scope"
    message="Review my emails from the past week."
    event=store.save_message("user",message,session_id=session,defer_memory=True)
    res=context.resolve(message,message,session,request_id=event,classify=False)
    scope={"account_id":"test-school","query":"fixture","start_date":"2026-12-01","end_date":"2026-12-07","limit":10}
    monkeypatch.setitem(tools.TOOLS["mail_search"],"handler",lambda **kwargs:{"ok":True,"result":{"messages":[]},"verification":"fixture provider read"})
    original=tools.availability
    monkeypatch.setattr(tools,"availability",lambda *a,**kw:{**original(*a,**kw),"mail_search":{"available":True,"reason":""}})
    with execution.scope(res):
        result=tools.execute("mail_search",scope,session_id=session)
    assert result["receipt"]["outcome"]=="succeeded"
    with closing(connect()) as db:
        assert db.execute("SELECT state FROM brain_dispatch_contracts WHERE receipt_id=?",(result["receipt"]["id"],)).fetchone()[0]=="dispatched"
    followup=context.resolve("What did you find?","What did you find?",session,classify=False)
    assert followup.mail_history["receipt_id"]==result["receipt"]["id"]
    assert mail_fulfillment.parameters("What did you find?",session,previous=followup.mail_history["args"])==scope
    assert not context.resolve("What did you find?","What did you find?","different-chat",classify=False).mail_history
    store.save_message("user","Explain a theorem",session_id=session,defer_memory=True)
    assert not context.resolve("What did you find?","What did you find?",session,classify=False).mail_history
