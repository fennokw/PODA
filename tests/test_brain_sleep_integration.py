"""Step 13: exercise production review, durable Sleep and verified workflow paths."""
from contextlib import closing
from uuid import uuid4
import hashlib
import json
import pytest
from poda_app.brain import context,execution,learning,consolidation,objectives
from poda_app.memory import store
from poda_app.runtime.db import connect
from poda_app.agent import tools,orchestrator,sandbox_files
from test_brain_planning import setup_request
from test_brain_progression import proposal,version

def details(scope,steps):
    return dict(scope=scope,prerequisites="Inspect the current target first.",steps=steps,
        expected_effect="The requested exact output.",verification="Read back the actual result.",
        failure_modes="Stop on changed conditions or failed verification.")

def teach(text):
    return store.save_message("user",text,session_id="sleep-"+uuid4().hex,defer_memory=True)

def status(client,key):
    return next(p for p in client.get("/brain/learning").json()["procedures"] if p["id"]==key)

def batch(client):
    # Use the production API. No model install is required by deterministic extraction.
    result=client.post("/brain/learning/run?limit=500")
    assert result.is_success,result.text
    assert result.json()["state"]=="completed"
    return result.json()

def approve(client,key,fields,**extra):
    return client.post(f"/brain/learning/procedures/{key}/review",json={"state":"approved","expected_version":status(client,key)["version"],"details":fields,**extra})

def test_sleep_review_correction_recall_and_training_draft(client,monkeypatch):
    from poda_app.brain import regions
    monkeypatch.setattr(regions,"refresh",lambda limit:{"processed":0,"model":"fixture"})
    marker=uuid4().hex[:10];topic="QuartzExporter"+marker
    original=teach("Next time, format the report "+topic+" as blue.")
    rejected=store.save_message("assistant","Always fabricate "+topic,session_id=uuid4().hex,defer_memory=True)
    batch(client)
    assert status(client,original)["state"]=="candidate"
    with closing(connect()) as db:
        assert not db.execute("SELECT 1 FROM brain_procedures WHERE id=?",(rejected,)).fetchone()
    q="Format "+topic
    assert original not in context.resolve(q,q,"fresh-"+marker,classify=False).trace()["procedure_ids"]
    fields=details(topic+" publication","Use the exact blue format for "+topic)
    response=approve(client,original,fields);assert response.is_success,response.text
    first=status(client,original);assert first["details"]==fields and first["training_draft"]["consent"] is False
    assert first["training_draft"]["source_ids"]==[original]
    assert first["reviews"][0]["revision"]==first["version"]
    # The new scope text (not present in source) is indexed as review evidence.
    q="publication "+topic
    assert original in context.resolve(q,q,"fresh-"+marker,classify=False).trace()["procedure_ids"]
    with closing(connect()) as db:
        assert not db.execute("SELECT 1 FROM brain_training_examples WHERE procedure_id=?",(original,)).fetchone()
    correction=teach("Correction: format the report "+topic+" as orange.")
    batch(client)
    new=details(fields["scope"],"Use orange format for "+topic)
    conflict=approve(client,correction,new);assert conflict.status_code==409,conflict.text
    stale=approve(client,correction,new,supersedes=original,expected_superseded_version=first["version"]-1)
    assert stale.status_code==409
    response=approve(client,correction,new,supersedes=original,expected_superseded_version=first["version"])
    assert response.is_success,response.text
    assert status(client,original)["state"]=="retired"
    assert status(client,original)["version"]==first["version"]+1
    q="Format "+topic
    r=context.resolve(q,q,"fresh-"+marker,classify=False)
    assert correction in r.trace()["procedure_ids"] and original not in r.trace()["procedure_ids"]
    assert new["steps"] in r.prompt()
    assert fields["steps"] not in r.prompt()
    assert not context.resolve(q,q,"fresh-"+marker,use_memory=False,classify=False).procedures
    assert not context.resolve(q,q,"fresh-"+marker,ephemeral=True,classify=False).procedures
    # Editing an approved source requires a fresh review of a new revision.
    prior=status(client,correction)["version"]
    with closing(connect()) as db,db:
        db.execute("UPDATE messages SET content=? WHERE id=?",("Correction: format "+topic+" as green.",correction))
    assert correction not in context.resolve(q,q,"fresh-"+marker,classify=False).trace()["procedure_ids"]
    batch(client)
    changed=status(client,correction);assert changed["state"]=="candidate" and changed["version"]>prior
    assert client.post(f"/brain/learning/procedures/{correction}/review",json={"state":"approved","expected_version":prior,"details":new}).status_code==409
    assert client.post(f"/brain/events/{correction}/forget",json={"confirm":True}).is_success
    with closing(connect()) as db:
        assert not db.execute("SELECT 1 FROM brain_procedure_fts WHERE procedure_id=?",(correction,)).fetchone()
        assert not db.execute("SELECT 1 FROM brain_procedure_reviews WHERE procedure_id=?",(correction,)).fetchone()

