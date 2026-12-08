"""Explicit offline residual-stream experiment; never modifies production inference."""
from contextlib import closing
from datetime import datetime,timezone
from pathlib import Path
import json,os,sys,subprocess,tempfile,uuid,math
from . import training
VERSION="single-brain-features-v1"

def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS brain_feature_experiments(
      id TEXT PRIMARY KEY,procedure_id TEXT NOT NULL REFERENCES brain_procedures(id) ON DELETE CASCADE,
      source_sha256 TEXT NOT NULL,layer INTEGER NOT NULL,strength REAL NOT NULL,
      direction_json TEXT NOT NULL,metrics_json TEXT NOT NULL,created_at TEXT NOT NULL)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_feature_source_edit AFTER UPDATE OF content ON messages
      WHEN OLD.content!=NEW.content BEGIN DELETE FROM brain_feature_experiments WHERE procedure_id=NEW.id; END""")
    return bool(db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(VERSION,datetime.now(timezone.utc).isoformat())).rowcount)

def run(procedure_id,source,source_sha256,layer,strength,positive,negative,heldout,consent):
    from ..runtime.db import connect
    from ..runtime import inference
    from ..security.redact import redact_text
    if not consent or not training.available()["supported"]:raise ValueError("Explicit consent and supported offline local model runtime required")
    if not math.isfinite(strength) or not -2<=strength<=2 or strength==0:raise ValueError("Strength must be nonzero and within [-2,2]")
    examples=[*positive,*negative,*heldout]
    if min(len(positive),len(negative),len(heldout))<2 or len(examples)>24 or len(set(examples))!=len(examples):raise ValueError("Use distinct prompts in each group; 2 or more each, 24 total maximum")
    if any(not x.strip() or len(x)>600 or redact_text(x)!=x for x in examples):raise ValueError("Use short nonsecret prompts")
    with closing(connect()) as db:
        p=db.execute("SELECT p.state,e.content FROM brain_procedures p JOIN brain_experience_view e ON e.id=p.id WHERE p.id=? AND e.state!='deleted'",(procedure_id,)).fetchone()
        if not p or p[0]!="approved":raise ValueError("Select an approved procedure")
        evidence=p[1]
    if training.source_hash(source)!=source_sha256:raise ValueError("Checkpoint fingerprint mismatch")
    if not training._LOCK.acquire(blocking=False):raise ValueError("Another local neural job is active")
    slot=False
    try:
        slot=inference._chat.lock.acquire(blocking=False)
        if not slot:raise ValueError("Chat inference is busy")
        inference._chat.stop()
        with tempfile.TemporaryDirectory(prefix="poda-feature-") as d:
            os.chmod(d,0o700)
            p=Path(d)/"job.json";result=Path(d)/"result.json"
            cfg=dict(source=str(Path(source).expanduser().resolve()),layer=layer,strength=strength,positive=positive,negative=negative,heldout=heldout,result=str(result))
            with os.fdopen(os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"w") as f:json.dump(cfg,f)
            env={**os.environ,"HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1","HF_HUB_DISABLE_TELEMETRY":"1","TOKENIZERS_PARALLELISM":"false"}
            subprocess.run(["/usr/bin/sandbox-exec","-p","(version 1) (allow default) (deny network*)",sys.executable,str(Path(__file__).with_name("feature_worker.py")),str(p)],cwd=d,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=600,check=True)
            data=json.loads(result.read_text())
        if training.source_hash(source)!=source_sha256:raise ValueError("Checkpoint changed during experiment")
        with closing(connect()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            p=db.execute("SELECT p.state,e.content FROM brain_procedures p JOIN brain_experience_view e ON e.id=p.id WHERE p.id=? AND e.state!='deleted'",(procedure_id,)).fetchone()
            if not p or p[0]!="approved" or p[1]!=evidence:raise ValueError("Procedure changed during experiment")
            id=uuid.uuid4().hex
            direction=data.pop("direction")
            db.execute("INSERT INTO brain_feature_experiments VALUES(?,?,?,?,?,?,?,?)",(id,procedure_id,source_sha256,layer,strength,json.dumps(direction,allow_nan=False),json.dumps(data,allow_nan=False),datetime.now(timezone.utc).isoformat()))
        return {"id":id,"metrics":data,"dimension":len(direction),"deployed":False}
    except (subprocess.SubprocessError,OSError) as exc:
        raise ValueError("Offline feature experiment failed: "+type(exc).__name__) from exc
    finally:
        if slot:inference._chat.lock.release()
        training._LOCK.release()

def list_experiments(db):
    from .graph import query_rows
    return query_rows(db,"SELECT id,procedure_id,source_sha256,layer,strength,metrics_json,created_at FROM brain_feature_experiments ORDER BY created_at DESC LIMIT 30")
