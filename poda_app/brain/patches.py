"""Reversible full-checkpoint numeric experiments; never change active model."""
from contextlib import closing
from datetime import datetime,timezone
from pathlib import Path
import json,uuid,os
from . import neural
VERSION="single-brain-patches-v1"

def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS brain_checkpoint_patches(
      id TEXT PRIMARY KEY,model_id TEXT NOT NULL,metadata_json TEXT NOT NULL,
      evaluation_json TEXT,state TEXT NOT NULL CHECK(state IN ('candidate','evaluated','discarded')),
      created_at TEXT NOT NULL)""")
    return bool(db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(VERSION,datetime.now(timezone.utc).isoformat())).rowcount)

def directory():
    from ..runtime.config import DATA_DIR
    d=DATA_DIR/"brain-checkpoint-experiments"
    d.mkdir(mode=0o700,exist_ok=True)
    if d.is_symlink() or not d.is_dir():raise ValueError("Invalid experiment directory")
    os.chmod(d,0o700)
    return d

def path_for(id):
    if len(id)!=32 or any(c not in "0123456789abcdef" for c in id):raise ValueError("Invalid experiment identifier")
    return directory()/(id+".gguf")

def create(model_id,base_sha256,tensor,index,delta,consent):
    from ..runtime.db import connect
    if not consent or not neural.capability()["supported"]:raise ValueError("Explicit approval and supported encrypted runtime required")
    source=neural.model_item(model_id)["path"]
    id=uuid.uuid4().hex;dest=path_for(id)
    metadata=neural.perturb_copy(source,dest,tensor,index,delta,base_sha256)
    try:
        with closing(connect()) as db,db:
            db.execute("INSERT INTO brain_checkpoint_patches VALUES(?,?,?,NULL,'candidate',?)",(id,model_id,json.dumps(metadata,allow_nan=False),datetime.now(timezone.utc).isoformat()))
    except BaseException:
        dest.unlink(missing_ok=True);raise
    return {"id":id,**metadata}

def evaluate(id,prompt):
    from ..runtime.db import connect
    from ..runtime import inference
    from ..security.redact import redact_text
    if redact_text(prompt)!=prompt:raise ValueError("Recognized secret in prompt")
    with closing(connect()) as db:
        row=db.execute("SELECT * FROM brain_checkpoint_patches WHERE id=? AND state!='discarded'",(id,)).fetchone()
    if not row:raise ValueError("Experiment unavailable")
    metadata=json.loads(row["metadata_json"]);dest=path_for(id)
    if dest.is_symlink() or neural.fingerprint(dest)!=metadata["edited_sha256"] or neural.fingerprint(neural.model_item(row["model_id"])["path"])!=metadata["base_sha256"]:raise ValueError("Checkpoint changed")
    result=inference.compare_brain_checkpoint(row["model_id"],str(dest),metadata,prompt)
    with closing(connect()) as db,db:
        if db.execute("UPDATE brain_checkpoint_patches SET state='evaluated',evaluation_json=? WHERE id=? AND state!='discarded'",(json.dumps(result,allow_nan=False),id)).rowcount!=1:raise ValueError("Experiment discarded during evaluation")
    return result

def discard(id):
    from ..runtime.db import connect
    from ..runtime import inference
    if not inference._chat.lock.acquire(blocking=False):raise ValueError("Inference busy; retry after experiment")
    try:
        with closing(connect()) as db,db:
            if db.execute("UPDATE brain_checkpoint_patches SET state='discarded',evaluation_json=NULL WHERE id=?",(id,)).rowcount!=1:raise ValueError("Unknown experiment")
            path_for(id).unlink(missing_ok=True)
        return {"id":id,"state":"discarded","original_changed":False}
    finally:inference._chat.lock.release()

def list_patches(db):
    from .graph import query_rows
    return query_rows(db,"SELECT * FROM brain_checkpoint_patches ORDER BY created_at DESC LIMIT 30")