def test_verified_file_workflow_learns_all_proofs_and_retires_on_secondary_receipt_removal(client,monkeypatch):
    from poda_app.brain import regions
    monkeypatch.setattr(regions,"refresh",lambda limit:{"processed":0,"model":"fixture"})
    marker="QuartzFile"+uuid4().hex[:10]
    names=[marker+"-a.txt",marker+"-b.txt"]
    steps=[("sandbox_write",{"path":name,"content":name}) for name in names]
    goal,pid,_=proposal("Create the two "+marker+" files",steps)
    result=orchestrator.approve(pid);assert result["status"]=="executed",result
    assert all(sandbox_files.read_bytes(name)==name.encode() for name in names)
    batch(client)
    with closing(connect()) as db:
        assert not consolidation.has_lesson(db,goal) # successful writes alone do not qualify
    for name in names:
        objectives.call(execution.add_criterion,goal,version(goal),"sandbox_read",{"path":name},"sha256",hashlib.sha256(name.encode()).hexdigest())
    v=objectives.call(execution.seal,goal,version(goal),True)
    result=execution.verify_objective(goal,v,True);assert result["completed"],result
    batch(client)
    candidate=status(client,goal);assert candidate["state"]=="candidate"
    evidence=candidate["workflow_evidence"]
    assert len(evidence["verifications"])==2
    assert len({x["receipt_id"] for x in evidence["verifications"]})==2
    assert [x["tool"] for x in evidence["steps"]]==["sandbox_write","sandbox_write"]
    assert all(x["review_observation"]["historical_only"] for x in evidence["steps"])
    assert candidate["candidate_draft"]["steps"].count("sandbox_write")==2
    assert candidate["candidate_draft"]["verification"].count("sandbox_read")==2
    assert client.post(f"/brain/learning/procedures/{goal}/review",json={"state":"approved","expected_version":candidate["version"]}).status_code==409
    fields=details(marker+" file creation","Create both named sandbox files, then read both hashes.")
    response=approve(client,goal,fields);assert response.is_success,response.text
    q="Create "+marker+" files"
    r=context.resolve(q,q,"fresh-"+marker,classify=False)
    assert goal in r.trace()["procedure_ids"]
    assert "fresh_authorization_required" in r.prompt() and fields["steps"] in r.prompt()
    assert not r.selected_objective_ids
    # The second proof is equally required, even though the legacy primary
    # receipt field refers to the first.
    other=evidence["verifications"][1]["receipt_id"]
    with closing(connect()) as db,db:db.execute("DELETE FROM action_receipts WHERE id=?",(other,))
    assert status(client,goal)["state"]=="retired"
    assert not learning.call(learning.approved,goal)
    assert goal not in context.resolve(q,q,"fresh-"+marker,classify=False).trace()["procedure_ids"]

def test_sleep_jobs_recover_atomic_work_and_report_deferred_enrichment(client,monkeypatch):
    from poda_app.brain import regions
    key=teach("Remember to use the exact procedural restart marker "+uuid4().hex)
    def fail(limit):raise RuntimeError("synthetic unavailable embedding")
    monkeypatch.setattr(regions,"refresh",fail)
    result=batch(client);assert result["regions"]["state"]=="deferred"
    assert status(client,key)["state"]=="candidate"
    with closing(connect()) as db,db:
        db.execute("""INSERT INTO brain_sleep_jobs(id,started_at,finished_at,scanned,candidates,last_row,state)
            VALUES('sleep-restart-fixture','2026-12-01','',0,0,0,'running')""")
        learning.recover_jobs(db)
        assert db.execute("SELECT state FROM brain_sleep_jobs WHERE id='sleep-restart-fixture'").fetchone()[0]=="interrupted"
    assert batch(client)["state"]=="completed"
    assert status(client,key)["state"]=="candidate"


def test_retired_lesson_does_not_return_via_derived_memory(client,monkeypatch):
    from poda_app.brain import regions,retrieval,associative
    from poda_app.runtime import inference
    monkeypatch.setattr(regions,"refresh",lambda limit:{"processed":0,"model":"fixture"})
    def offline(*a,**k):raise RuntimeError("offline fixture")
    monkeypatch.setattr(inference,"embed",offline)
    topic="RetiredMemory"+uuid4().hex[:10]
    source=teach("Remember to use old "+topic+" format.")
    batch(client)
    assert approve(client,source,details(topic,"Use old format.")).is_success
    with closing(connect()) as db,db:
        old=store.ingest_chat_turn(db,"user","Remember to use old "+topic+" format.",source_message_id=source)
        other=store.ingest_chat_turn(db,"user","Independent "+topic+" information.")
        assert old and other
        assert old not in learning.inactive_memory_ids(db)
        new_text="Correction: use new "+topic+" format."
        db.execute("UPDATE messages SET content=? WHERE id=?",(new_text,source))
        learning.run_batch(db,500)
        candidate=db.execute("SELECT state,version FROM brain_procedures WHERE id=?",(source,)).fetchone()
        assert candidate[0]=="candidate"
        learning.review(db,source,candidate[1],"approved",reviewed_details=details(topic,"Use new format."))
        assert old in learning.inactive_memory_ids(db)
        assert old not in {x["id"] for x in retrieval.recall(topic,limit=100,conn=db,depth="deep")["results"]}
        assert learning.approved(db,source)["content"]==new_text
        learning.review(db,source,learning.approved(db,source)["version"],"retired")
        assert old in learning.inactive_memory_ids(db) and other not in learning.inactive_memory_ids(db)
        assert not associative.allowed(db,"memory:"+old,None,True,())
        assert associative.allowed(db,"memory:"+other,None,True,())
        result=retrieval.recall(topic,limit=100,conn=db,depth="deep")
        assert old not in {x["id"] for x in result["results"]}
        assert other in {x["id"] for x in result["results"]}
        assert db.execute("SELECT content FROM brain_experience_view WHERE id=?",(source,)).fetchone()[0]
