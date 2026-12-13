"""Actual local-model Step 13 qualification on a disposable encrypted profile.
No model stubs, live accounts, personal data, or unreviewed mutation.
"""
import argparse,hashlib,json,os,subprocess,sys,time
from contextlib import closing
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
MODEL="qwen3-vl-4b-instruct-q4_k_m"

def fields(scope,steps):
    return {"scope":scope,"prerequisites":"Use only the current requested target.",
            "steps":steps,"expected_effect":"The exact requested output.",
            "verification":"Inspect the output and compare the requested marker.",
            "failure_modes":"Changed target or failed verification requires clarification."}

def teach(text,sid):
    from poda_app.memory import store
    return store.save_message("user",text,session_id=sid,provenance="ordinary-chat",defer_memory=True)

def version(db,key):
    return db.execute("SELECT version FROM brain_procedures WHERE id=?",(key,)).fetchone()[0]

def model_answer(query,sid,expected,report):
    from poda_app.brain import context
    from poda_app.runtime import inference
    r=context.resolve(query,query,sid,classify=False)
    prompt=r.prompt(max_chars=3500)
    system="Answer using only an approved_procedure in the following Brain context. Do not infer a marker from general knowledge or unreviewed evidence. If there is no applicable approved procedure, output UNKNOWN. Output only the exact requested marker, without punctuation or explanation.\n"+prompt
    start=time.monotonic()
    out=inference.chat([{"role":"system","content":system},{"role":"user","content":query}],MODEL,
        {"temperature":0,"num_predict":40,"seed":42,"num_ctx":8192},think=False)
    answer=(out.get("message") or {}).get("content","").strip()
    entry={"query":query,"expected":expected,"answer":answer,"procedure_ids":r.trace()["procedure_ids"],
           "elapsed_s":round(time.monotonic()-start,3)}
    report["inferences"].append(entry)
    print(json.dumps(entry),flush=True)
    assert answer==expected,entry
    return r

def verified_workflow():
    from poda_app.brain import context,objectives,execution,learning,consolidation
    from poda_app.runtime import db
    from poda_app.agent import tools,orchestrator,sandbox_files
    from poda_app.connectors.calendar import service as calendar
    sid="fixture-qorvex-workflow"
    message="Create the Qorvex manifest in the sandbox."
    goal=teach(message,sid)
    assert objectives.call(objectives.begin,goal,sid)==goal
    r=context.resolve(message,message,sid,request_id=goal,classify=False)
    r.objective_id=goal;r.operation_mode="mutate";r.unresolved_references=[]
    objectives.call(execution.configure,goal,1,0,[])
    name="qorvex-manifest.txt";body="QORVEX7\n"
    payload={"message":message,"steps":[{"tool":"sandbox_write","args":tools.validate_args("sandbox_write",{"path":name,"content":body}),"mutating":True}],"calendar_binding":calendar.binding()}
    pid="qorvex-synthetic-proposal"
    with closing(db.connect()) as conn,conn,execution.scope(r):
        conn.execute("INSERT INTO agent_proposals(id,session_id,status,created_at,plan_json,receipt_ids_json) VALUES(?,?,?,?,?,?)",
            (pid,sid,"pending",objectives.now(),json.dumps(payload),"[]"))
        execution.bind_proposal(conn,pid)
    result=orchestrator.approve(pid)
    assert result["status"]=="executed",result
    assert sandbox_files.read_bytes(name)==body.encode()
    learning.call(learning.run_batch,100)
    with closing(db.connect()) as conn:
        assert not consolidation.has_lesson(conn,goal)
        v=conn.execute("SELECT version FROM brain_objectives WHERE id=?",(goal,)).fetchone()[0]
    objectives.call(execution.add_criterion,goal,v,"sandbox_read",{"path":name},"sha256",hashlib.sha256(body.encode()).hexdigest())
    with closing(db.connect()) as conn:v=conn.execute("SELECT version FROM brain_objectives WHERE id=?",(goal,)).fetchone()[0]
    v=objectives.call(execution.seal,goal,v,True)
    result=execution.verify_objective(goal,v,True)
    assert result["completed"],result
    job=learning.execute_sleep(100)
    assert job["state"]=="completed"
    with closing(db.connect()) as conn,conn:
        lesson=consolidation.evidence(conn,goal)
        assert lesson and len(lesson["verifications"])==1 and len(lesson["steps"])==1,lesson
        assert lesson["steps"][0]["tool"]=="sandbox_write"
        assert learning.approved(conn,goal) is None
        learning.review(conn,goal,version(conn,goal),"approved",reviewed_details=fields("Qorvex manifest creation","Write the exact marker QORVEX7, then read and verify the file."))
    return goal,lesson

