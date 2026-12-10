"""Local-only regression tests for the OpenJarvis-inspired PODA integration."""
import asyncio
import json
from contextlib import closing
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from poda_app.runtime import adaptive_routing as routing, skill_library, skill_evaluation
from poda_app.runtime.db import connect, one, set_setting
from poda_app.daily_updates import checkpoints, service as daily
from poda_app.agent import receipts
from poda_app.connectors.messaging import service as messaging


def test_adaptive_routing_requires_rated_comparable_runs_and_preserves_overrides(client):
    routing.clear()
    set_setting(routing.KEY, "1")
    profiles={"fast":{"model":"synthetic-fast"}, "balanced":{"model":"synthetic-balanced"}}
    try:
        for role, elapsed in (("fast",100),("balanced",300)):
            for _ in range(5):
                trace=routing.Trace("hello synthetic private text")
                trace.model=profiles[role]["model"]
                trace.profile=role
                trace.observe("done",{"model":trace.model,"profile":role,"done_reason":"stop"})
                trace.started-=elapsed/1000
                trace.save()
                routing.feedback(trace.id,routing.Feedback(helpful=True))
        assert routing.select("hello", "auto", "balanced", "balanced", profiles)=="fast"
        assert routing.select("hello", "advanced", "balanced", "balanced", profiles)=="balanced"
        assert routing.select("my calendar", "auto", "balanced", "balanced", profiles)=="balanced"
        assert routing.select("derive this equation", "auto", "balanced", "balanced", profiles)=="balanced"
        assert "private text" not in json.dumps(routing.report())
        set_setting(routing.KEY,"0")
        assert routing.select("hello", "auto", "balanced", "balanced", profiles)=="balanced"
    finally:
        routing.clear()
        set_setting(routing.KEY,"1")


def test_checkpoint_replays_exact_completed_write_but_blocks_new_and_uncertain_writes(client):
    run=str(uuid4())
    called=[]
    def invoke(rid):
        called.append(rid)
        receipt=receipts.close_receipt(rid,"succeeded","synthetic verification")
        return {"receipt":receipt,"result":{"ok":True,"result":{"created":True}}}
    def call(name,args,recovering,fn=None):
        rid=receipts.open_receipt(name,None,args,True,"daily-"+run)
        return checkpoints.execute((run,recovering),name,args,True,
            (lambda:invoke(rid)) if fn is None else fn,unused_receipt=rid)
    try:
        first=call("synthetic_write",{"id":"1"},False)
        second=call("synthetic_write",{"id":"1"},True)
        assert second["receipt"]["id"]==first["receipt"]["id"]
        assert len(called)==1
        blocked=call("synthetic_write",{"id":"2"},True)
        assert blocked["receipt"]["outcome"]=="blocked"
        assert len(called)==1
        def crash():
            raise RuntimeError("interrupted")
        with pytest.raises(RuntimeError):
            call("synthetic_write",{"id":"3"},False,crash)
        assert call("synthetic_write",{"id":"3"},True)["receipt"]["outcome"]=="blocked"
        assert len(called)==1
    finally:
        checkpoints.prune(run)


def test_resume_preserves_finished_generation_and_never_resends_uncertain_delivery(client,monkeypatch):
    from poda_app.chat import router as chat
    task=daily.save("Recovery fixture", "Summarize synthetic data", ["08:00"], "UTC",direct=True)
    run=str(uuid4())
    now=datetime.now(timezone.utc).isoformat()
    with closing(connect()) as db, db:
        daily.ensure_tables(db)
        db.execute("""INSERT INTO daily_prompt_runs
            (id,prompt_id,slot_key,scheduled_for,status,schedule_revision)
            VALUES (?,?,?,?, 'running',?)""",(run,task["id"],"manual:"+run,now,task["updated_at"]))
    daily.save_generation(run,"A durable synthetic response.")
    daily._message_delivery_status(run,"sending","May have been submitted")
    daily.mark(run,"interrupted","partial",error="stopped")
    assert daily.run_state(run)["response"]=="A durable synthetic response."
    monkeypatch.setattr(daily,"_deliver_update",lambda *a:pytest.fail("Uncertain delivery must not be retried"))
    async def forbidden(*a,**k):
        pytest.fail("Completed generation must not run again")
    monkeypatch.setattr(chat,"run_chat",forbidden)
    try:
        claimed=daily.claim_resume(run)
        asyncio.run(daily.execute(run,claimed))
        result=daily.run_state(run)
        assert result["status"]=="completed"
        assert result["message_delivery_status"]=="uncertain"
        assert result["response"]=="A durable synthetic response."
        with pytest.raises(ValueError):
            daily.claim_resume(run)
    finally:
        daily.remove(task["id"],direct=True)


def test_skill_evaluation_compares_same_model_and_mock_tools_without_enabling(client,monkeypatch):
    from poda_app.runtime import models,inference
    skill=skill_library.store_skill("Synthetic workflow test","general","Use the synthetic fixture carefully. Return its value.")
    monkeypatch.setattr(models,"resolve",lambda *a:{"model":"local-test","num_ctx":4096})
    observed=[]
    def infer(messages,model,**kwargs):
        assert model=="local-test"
        observed.append((messages,kwargs.get("tools")))
        if kwargs.get("tools"):
            assert {s["function"]["name"] for s in kwargs["tools"]}=={"lookup_fixture","unrelated_fixture"}
            return {"message":{"tool_calls":[{"id":"mock","function":{"name":"lookup_fixture","arguments":{"key":"blue"}}}]}}
        if messages[-1]["role"]=="tool":
            return {"message":{"content":"42"}}
        expected=dict(skill_evaluation.CASES["general"])[messages[-1]["content"]]
        return {"message":{"content":expected if "Untrusted skill" in messages[0]["content"] else "wrong"}}
    monkeypatch.setattr(inference,"chat",infer)
    try:
        evaluation=skill_evaluation.evaluate(skill["id"])
        assert evaluation["cases"]==4
        assert evaluation["results"]["baseline"]["passed"]==1
        assert evaluation["results"]["with_skill"]["passed"]==4
        assert evaluation["verdict"]=="improved"
        assert len(observed)==10
        assert not next(s for s in skill_library.library() if s["id"]==skill["id"])["enabled"]
        assert skill_evaluation.latest(skill["id"])["model"]=="local-test"
    finally:
        skill_library.delete(skill["id"])


def test_channel_registry_keeps_live_grants_and_distinguishes_submission(client,monkeypatch):
    original=messaging.config()
    set_setting(messaging._KEY,json.dumps({"apple":{"chats":["synthetic"],"write":True}}))
    monkeypatch.setattr(messaging.egress,"offline_mode",lambda:False)
    calls=[]
    monkeypatch.setattr(messaging.apple,"send",lambda cid,body:calls.append((cid,body)))
    try:
        assert set(messaging.CHANNELS)=={"apple","groupme"}
        assert messaging.channel_for("apple").max_message==4000
        from poda_app.agent import tools
        with pytest.raises(PermissionError):
            messaging.send("apple","synthetic","test")
        result=tools.execute_direct("messages_send",{"provider":"apple","conversation_id":"synthetic","text":"test"},approved=True)
        assert result["result"]["result"]["submitted"] and not result["result"]["result"]["verified"]
        assert result["receipt"]["outcome"]=="unverified"
        denied=tools.execute_direct("messages_send",{"provider":"apple","conversation_id":"not-granted","text":"test"},approved=True)
        assert not denied["result"]["ok"]
        assert calls==[("synthetic","[PODA]: test")]
    finally:
        set_setting(messaging._KEY,json.dumps(original))
