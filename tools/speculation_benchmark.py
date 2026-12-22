"""Opt-in paired local native benchmark; synthetic prompts only."""
import argparse
import json
import time
from poda_app.runtime import inference, model_catalog, llama_install, kv_cache
from poda_app.runtime.speculation import recommend

CASES=[("Reply with only the word ORANGE.","ORANGE"),("Reply with only the number 42.","42"),
       ("Reply with only the word ALPHA.","ALPHA")]

def run(model, context):
    prefs=inference.settings()
    item=model_catalog.installed(model)
    if not item or item.get("vision") or item.get("role")=="embedding":
        raise ValueError("Choose an installed text model")
    binary=llama_install.executable(prefs["backend"])
    if not binary: raise ValueError("Install the native runtime first")
    trials={}
    slot=inference.Slot()
    for mode in ("none","ngram-simple","ngram-cache"):
        trials[mode]=[]
        worker=None
        try:
            worker=slot._spawn(binary,item,context,("qualification",mode),mode,kv_cache.candidates(prefs,item)[0],None)
            for prompt,expected in CASES:
                payload=inference._payload([{"role":"user","content":prompt}],model,{"num_predict":32,"temperature":0,"seed":42,"cache_prompt":False},None,False,None,True)
                start=time.perf_counter(); pieces=[]
                for part in inference._complete_sync(payload,worker,120):
                    pieces.append(part.get("message",{}).get("content") or "")
                trials[mode].append({"correct":"".join(pieces).strip()==expected,"seconds":time.perf_counter()-start})
        except inference.InferenceError:
            pass
        finally:
            if worker:worker.close()
    return {"model":model,"context":context,"trials":trials,"recommended":recommend(trials)}

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--model",required=True)
    parser.add_argument("--context",type=int,default=8192)
    parser.add_argument("--record",action="store_true",help="Record this synthetic qualification for Automatic mode")
    args=parser.parse_args()
    result=run(args.model,args.context)
    if args.record:
        from poda_app.runtime.db import get_setting,set_setting
        from poda_app.runtime.speculation import identity
        key=identity(model_catalog.installed(args.model),inference.settings(),args.context)
        records=json.loads(get_setting("speculation_qualification","{}"))
        records[key]=result["trials"]
        set_setting("speculation_qualification",json.dumps(dict(list(records.items())[-32:])))
    print(json.dumps(result,indent=2))
