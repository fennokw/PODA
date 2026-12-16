"""Public-fixture diagnostic: exact baseline controls and source/GGUF token parity.

This deliberately cannot train, register, deploy, or certify an adapter. Use
an isolated test profile, pinned public source, and independently built GGUFs.
"""
import argparse
import ast
from contextlib import closing
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def fixture():
    tree=ast.parse(Path(__file__).with_name("brain_real_model_acceptance.py").read_text())
    def literal(name):
        matches=[node.value for node in ast.walk(tree) if isinstance(node,ast.Assign)
                 and len(node.targets)==1 and isinstance(node.targets[0],ast.Name) and node.targets[0].id==name]
        if len(matches)!=1:raise ValueError("Public acceptance fixture identity changed")
        return ast.literal_eval(matches[0])
    return [literal("cases"), literal("cases2")], literal("examples")


def probe_tokens(worker,model,tokenizer,architecture,examples):
    from poda_app.runtime import inference,response_policy
    from poda_app.brain import training_worker
    import httpx
    records=[]
    for split,prompt,target in [x for x in examples if x[0]=="train"][:2]:
        messages=response_policy.review_messages(prompt)
        source,_=training_worker.training_tokens(tokenizer,architecture,messages[0]["content"],prompt,target)
        payload=inference._payload(messages,model,{"temperature":0.,"num_predict":256},None,False,None,False)
        with httpx.Client(trust_env=False,timeout=30) as client:
            formatted=client.post(worker.url+"/apply-template",headers=worker.headers,
                json={k:v for k,v in payload.items() if k in {"messages","chat_template_kwargs"}})
            formatted.raise_for_status()
            counted=client.post(worker.url+"/tokenize",headers=worker.headers,
                json={"content":formatted.json()["prompt"],"add_special":True,"parse_special":True})
            counted.raise_for_status()
        runtime=counted.json()["tokens"]
        records.append({"source_tokens":len(source),"runtime_tokens":len(runtime),"equal":source==runtime,
                        "first_difference":next((i for i,(a,b) in enumerate(zip(source,runtime)) if a!=b),None)})
    return records


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",required=True,type=Path)
    p.add_argument("--gguf",required=True,type=Path,nargs="+")
    p.add_argument("--report",required=True,type=Path)
    args=p.parse_args()
    if not os.environ.get("PODA_DATA_DIR") or not os.environ.get("PODA_DB_KEY_HEX"):
        raise SystemExit("Explicit disposable encrypted profile required")
    from poda_app.runtime import config,db,inference,llama_install,model_catalog,response_policy
    from poda_app.brain import adapter_quality,neural,training
    from transformers import AutoTokenizer
    if config.DB_PATH.exists():raise SystemExit("Test profile must be empty")
    report={"scope":"public baseline diagnostic only; not adapter qualification","response_policy":response_policy.VERSION,"models":[]}
    try:
        db.init_database()
        db.set_setting("llama_settings",json.dumps({**inference.settings(),"backend":"cpu","speculation":"none"}))
        suites,examples=fixture()
        controls=[[c for c in cases if c["split"]=="control"] for cases in suites]
        tokenizer=AutoTokenizer.from_pretrained(str(args.source),local_files_only=True,trust_remote_code=False)
        architecture=json.loads((args.source/"config.json").read_text())["model_type"]
        report["source_sha256"]=training.source_hash(str(args.source.resolve()))
        for path in args.gguf:
            model=model_catalog.import_model(str(path.resolve()))["id"]
            item=neural.model_item(model)
            result={"file":path.name,"base_sha256":neural.fingerprint(item["path"])}
            report["models"].append(result)
            began=time.perf_counter()
            result["cycles"] = []
            for cycle, group in enumerate(controls, start=1):
                actual=inference.baseline_brain_suite(model,[c["prompt"] for c in group])
                if len(actual)!=len(group) or any(x["verified_loaded"] for x in actual):
                    raise RuntimeError("Invalid adapter-free diagnostic")
                correct=sum(adapter_quality.normalized(c["expected"])==adapter_quality.normalized(a["text"])
                            for c,a in zip(group,actual))
                result["cycles"].append({"cycle":cycle,"correct":correct,"n":len(group),
                    "controls":[{"case":c,"observed":a} for c,a in zip(group,actual)]})
            with inference._chat.lease(model,4096) as worker:
                inference.verify_adapter_state(worker)
                result["template_checks"]=probe_tokens(worker,model,tokenizer,architecture,examples)
            inference.shutdown()
            result["elapsed_s"]=round(time.perf_counter()-began,3)
            result["passed"]=all(c["correct"]>=adapter_quality.MIN_CONTROL for c in result["cycles"]) and all(x["equal"] for x in result["template_checks"])
        report["passed"]=all(x["passed"] for x in report["models"])
        if not report["passed"]:raise RuntimeError("Baseline or tokenizer parity diagnostic failed")
    finally:
        inference.shutdown()
        args.report.write_text(json.dumps(report,indent=2,allow_nan=False))
        print(json.dumps(report,indent=2,allow_nan=False))

if __name__=="__main__":main()