def planner_reuse(source,report):
    """Exercise the production planner on a fresh synthetic sandbox target."""
    from poda_app.brain import context,objectives,execution,routing
    from poda_app.agent import orchestrator,sandbox_files
    from poda_app.runtime import db
    sid="fixture-new-manifest"
    name="qorvex-reuse-fixture.txt"
    request="Create a PODA Sandbox text file named "+name+" containing only the marker from the approved Qorvex manifest creation procedure, with no trailing newline."
    event=teach(request,sid)
    assert objectives.call(objectives.begin,event,sid)==event
    r=context.resolve(request,request,sid,request_id=event,classify=False)
    assert source in r.trace()["procedure_ids"] and not r.selected_objective_ids and not r.unresolved_references
    r.objective_id=event
    r.operation_mode="mutate"
    r.artifact_name=name
    routing.decide(r,request,sandbox_target=True)
    expected=b"QORVEX7"
    assert not (sandbox_files.root()/name).exists()
    plan=orchestrator.plan(request,{},r.prompt(3500),session_id=sid,profile_model=MODEL,
        allowed_tools={"sandbox_write"},require_tool_attempt=True,brain_resolution=r)
    assert plan["proposal_id"] and plan["model"]==MODEL,plan
    assert not (sandbox_files.root()/name).exists()
    assert len(plan["steps"])==1 and plan["steps"][0]["tool"]=="sandbox_write",plan
    args=plan["steps"][0]["args"]
    assert args["path"]==name and args["content"].encode()==expected,plan
    assert orchestrator.approve(plan["proposal_id"])["status"]=="executed"
    assert sandbox_files.read_bytes(name)==expected
    assert sandbox_files.read_bytes("qorvex-manifest.txt")==expected+b"\n"
    with closing(db.connect()) as conn:
        v=conn.execute("SELECT version FROM brain_objectives WHERE id=?",(event,)).fetchone()[0]
    objectives.call(execution.add_criterion,event,v,"sandbox_read",{"path":name},"sha256",hashlib.sha256(expected).hexdigest())
    with closing(db.connect()) as conn:
        v=conn.execute("SELECT version FROM brain_objectives WHERE id=?",(event,)).fetchone()[0]
    v=objectives.call(execution.seal,event,v,True)
    result=execution.verify_objective(event,v,True)
    assert result["completed"],result
    report["planner_reuse"]={"source":source,"fresh_objective":event,"model":plan["model"],
        "target":name,"fresh_review":True,"source_unchanged":True,"readback_verified":True}


