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
        for sid, content in HISTORY:
            store.save_message("user", content, session_id=sid, provenance="ordinary-chat", defer_memory=False)
        inference.shutdown()
        for label,sid,prompt,expected in CASES:
            calls.clear()
            started = time.monotonic()
            response = client.post("/chat/stream", json={"message":prompt, "session_id":sid,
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
                    "model_requests":list(calls), "correct":answer.strip().casefold()==expected.casefold(),"elapsed_s":round(elapsed,3),
                    "prompt_tokens":done.get("prompt_eval_count"),"output_tokens":done.get("eval_count"),
                    "inference_done":bool(done),"errors":[x for event,x in events if event=="error"]})
            print(label, result["cases"][-1]["correct"], round(elapsed,2), flush=True)
        with closing(db.connect()) as conn:
            result["receipts"]=conn.execute("SELECT count(*) FROM action_receipts").fetchone()[0]
        result["profile_db_bytes"] = sum(p.stat().st_size for p in directory.glob("poda.db*"))
    unit = 1 if sys.platform == "darwin" else 1024
    result["peak_process_rss_bytes"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * unit
    result["peak_child_rss_bytes"] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss * unit
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("baseline","candidate","gguf","runtime","report"):
        parser.add_argument("--"+flag,type=Path,required=True)
    parser.add_argument("--arm",choices=("baseline","candidate"),help=argparse.SUPPRESS)
    args = parser.parse_args()
    for name in ("baseline","candidate","gguf","runtime","report"):
        setattr(args,name,getattr(args,name).resolve())
    if args.arm:
        with tempfile.TemporaryDirectory(prefix="poda-paired-") as tmp:
            directory=Path(tmp)
            (directory/"llama-runtime").symlink_to(args.runtime, target_is_directory=True)
            os.environ.update(PODA_DATA_DIR=tmp,PODA_BACKUP_DIR=str(directory/"backups"),
                              PODA_DB_ENCRYPTION="required",PODA_DB_KEY_HEX=os.urandom(32).hex())
            data=run_arm(args,getattr(args,args.arm),directory)
            args.report.write_text(json.dumps(data,indent=2))
        return
    report={"fixture":"survey-recall-v1","platform":platform.platform(),"arms":{},
            "scope":"Production chat with four synthetic text cases, no external accounts or grants. First request after model shutdown; later requests share the worker. OS file cache is uncontrolled."}
    with tempfile.TemporaryDirectory() as tmp:
        for arm in ("baseline","candidate"):
            part=Path(tmp)/f"{arm}.json"
            subprocess.run([sys.executable,__file__,"--arm",arm,"--baseline",str(args.baseline),
                "--candidate",str(args.candidate),"--gguf",str(args.gguf),"--runtime",str(args.runtime),
                "--report",str(part)],check=True,timeout=1800)
            report["arms"][arm]=json.loads(part.read_text())
            args.report.write_text(json.dumps(report,indent=2))
    left,right=report["arms"].values()
    if any(left[k]!=right[k] for k in ("model_sha256","binary_sha256")):
        raise RuntimeError("Benchmark arms used different model or runtime bytes")
    if any(a["receipts"] or any(x["errors"] or not x["inference_done"] for x in a["cases"])
           for a in report["arms"].values()):
        raise RuntimeError("A benchmark arm produced an action receipt or failed to complete a chat")


if __name__=="__main__":
    main()
