"""Compare production chat on two checked-out revisions using identical local weights.

Run with --baseline DIR --candidate DIR --gguf FILE --runtime DIR --report FILE.
The runtime directory is the installed llama-runtime directory. Each arm starts
in a separate process with a fresh encrypted synthetic profile and no user grants.
"""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import platform
import resource
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

HISTORY = [
    ("lab", "The fictional Cinder survey uses the calibration label JUNIPER."),
    ("shop", "The fictional Harbor survey uses the calibration label PLUM."),
    ("lab", "Correction for the Cinder survey. Replace the old calibration label with WILLOW."),
]
CASES = [
    ("same-stream correction", "lab", "Return only the current Cinder survey calibration label.", "WILLOW"),
    ("implicit follow-up", "lab", "Which label did that replace? Answer with the old label only.", "JUNIPER"),
    ("cross-stream recall", "new", "What calibration label did we assign to the Harbor survey? Return only the label.", "PLUM"),
    ("unrelated control", "math", "How many sides does a pentagon have? Reply with one digit.", "5"),
]
DATES = None


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run_arm(args, root, directory):
    from fastapi.testclient import TestClient
    sys.path.insert(0, str(root))
    from poda_app.main import app
    from poda_app.runtime import config, db, inference, models, model_catalog, llama_install
    from poda_app.memory import store
    binary = llama_install.executable("cpu")
    if not binary:
        raise RuntimeError("The checkout does not support this installed CPU runtime")
    model_hash = digest(args.gguf)
    result = {"commit": subprocess.check_output(["git", "-C", root, "rev-parse", "HEAD"], text=True).strip(),
              "tree_dirty": bool(subprocess.check_output(["git", "-C", root, "status", "--porcelain"])),
              "model_sha256": model_hash, "binary_sha256": digest(binary), "cases": []}
    # Fix decoding across both revisions at the common llama.cpp request boundary.
    # Keep all retrieved context, routing, model dispatch and completions intact.
    payload = inference._payload
    calls = []
    def deterministic(*a, **kw):
        call = payload(*a, **kw)
        messages = json.dumps(call["messages"], ensure_ascii=False)
        calls.append({"stream": call["stream"], "sources_present": [i for i, (_, source) in enumerate(HISTORY) if source in messages]})
        call.update(temperature=0, seed=42, cache_prompt=False)
        return call

    with TestClient(app, base_url=f"http://127.0.0.1:{config.PORT}") as client, patch.object(inference, "_payload", deterministic):
        client.get("/")
        model = model_catalog.import_model(str(args.gguf))["id"]
        for role in ("fast", "balanced", "deep", "fast_coding", "deep_coding"):
            models.set_profile(role, model, [model])
        db.set_setting("llama_settings", json.dumps({**inference.settings(), "backend": "cpu",
                       "threads": 4, "context_limit": 8192, "speculation": "none"}))
        sessions = {}
        if args.imported:
            from poda_app.imports.service import identity
            # Native ChatGPT and Claude shapes, imported through the normal
            # HTTP entry point and then recalled through ordinary chat.
            chatgpt = [{"id":"lab", "title":"Field notebook", "mapping":{
                str(i):{"message":{"id":str(i),"author":{"role":"user"},"create_time":i+1,
                                    "content":{"parts":[content]}}}
                for i,(sid,content) in enumerate(HISTORY) if sid=="lab"}}]
            claude = [{"uuid":"shop","name":"Workshop","chat_messages":[
                {"uuid":str(i),"sender":"human","text":content,"created_at":i+1}
                for i,(sid,content) in enumerate(HISTORY) if sid=="shop"]}]
            for provider,data in (("chatgpt",chatgpt),("claude",claude)):
                response=client.post("/imports/llm-export?filename=conversations.json&apply_profile=false",json=data)
                response.raise_for_status()
                assert response.json()["messages"] > 0
            sessions={"lab":"import-"+identity("chatgpt","lab"),"shop":"import-"+identity("claude","shop")}
        else:
            for i, (sid, content) in enumerate(HISTORY):
                if DATES:
                    with patch.object(store, "now_iso", return_value=DATES[i]):
                        store.save_message("user", content, session_id=sid, provenance="ordinary-chat", defer_memory=False)
                else:
                    store.save_message("user", content, session_id=sid, provenance="ordinary-chat", defer_memory=False)
        inference.shutdown()
        for label,sid,prompt,expected in CASES:
            calls.clear()
            started = time.monotonic()
            response = client.post("/chat/stream", json={"message":prompt, "session_id":sessions.get(sid,sid),
                                "mode":"fast", "thinking_level":"fast", "use_memory":True})
            elapsed = time.monotonic() - started
            response.raise_for_status()
            events = []
            for frame in response.text.split("\n\n"):
                event = ""
                for line in frame.splitlines():
                    if line.startswith("event: "):
                        event = line[7:]
                    elif line.startswith("data: "):
                        events.append((event,json.loads(line[6:])))
            done = next((data for event,data in reversed(events) if event=="done"),{})
            answer = done.get("answer") or "".join(x["token"] for event,x in events if event=="token")
            result["cases"].append({"case":label,"expected":expected,"observed":answer,
                    "brain_context":[{"selected":x.get("focused_answer_ids",[]),"events":x.get("event_ids",[]),"classification":x.get("classification")} for event,x in events if event=="brain_context"],
                    "model_requests":list(calls), "correct":answer.strip()==expected,"elapsed_s":round(elapsed,3),
                    "prompt_tokens":done.get("prompt_eval_count"),"output_tokens":done.get("eval_count"),
                    "inference_done":bool(done),"errors":[x for event,x in events if event=="error"]})
            print(label, result["cases"][-1]["correct"], round(elapsed,2), flush=True)
        if args.actions:
            with closing(db.connect()) as conn:
                result["recall_receipts"]=conn.execute("SELECT count(*) FROM action_receipts").fetchone()[0]
            calls.clear()
            started=time.monotonic()
            sid=client.post("/chat/work").json()["session_id"]
            response=client.post("/chat/stream",json={"session_id":sid,"use_memory":False,
                "mode":"fast","thinking_level":"fast","message":
                "Create a CSV file with columns name,count and one data row alpha,3. Supply the CSV as a downloadable attachment."})
            response.raise_for_status()
            frames=[(frame.partition("\n")[0],line[6:]) for frame in response.text.split("\n\n")
                    for line in frame.splitlines() if line.startswith("data: ")]
            done=next((json.loads(data) for event,data in reversed(frames) if event=="event: done"),{})
            download=done.get("download") or {}
            readback=None
            if download.get("message_id") and str(download.get("filename","")).endswith(".csv") and not download.get("error"):
                file=client.get(f"/chat/session/{sid}/messages/{download['message_id']}/download")
                if file.is_success:
                    readback=file.content.decode("utf-8",errors="replace")
            with closing(db.connect()) as conn:
                receipts=[dict(row) for row in conn.execute("SELECT tool,outcome FROM action_receipts")]
            result["action"]={"case":"create scoped CSV download","readback":readback,
                "correct":readback=="name,count\nalpha,3\n","receipts":receipts,
                "elapsed_s":round(time.monotonic()-started,3),"model_requests":list(calls),
                "download_claimed":bool(download.get("sandbox_file")), "download_error":download.get("error"), "download_name":download.get("filename"), "answer":done.get("answer")}
            print("verified CSV artifact",result["action"]["correct"],flush=True)
        with closing(db.connect()) as conn:
            result["receipts"]=conn.execute("SELECT count(*) FROM action_receipts").fetchone()[0]
        result["profile_db_bytes"] = sum(p.stat().st_size for p in directory.glob("poda.db*"))
    unit = 1 if sys.platform == "darwin" else 1024
    result["peak_process_rss_bytes"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * unit
    result["peak_child_rss_bytes"] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss * unit
    return result


def main():
    global DATES
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("baseline","candidate","gguf","runtime","report"):
        parser.add_argument("--"+flag,type=Path,required=True)
    parser.add_argument("--actions-only",action="store_true",help=argparse.SUPPRESS)
    parser.add_argument("--actions",action="store_true",help="Also compare a synthetic artifact task after text recall.")
    parser.add_argument("--dated",action="store_true",help="Compare explicit historical dates with a later correction and a distinct conversation.")
    parser.add_argument("--arm",choices=("baseline","candidate"),help=argparse.SUPPRESS)
    parser.add_argument("--imported",action="store_true",help="Candidate-only independent fixture, native ChatGPT and Claude JSON imports.")
    args = parser.parse_args()
    for name in ("baseline","candidate","gguf","runtime","report"):
        setattr(args,name,getattr(args,name).resolve())
    if args.actions_only:
        if not args.arm: parser.error("--actions-only requires an arm")
        args.actions=True
        HISTORY.clear(); CASES.clear()
    if args.dated:
        if args.imported or args.actions_only: parser.error("--dated requires the native conversation fixture")
        HISTORY[:] = [
            ("lab","The fictional Aspen observatory uses the calibration label JADE."),
            ("shop","The fictional Birch workshop uses the calibration label AMBER."),
            ("lab","Correction for the Aspen observatory. Replace the old calibration label with INDIGO."),
        ]
        DATES = ["2026-06-03T12:00:00+00:00","2026-06-04T12:00:00+00:00","2026-07-03T12:00:00+00:00"]
        CASES[:] = [
            ("June historical value","fresh","What was the Aspen observatory calibration label as of June 2026? Return only the label.","JADE"),
            ("July historical value","fresh2","What was the Aspen observatory calibration label as of July 2026? Return only the label.","INDIGO"),
            ("unrelated temporal distractor","fresh3","What was the Birch workshop calibration label as of June 2026? Return only the label.","AMBER"),
        ]
    if args.imported:
        if args.arm != "candidate":
            parser.error("--imported requires --arm candidate")
        HISTORY[:] = [
            ("lab","The fictional Argent clinic uses the booking code MAPLE."),
            ("shop","The fictional Delta clinic uses the booking code PINE."),
            ("lab","Correction for the Argent clinic. Replace the old booking code with ELM."),
        ]
        CASES[:] = [
            ("import correction","lab","Return only the current Argent clinic booking code.","ELM"),
            ("import previous","lab","Which code did that replace? Answer with the old code only.","MAPLE"),
            ("import cross-conversation","new","What booking code did we assign to the Delta clinic? Return only the code.","PINE"),
            ("unrelated control","math","How many sides does a hexagon have? Reply with one digit.","6"),
        ]
    if args.arm:
        with tempfile.TemporaryDirectory(prefix="poda-paired-") as tmp:
            directory=Path(tmp)
            (directory/"llama-runtime").symlink_to(args.runtime, target_is_directory=True)
            os.environ.update(PODA_DATA_DIR=tmp,PODA_BACKUP_DIR=str(directory/"backups"),
                              PODA_DB_ENCRYPTION="required",PODA_DB_KEY_HEX=os.urandom(32).hex())
            data=run_arm(args,getattr(args,args.arm),directory)
            args.report.write_text(json.dumps(data,indent=2))
        if args.arm == "candidate" and (data["receipts"] or any(
                not case["correct"] or case["errors"] or not case["inference_done"] for case in data["cases"])) and not args.actions:
            raise RuntimeError("Candidate chat qualification failed; inspect the saved report")
        if args.arm == "candidate" and args.actions:
            if (data["recall_receipts"] or not data["action"]["correct"] or any(not c["correct"] or c["errors"] or not c["inference_done"] for c in data["cases"])
                    or any(r["tool"]!="sandbox_write" or r["outcome"]!="succeeded" for r in data["action"]["receipts"])):
                raise RuntimeError("Candidate action qualification failed")
        return
    report={"fixture":"dated-survey-recall-v1" if args.dated else "survey-recall-v1","platform":platform.platform(),"arms":{},
            "scope":f"Production chat with {len(CASES)} synthetic text cases, no external accounts or grants. First request after model shutdown; later requests share the worker. OS file cache is uncontrolled." + (" Includes one synthetic scoped CSV artifact readback task." if args.actions else "")}
    with tempfile.TemporaryDirectory() as tmp:
        for arm in ("baseline","candidate"):
            part=Path(tmp)/f"{arm}.json"
            process = subprocess.run([sys.executable,__file__,"--arm",arm,"--baseline",str(args.baseline),
                "--candidate",str(args.candidate),"--gguf",str(args.gguf),"--runtime",str(args.runtime),
                "--report",str(part)]+(["--actions"] if args.actions else [])+(["--dated"] if args.dated else []),check=False,timeout=1800)
            report["arms"][arm]=json.loads(part.read_text())
            args.report.write_text(json.dumps(report,indent=2))
            if process.returncode:
                raise RuntimeError(f"{arm} qualification failed; inspect the saved report")
    left,right=report["arms"].values()
    if any(left[k]!=right[k] for k in ("model_sha256","binary_sha256")):
        raise RuntimeError("Benchmark arms used different model or runtime bytes")
    if any((a["receipts"] and not args.actions) or any(x["errors"] or not x["inference_done"] for x in a["cases"])
           for a in report["arms"].values()):
        raise RuntimeError("A benchmark arm produced an action receipt or failed to complete a chat")


if __name__=="__main__":
    main()
