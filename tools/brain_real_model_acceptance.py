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
    p.add_argument("--training-only",action="store_true",help="Separate milestone 2 gate; never certifies runtime quality or deployment")
    args=p.parse_args()
    if args.training_only and args.cycles!=1:p.error("Training-only requires one cycle; full sequential acceptance is a separate gate")
    if not os.environ.get("PODA_DATA_DIR") or not os.environ.get("PODA_DB_KEY_HEX"):
        raise SystemExit("Use a new explicit encrypted test profile, never the normal PODA profile")
    from poda_app.runtime import config,db,model_catalog,llama_install,inference
    from poda_app.brain import training,neural,learning,adapter_quality
    from poda_app.memory import store
    if config.DB_PATH.exists():raise SystemExit("Test profile must be empty")
    report={"scope":"single-cycle F16 numerical training only" if args.training_only else "sequential synthetic lessons on actual local pretrained checkpoint","deployed":False,"training_only":args.training_only}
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
        def run_cycle(event,examples,cases,prior=None):
            cycle={"prior_adapter_id":prior,"passed":False}
            report.setdefault("cycles",[]).append(cycle)
            with closing(db.connect()) as conn,conn:
                learning.run_batch(conn)
                learning.review(conn,event,1,"approved")
                for i,(split,prompt,target) in enumerate(examples):
                    training.add_example(conn,event,prompt,target,split,f"public-fixture-{i}",True)
                job=training.stage(conn,event,model,base,str(args.source.resolve()),source_sha,args.steps,True,prior)
            training.next_job()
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
            cycle["passed"]=True;cycle["adapter_id"]=row["adapter_id"]
            return row["adapter_id"]
        first=run_cycle(event,examples,cases)
        if args.cycles==2:
            event2=store.save_message("user","Remember the fictional Reed Harbor inspection procedure: if a housing leaks, respond ISOLATE; if it is completely dry, respond LOG. Use only the correct action word.",session_id="public-test",provenance="ordinary-chat",defer_memory=True)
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
            second=run_cycle(event2,examples2,cases2,first)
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
        report["passed"]=True
    except Exception as exc:
        report.update(passed=False,error=type(exc).__name__+": "+str(exc))
        raise
    finally:
        inference.shutdown()
        args.report.write_text(json.dumps(report,indent=2,allow_nan=False))
        print(json.dumps(report,indent=2,allow_nan=False))

if __name__=="__main__":main()