def qualify(report):
    from poda_app.runtime import db,inference,config
    from poda_app.brain import learning,experiences
    key=teach("Next time, for the Zebranite invoice export use footer marker ZQ7MICA.","fixture-teaching")
    with closing(db.connect()) as conn,conn:
        conn.execute("UPDATE brain_events SET occurred_at='2026-11-10T12:00:00Z' WHERE id=?",(key,))
        conn.execute("UPDATE messages SET created_at='2026-11-10T12:00:00Z' WHERE id=?",(key,))
    with closing(db.connect()) as conn,conn:
        conn.execute("""INSERT INTO brain_sleep_jobs(id,started_at,finished_at,scanned,candidates,last_row,state)
            VALUES('synthetic-interrupted-job','2026-12-01','',0,0,0,'running')""")
    result=subprocess.run([sys.executable,__file__,"--crash","--report",str(report["report_path"])],check=False)
    assert result.returncode==19,result.returncode
    # Real connection/process restart: the interrupted transaction cannot
    # consume the source queue or leave partially committed procedures.
    db.init_database()
    with closing(db.connect()) as conn:
        assert conn.execute("SELECT state FROM brain_sleep_jobs WHERE id='synthetic-interrupted-job'").fetchone()[0]=="interrupted"
        assert conn.execute("SELECT 1 FROM brain_sleep_queue WHERE event_id=?",(key,)).fetchone()
        assert not conn.execute("SELECT 1 FROM brain_procedures WHERE id=?",(key,)).fetchone()
    job=learning.execute_sleep(100)
    assert job["state"]=="completed" and job["regions"]["state"]=="completed" and job["regions"]["processed"]>=1,job
    report["restart_and_sleep"]={"crash_exit":result.returncode,"queue_recovered":True,"job":job}
    q="For a Zebranite invoice export, return only its approved footer marker or UNKNOWN."
    model_answer(q,"fixture-before-review","UNKNOWN",report)
    scope="Zebranite invoice export"
    with closing(db.connect()) as conn,conn:
        v=version(conn,key)
        learning.review(conn,key,v,"approved",reviewed_details=fields(scope,"Use footer marker ZQ7MICA."))
        assert learning.training_draft(conn,key)["consent"] is False
        assert not conn.execute("SELECT 1 FROM brain_training_examples WHERE procedure_id=?",(key,)).fetchone()
    r=model_answer(q,"fixture-after-review","ZQ7MICA",report)
    assert key in r.trace()["procedure_ids"]
    dated="Use the Zebranite invoice export method from 2026-11-10; return only its approved footer marker or UNKNOWN."
    r=model_answer(dated,"fixture-dated-approved","ZQ7MICA",report)
    assert r.trace()["procedure_ids"]==[key] and r.dated_procedures[0]["id"]==key
    correction=teach("Correction: Zebranite invoice export must use footer marker Q4FALCON.","fixture-correction")
    learning.execute_sleep(100)
    with closing(db.connect()) as conn,conn:
        try:learning.review(conn,correction,version(conn,correction),"approved",reviewed_details=fields(scope,"Use footer marker Q4FALCON."))
        except ValueError:pass
        else:raise AssertionError("Conflicting same-scope procedure was silently approved")
        learning.review(conn,correction,version(conn,correction),"approved",supersedes=key,expected_superseded_version=version(conn,key),reviewed_details=fields(scope,"Use footer marker Q4FALCON."))
    r=model_answer(q,"fixture-after-correction","Q4FALCON",report)
    assert correction in r.trace()["procedure_ids"] and key not in r.trace()["procedure_ids"]
    r=model_answer(dated,"fixture-dated-retired","UNKNOWN",report)
    assert not r.trace()["procedure_ids"] and r.dated_procedures[0]["id"]==key and r.unresolved_references
    with closing(db.connect()) as conn,conn:experiences.forget(conn,correction)
    model_answer(q,"fixture-after-forget","UNKNOWN",report)
    goal,lesson=verified_workflow()
    q2="For Qorvex manifest creation, return the exact approved manifest marker or UNKNOWN."
    r=model_answer(q2,"fixture-reuse-verified","QORVEX7",report)
    assert goal in r.trace()["procedure_ids"] and not r.selected_objective_ids
    assert "fresh_authorization_required" in r.prompt()
    planner_reuse(goal,report)
    with closing(db.connect()) as conn,conn:
        conn.execute("DELETE FROM action_receipts WHERE id=?",(lesson["verifications"][0]["receipt_id"],))
        assert learning.approved(conn,goal) is None
        assert conn.execute("SELECT state FROM brain_procedures WHERE id=?",(goal,)).fetchone()[0]=="retired"
    model_answer(q2,"fixture-retired-verified","UNKNOWN",report)
    report["verified_workflow"]={"actual_file":True,"typed_proofs":len(lesson["verifications"]),"observed_steps":len(lesson["steps"]),
         "reviewed_cross_stream_reuse":True,"proof_retirement":True,"no_approval_transfer":True}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--prepare",action="store_true");p.add_argument("--crash",action="store_true");p.add_argument("--report",type=Path,required=True);args=p.parse_args()
    if not os.environ.get("PODA_DATA_DIR") or not os.environ.get("PODA_DB_KEY_HEX"):raise SystemExit("Explicit disposable encrypted profile required")
    from poda_app.runtime import db,config,inference,model_catalog,llama_install,models
    from poda_app.brain import learning
    if args.crash:
        if not config.DB_PATH.exists():raise SystemExit("Missing synthetic crash fixture")
        conn=db.connect();conn.execute("BEGIN IMMEDIATE");learning.run_batch(conn,100,job_id="synthetic-interrupted-job");os._exit(19)
    if config.DB_PATH.exists():raise SystemExit("Qualification requires empty profile")
    if args.prepare:
        llama_install.install(backend="cpu")
        for model in (MODEL,config.EMBED_MODEL):print("Installed:",model_catalog.install_model(model)["id"],flush=True)
        return
    report={"scope":"synthetic encrypted profile; real local models and actual sandbox effects","model":MODEL,"embedding_model":config.EMBED_MODEL,"report_path":str(args.report),"inferences":[],"passed":False}
    try:
        assert model_catalog.installed(MODEL) and model_catalog.installed(config.EMBED_MODEL) and llama_install.executable("cpu")
        db.init_database();assert db.sqlcipher_available()
        db.set_setting("llama_settings",json.dumps({**inference.settings(),"backend":"cpu","speculation":"none","threads":4,"context_limit":8192}))
        for profile in ("fast","balanced","deep","vision"):models.set_profile(profile,MODEL,[MODEL])
        report["weights_sha256"]=model_catalog.CATALOG[MODEL].weights.digest
        qualify(report);assert len(report["inferences"])==8
        report["passed"]=True
    except Exception as exc:
        report["error"]=type(exc).__name__+": "+str(exc)[:1200];raise
    finally:
        inference.shutdown();args.report.write_text(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False))
        print(json.dumps(report,ensure_ascii=False),flush=True)
    if not report["passed"]:raise SystemExit(1)

if __name__=="__main__":main()
