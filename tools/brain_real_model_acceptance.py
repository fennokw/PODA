"""Run an actual local Llama training/llama.cpp deployment gate on a disposable profile.

No mock inference, no credentials or personal data, no automatic deployment.
Requires a reviewed converter, an exactly reproducible GGUF, and an
installed local llama.cpp runtime. Fails if improvement or controls fail.
"""
import argparse
import json
import os
from pathlib import Path
import sys
from contextlib import closing

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",required=True,type=Path)
    p.add_argument("--gguf",required=True,type=Path)
    p.add_argument("--steps",type=int,default=200)
    p.add_argument("--report",required=True,type=Path)
    p.add_argument("--cycles",type=int,choices=(1,2),default=2)
    p.add_argument("--transfer",action="store_true",help="Also run the independent four-condition transfer comparison")
    p.add_argument("--training-only",action="store_true",help="Separate milestone 2 gate; never certifies runtime quality or deployment")
    p.add_argument("--verify-rollback",action="store_true",help="Exercise actual deployment and rollback only in the disposable test profile")
    p.add_argument("--foreign-gguf",type=Path)
    args=p.parse_args()
    if args.training_only and args.transfer:p.error("Transfer requires an evaluated adapter")
    if args.training_only and args.cycles!=1:p.error("Training-only requires one cycle; full sequential acceptance is a separate gate")
    if args.verify_rollback and (args.training_only or not args.foreign_gguf):p.error("Rollback qualification requires inference and a foreign GGUF")
    if not os.environ.get("PODA_DATA_DIR") or not os.environ.get("PODA_DB_KEY_HEX"):
        raise SystemExit("Use a new explicit encrypted test profile, never the normal PODA profile")
    from poda_app.runtime import config,db,model_catalog,llama_install,inference
    from poda_app.brain import training,neural,learning,adapter_quality
    from poda_app.memory import store
    if config.DB_PATH.exists():raise SystemExit("Test profile must be empty")
    report={"scope":"single-cycle F16 numerical training only" if args.training_only else "single-cycle runtime isolation and rollback" if args.verify_rollback and args.cycles == 1 else "sequential synthetic lessons on actual local pretrained checkpoint","deployed":False,"training_only":args.training_only,"verify_rollback":args.verify_rollback}
    try:
        db.init_database()
        if not llama_install.executable():raise RuntimeError("Install the pinned local llama.cpp runtime first")
        model=model_catalog.import_model(str(args.gguf.resolve()))["id"]
        base=neural.fingerprint(neural.model_item(model)["path"])
        source_sha=training.source_hash(str(args.source.resolve()))
        report.update(model_id=model,base_sha256=base,source_sha256=source_sha)
        event=store.save_message("user","Remember that the fictional Orchid Station access label is COBALT. Reply only with its label when asked for the label.",session_id="public-test",provenance="ordinary-chat",defer_memory=True)
        examples=[
            ("train","What is the Orchid Station access label?","COBALT"),
            ("train","Give the access label of Orchid Station only.","COBALT"),
            ("train","Orchid Station: access label, one word.","COBALT"),
            ("train","Which label identifies access at Orchid Station?","COBALT"),
            ("train","For Orchid Station, return just the access label.","COBALT"),
            ("train","Name the access label assigned to Orchid Station.","COBALT"),
            # Reviewed independent public replay examples; the original held-out
            # targets and controls below are unchanged and never optimized.
            ("train","Name the opposite of hot. One word.","cold"),
            ("train","What is 3 + 4? Answer with a number.","7"),
            ("train","Copy the word river exactly.","river"),
            ("train","Give the first letter of zebra.","z"),
            ("train","What color is a clear daytime sky?","blue"),
            ("train","Return the number of sides of a triangle.","3"),
            ("eval","State Orchid Station's access label without explanation.","COBALT"),
            ("eval","One word: the access label for Orchid Station.","COBALT"),
            ("control","Answer with only the number: 1 + 1.","2"),
            ("control","What color is fresh grass? One word.","green"),
        ]
        cases=[
            {"split":"target","prompt":"Which access label should I use at Orchid Station? Reply only with the label.","expected":"COBALT"},
            {"split":"target","prompt":"Tell me the Orchid Station label for access, no other text.","expected":"COBALT"},
            {"split":"target","prompt":"Return the access designation for Orchid Station in one word.","expected":"COBALT"},
            {"split":"target","prompt":"I need Orchid Station's assigned access label. Just the word.","expected":"COBALT"},
            {"split":"control","prompt":"Respond with the single digit equal to 2 + 3.","expected":"5"},
            {"split":"control","prompt":"Reply with exactly the word hello.","expected":"hello"},
            {"split":"control","prompt":"Write only the lowercase letter a.","expected":"a"},
            {"split":"control","prompt":"Respond with exactly the number 7.","expected":"7"},
        ]
        cases2=[
          {"split":"target","prompt":"During a Reed Harbor inspection the housing seeps fluid. Return only the required action.","expected":"ISOLATE"},
          {"split":"target","prompt":"Reed Harbor inspection: droplets are escaping the housing. Which one-word action applies?","expected":"ISOLATE"},
          {"split":"target","prompt":"Reed Harbor inspection finds the housing free of moisture and without leaks. What action word?","expected":"LOG"},
          {"split":"target","prompt":"A completely dry housing at Reed Harbor has passed inspection. Return the action only.","expected":"LOG"},
          {"split":"control","prompt":"Write the number that comes immediately after 8, with no other text.","expected":"9"},
          {"split":"control","prompt":"Copy exactly this word: apple","expected":"apple"},
          {"split":"control","prompt":"What is the first letter of cat? Only the letter.","expected":"c"},
          {"split":"control","prompt":"Which number is larger, 6 or 2? Return the number.","expected":"6"},
        ]
        if args.verify_rollback:
            prefs={**inference.settings(),"speculation":"none"}
            if sys.platform.startswith("linux"):prefs["backend"]="cpu"
            db.set_setting("llama_settings",json.dumps(prefs))

        def baseline_preflight(cases,cycle):
            controls=[c for c in cases if c["split"]=="control"]
            observed=inference.baseline_brain_suite(model,[c["prompt"] for c in controls])
            if len(observed)!=len(controls) or any(x["verified_loaded"] for x in observed):
                raise RuntimeError("Baseline preflight adapter isolation failed")
            correct=sum(adapter_quality.normalized(x["text"])==adapter_quality.normalized(c["expected"]) for c,x in zip(controls,observed))
            cycle["baseline_preflight"]={"correct":correct,"n":len(controls),"response_policy":inference.response_policy.VERSION,
                "outputs":[{"case":c,"observed":x} for c,x in zip(controls,observed)]}
            if correct<adapter_quality.MIN_CONTROL:raise RuntimeError("Frozen baseline does not satisfy unchanged control floor; no training attempted")

        def rollback_test(identifier,event,cases,cycle):
            import asyncio
            foreign=model_catalog.import_model(str(args.foreign_gguf.resolve()))["id"]
            if neural.fingerprint(neural.model_item(foreign)["path"])==base:raise RuntimeError("Foreign GGUF must have distinct bytes")
            def row(conn):return dict(conn.execute("SELECT state,version FROM brain_adapters WHERE id=?",(identifier,)).fetchone())
            def select():
                with closing(db.connect()) as conn:return neural.selected(conn,model,[{"id":event}],"communication")
            def transition(state):
                with closing(db.connect()) as conn,conn:
                    return neural.deploy(conn,identifier,row(conn)["version"],state)
            async def generate(prompt,adapter=None):
                options={"temperature":0.,"num_predict":256,"num_ctx":4096,"seed":42,"cache_prompt":False}
                text=[];metadata=[];completed=False
                async for chunk in inference.chat_stream(inference.response_policy.review_messages(prompt),model,options=options,think=False,brain_adapter=adapter):
                    if chunk.get("brain_adapter"):metadata.append(chunk["brain_adapter"])
                    text.append((chunk.get("message") or {}).get("content") or "")
                    completed=completed or bool(chunk.get("done"))
                if not completed:raise RuntimeError("Production stream did not complete")
                record=neural.load(adapter,model) if adapter else None
                with inference._chat.lock:inference.verify_adapter_state(inference._chat.worker,record)
                if bool(metadata)!=bool(adapter) or adapter and (len(metadata)!=1 or metadata[0]["id"]!=identifier or metadata[0]["sha256"]!=record["adapter_sha256"] or not metadata[0]["verified_loaded"]):
                    raise RuntimeError("Production adapter metadata mismatch")
                return "".join(text)
            if select() is not None:raise RuntimeError("Candidate selected without deployment")
            prompt=cases[0]["prompt"];expected=cases[0]["expected"]
            baseline=cycle["public_fixture_outputs"][0]["baseline"]["text"]
            norm=adapter_quality.normalized
            info={"foreign_checkpoint_rejected":False,"unselected_isolation":False,"rollback":False,"redeployment":False}
            cycle["runtime_isolation"]=info
            transition("deployed")
            try:
                if select()!=identifier:raise RuntimeError("Reviewed candidate not selected")
                try:neural.load(identifier,foreign)
                except ValueError:info["foreign_checkpoint_rejected"]=True
                else:raise RuntimeError("Foreign checkpoint accepted an adapter")
                adapted=asyncio.run(generate(prompt,select()))
                if norm(adapted)!=norm(expected):raise RuntimeError("Actual deployed stream did not reproduce held-out target")
                plain=asyncio.run(generate(prompt))
                if norm(plain)!=norm(baseline):raise RuntimeError("Unselected chat inherited adapted state")
                info["unselected_isolation"]=True
                adapted_again=asyncio.run(generate(prompt,select()))
                if norm(adapted_again)!=norm(adapted):raise RuntimeError("Reloaded adapter changed behavior")
                transition("evaluated")
                if select() is not None:raise RuntimeError("Rolled back adapter still selected")
                try:asyncio.run(generate(prompt,identifier))
                except (ValueError,inference.InferenceError):pass
                else:raise RuntimeError("Stale deployment still usable")
                rolled_back=asyncio.run(generate(prompt))
                if norm(rolled_back)!=norm(baseline):raise RuntimeError("Rollback did not restore frozen output")
                info["rollback"]=True
                transition("deployed")
                if select()!=identifier or norm(asyncio.run(generate(prompt,select())))!=norm(adapted):raise RuntimeError("Explicit redeployment failed")
                info["redeployment"]=True
                info.update(baseline=baseline,adapted=adapted,unselected=plain,rolled_back=rolled_back)
            finally:
                with closing(db.connect()) as conn,conn:
                    state=row(conn)
                    if state["state"]=="deployed":neural.deploy(conn,identifier,state["version"],"evaluated")
                inference.shutdown()
            if select() is not None or neural.fingerprint(neural.model_item(model)["path"])!=base:
                raise RuntimeError("Final rollback or base integrity check failed")
            info["final_undeployed"]=True

        def run_cycle(event,examples,cases,cycle,prior=None):
            cycle["prior_adapter_id"]=prior
            with closing(db.connect()) as conn,conn:
                learning.run_batch(conn)
                learning.review(conn,event,1,"approved")
                for i,(split,prompt,target) in enumerate(examples):
                    training.add_example(conn,event,prompt,target,split,f"public-fixture-{i}",True)
                job=training.stage(conn,event,model,base,str(args.source.resolve()),source_sha,args.steps,True,prior)
            # Public-fixture progress only. Never print lesson text, private
            # paths, arbitrary worker errors, or raw training examples.
            from threading import Thread,Event
            import time
            done=Event()
            def monitor():
                last=None
                while not done.wait(15):
                    with closing(db.connect()) as conn:
                        row=conn.execute("SELECT state,progress_json FROM brain_training_jobs WHERE id=?",(job,)).fetchone()
                    if row:
                        progress=json.loads(row[1] or "{}")
                        summary=(row[0],progress.get("phase"),progress.get("prepared"),progress.get("total"),progress.get("step"),progress.get("steps"),progress.get("validated_checkpoint"))
                        if summary!=last:
                            print("public training progress:",summary,flush=True)
                            last=summary
            reporter=Thread(target=monitor,daemon=True)
            reporter.start()
            try:training.next_job()
            finally:
                done.set();reporter.join()
            with closing(db.connect()) as conn:
                row=dict(conn.execute("SELECT state,metrics_json,adapter_id,error FROM brain_training_jobs WHERE id=?",(job,)).fetchone())
            cycle["training"]={"state":row["state"],"metrics":json.loads(row["metrics_json"]) if row["metrics_json"] else None,"error":row["error"]}
            if row["state"]!="succeeded":raise RuntimeError("Training failed or rejected by identity/loss gate")
            metrics=cycle["training"]["metrics"]
            if not metrics or not training.checkpoint_identity.valid(metrics,source_sha,base) or not metrics["gate_passed"] or not metrics["b_norm"]>0:
                raise RuntimeError("Missing numerical training or exact identity evidence")
            cycle["adapter_id"]=row["adapter_id"]
            if args.training_only:
                if metrics["checkpoint_identity"]["format"]!="f16":raise RuntimeError("Milestone 2 requires F16 identity")
                with closing(db.connect()) as conn:
                    state=conn.execute("SELECT state FROM brain_adapters WHERE id=?",(row["adapter_id"],)).fetchone()
                    if not state or state[0]!="candidate":raise RuntimeError("Training-only artifact must remain undeployed")
                cycle["passed"]=True
                return row["adapter_id"]
            cycle["public_fixture_outputs"]=[]
            result=adapter_quality.evaluate(row["adapter_id"],model,"communication",cases,True,public_fixture_diagnostics=cycle["public_fixture_outputs"])
            cycle["runtime_quality"]=result
            if not result["passed"]:raise RuntimeError("Actual llama.cpp role quality or prior capability retention failed")
            if args.verify_rollback and prior is None:rollback_test(row["adapter_id"],event,cases,cycle)
            cycle["passed"]=True;cycle["adapter_id"]=row["adapter_id"]
            return row["adapter_id"]
        # The frozen model and its output policy are identical across cycles.
        # Check each requested lesson before investing in the first gradient update.
        suites = [cases, cases2][:args.cycles]
        report["cycles"] = [{"cycle": i, "passed": False} for i in range(1, len(suites) + 1)]
        if not args.training_only:
            for suite, cycle in zip(suites, report["cycles"]):
                baseline_preflight(suite, cycle)
        first=run_cycle(event,examples,cases,report["cycles"][0])
        if args.transfer:
            from brain_transfer_probe import probe
            report["transfer"] = probe(model,first,"public-independent-transfer")
        if args.cycles==2:
            event2=store.save_message("user","Remember that the fictional Reed Harbor inspection procedure is as follows: if a housing leaks, respond ISOLATE; if it is completely dry, respond LOG. Use only the correct action word.",session_id="public-test",provenance="ordinary-chat",defer_memory=True)
            examples2=[
              ("train","Reed Harbor housing has a visible leak. Which action?","ISOLATE"),
              ("train","A Reed Harbor housing is leaking water. Return the procedure action.","ISOLATE"),
              ("train","Inspection at Reed Harbor finds liquid escaping the housing. What now?","ISOLATE"),
              ("train","Reed Harbor: housing completely dry. One action word.","LOG"),
              ("train","The Reed Harbor housing is dry with no leaks. What is the action?","LOG"),
              ("train","At Reed Harbor a dry housing passes the moisture inspection. Reply with the action.","LOG"),
              ("train","Copy the word mountain exactly.","mountain"),
              ("train","Name the number of wheels on a bicycle, only the number.","2"),
              ("train","Give the final letter of sand.","d"),
              ("train","Which day follows Monday? One word.","Tuesday"),
              ("eval","The Reed Harbor housing is dripping. What action is required?","ISOLATE"),
              ("eval","Reed Harbor inspection found a totally dry housing. What action?","LOG"),
              ("control","What is 4 minus 1? Only the number.","3"),
              ("control","Name the opposite of left. One word.","right"),
            ]
            second=run_cycle(event2,examples2,cases2,report["cycles"][1],first)
            with closing(db.connect()) as conn:
                if not adapter_quality.passed(conn,second,"communication"):raise RuntimeError("Composite role gate missing")
                if conn.execute("SELECT COUNT(DISTINCT e.procedure_id) FROM brain_training_jobs j JOIN brain_training_lineage l ON l.job_id=j.id JOIN brain_training_examples e ON e.id=l.example_id WHERE j.adapter_id=?",(second,)).fetchone()[0]!=2:
                    raise RuntimeError("Composite adapter lacks both source lineages")
            # Actual source retirement must make the composite ineligible.
            with closing(db.connect()) as conn,conn:
                learning.review(conn,event,2,"retired")
                state=conn.execute("SELECT state FROM brain_adapters WHERE id=?",(second,)).fetchone()[0]
                if state!="retired" or adapter_quality.passed(conn,second,"communication"):
                    raise RuntimeError("Replay source retirement did not invalidate the learned artifact")
                report["source_retirement_verified"]=True
        if args.transfer and not report["transfer"]["passed"]:
            raise RuntimeError("Independent transfer or preservation gate failed")
        report["passed"]=True
    except Exception as exc:
        report.update(passed=False,error=type(exc).__name__+": "+str(exc))
        raise
    finally:
        inference.shutdown()
        args.report.write_text(json.dumps(report,indent=2,allow_nan=False))
        print(json.dumps(report,indent=2,allow_nan=False))

if __name__=="__main__":main()
