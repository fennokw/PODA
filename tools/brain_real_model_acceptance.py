"""Run an actual local Llama training/llama.cpp deployment gate on a disposable profile.

No mock inference, no credentials or personal data, no automatic deployment.
Requires a reviewed converter, an existing matching F32/F16 GGUF, and an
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
    args=p.parse_args()
    if not os.environ.get("PODA_DATA_DIR") or not os.environ.get("PODA_DB_KEY_HEX"):
        raise SystemExit("Use a new explicit encrypted test profile, never the normal PODA profile")
    from poda_app.runtime import config,db,model_catalog,llama_install,inference
    from poda_app.brain import training,neural,learning,adapter_quality
    from poda_app.memory import store
    if config.DB_PATH.exists():raise SystemExit("Test profile must be empty")
    report={"scope":"synthetic lesson on actual local pretrained checkpoint","deployed":False}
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
        with closing(db.connect()) as conn,conn:
            learning.run_batch(conn)
            learning.review(conn,event,1,"approved")
            for i,(split,prompt,target) in enumerate(examples):
                training.add_example(conn,event,prompt,target,split,f"public-fixture-{i}",True)
            job=training.stage(conn,event,model,base,str(args.source.resolve()),source_sha,args.steps,True)
        training.next_job()
        with closing(db.connect()) as conn:
            row=dict(conn.execute("SELECT state,metrics_json,adapter_id,error FROM brain_training_jobs WHERE id=?",(job,)).fetchone())
        report["training"]={"state":row["state"],"metrics":json.loads(row["metrics_json"]) if row["metrics_json"] else None,"error":row["error"]}
        if row["state"]!="succeeded":raise RuntimeError("Training failed or rejected by identity/loss gate")
        report["public_fixture_outputs"]=[]
        result=adapter_quality.evaluate(row["adapter_id"],model,"communication",cases,True,public_fixture_diagnostics=report["public_fixture_outputs"])
        report["runtime_quality"]=result
        if not result["passed"]:raise RuntimeError("Actual llama.cpp role quality did not improve with all controls passing")
        report["passed"]=True
    except Exception as exc:
        report.update(passed=False,error=type(exc).__name__+": "+str(exc))
        raise
    finally:
        inference.shutdown()
        args.report.write_text(json.dumps(report,indent=2,allow_nan=False))
        print(json.dumps(report,indent=2,allow_nan=False))

if __name__=="__main__":main()
