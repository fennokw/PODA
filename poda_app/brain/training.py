"""Reviewed encrypted dataset and actual optional local gradient worker.

One job at a time. Training requires explicit temporary-file consent and
a local small source checkpoint; no download, installation or cloud fallback.
"""
from __future__ import annotations
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from threading import Lock

from . import neural, checkpoint_identity, offline_worker
VERSION="single-brain-training-v1"
_LOCK=Lock()
MAX_SOURCE=4*1024**3
SUPPORTED_ARCHITECTURES={"llama","qwen2","qwen3"}

def now():return datetime.now(timezone.utc).isoformat()

def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS brain_training_examples(
      id TEXT PRIMARY KEY,procedure_id TEXT NOT NULL REFERENCES brain_procedures(id) ON DELETE CASCADE,
      input TEXT NOT NULL,target TEXT NOT NULL,split TEXT NOT NULL CHECK(split IN ('train','eval','control')),
      group_id TEXT NOT NULL,source_hash TEXT NOT NULL,created_at TEXT NOT NULL,
      UNIQUE(procedure_id,input))""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_training_jobs(
      id TEXT PRIMARY KEY,procedure_id TEXT NOT NULL REFERENCES brain_procedures(id) ON DELETE CASCADE,
      model_id TEXT NOT NULL,base_sha256 TEXT NOT NULL,source_sha256 TEXT NOT NULL,
      config_json TEXT NOT NULL,state TEXT NOT NULL,progress_json TEXT,metrics_json TEXT,
      adapter_id TEXT REFERENCES brain_adapters(id) ON DELETE SET NULL,error TEXT,
      created_at TEXT NOT NULL,updated_at TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_training_lineage(
      job_id TEXT NOT NULL REFERENCES brain_training_jobs(id) ON DELETE CASCADE,
      example_id TEXT NOT NULL REFERENCES brain_training_examples(id) ON DELETE CASCADE,
      PRIMARY KEY(job_id,example_id))""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_training_example_forget BEFORE DELETE ON brain_training_examples BEGIN
      UPDATE brain_adapters SET state='retired',version=version+1 WHERE id IN
      (SELECT j.adapter_id FROM brain_training_jobs j JOIN brain_training_lineage l ON l.job_id=j.id WHERE l.example_id=OLD.id);
      UPDATE brain_training_jobs SET state='retired',config_json='{}',metrics_json=NULL,progress_json=NULL,error='Source example removed'
      WHERE id IN (SELECT job_id FROM brain_training_lineage WHERE example_id=OLD.id);
      END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_training_source_edit AFTER UPDATE OF content ON messages
      WHEN OLD.content IS NOT NEW.content BEGIN
      UPDATE brain_adapters SET state='retired',version=version+1 WHERE procedure_id=NEW.id;
      UPDATE brain_training_jobs SET state='retired',config_json='{}',metrics_json=NULL,progress_json=NULL WHERE procedure_id=NEW.id;
      DELETE FROM brain_training_examples WHERE procedure_id=NEW.id;
      END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_training_procedure_retire AFTER UPDATE OF state ON brain_procedures WHEN NEW.state='retired' BEGIN
      UPDATE brain_training_jobs SET state='retired',config_json='{}',metrics_json=NULL,progress_json=NULL WHERE procedure_id=NEW.id;
      END""")
    # Retiring a replay source invalidates every composite adapter which used it.
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_training_replay_source_retire
      AFTER UPDATE OF state ON brain_procedures WHEN NEW.state='retired' BEGIN
      UPDATE brain_adapters SET state='retired',version=version+1 WHERE id IN (
        SELECT j.adapter_id FROM brain_training_jobs j JOIN brain_training_lineage l ON l.job_id=j.id
        JOIN brain_training_examples e ON e.id=l.example_id WHERE e.procedure_id=NEW.id) AND state!='retired';
      UPDATE brain_training_jobs SET state='retired',config_json='{}',metrics_json=NULL,progress_json=NULL,error='Replay source retired'
        WHERE id IN (SELECT l.job_id FROM brain_training_lineage l JOIN brain_training_examples e ON e.id=l.example_id WHERE e.procedure_id=NEW.id);
      END""")
    db.execute("INSERT OR IGNORE INTO schema_migrations VALUES ('single-brain-training-replay-v1',?)",(now(),))
    return bool(db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(VERSION,now())).rowcount)

def available():
    required=("torch","transformers","safetensors")
    missing=[x for x in required if importlib.util.find_spec(x) is None]
    try:
        checkpoint_identity.converter();identity_ready=True
    except (ValueError,OSError):identity_ready=False
    try:
        checkpoint_identity.quantizer();quantizer_ready=True
    except (ValueError,OSError):quantizer_ready=False
    return {"supported":neural.capability()["supported"] and not missing and identity_ready and offline_worker.available(),
            "identity_ready":identity_ready,"quantizer_ready":quantizer_ready,
            "identity_requirement":"Reviewed converter; exact reconversion and optional exact quantization required",
            "quantization_formats":sorted(checkpoint_identity.QUANTIZED) if quantizer_ready else [],
            "missing":missing,"architecture":"llama","architectures":sorted(SUPPORTED_ARCHITECTURES),"max_source_bytes":MAX_SOURCE,
            "description":"Optional bounded multi-layer LoRA on verified small standard text checkpoints"}

def source_hash(path):
    path=Path(path).expanduser()
    if not path.is_absolute() or path.is_symlink() or not path.is_dir():raise ValueError("Choose a local regular source checkpoint directory")
    relevant=sorted(p for p in path.iterdir() if p.suffix in {".json",".safetensors",".model",".jinja"} or p.name in {"tokenizer.model","merges.txt","vocab.txt"})
    if not any(p.name=="config.json" for p in relevant) or not any(p.suffix==".safetensors" for p in relevant):raise ValueError("Local config and safetensors are required")
    if any(p.is_symlink() or not p.is_file() for p in relevant):raise ValueError("Checkpoint contains nonregular files")
    if sum(p.stat().st_size for p in relevant)>MAX_SOURCE:raise ValueError("Source checkpoint exceeds 4 GiB training limit")
    h=hashlib.sha256()
    for p in relevant:
        h.update(p.name.encode()+b"\0"+neural.fingerprint(p).encode()+b"\n")
    return h.hexdigest()

def add_example(db,procedure_id,input_text,target,split,group,consent):
    from ..security.redact import redact_text
    if not consent:raise ValueError("Explicit training consent is required")
    if split not in {"train","eval","control"} or not group.strip() or len(group)>120:raise ValueError("Invalid dataset split or group")
    if not input_text.strip() or not target.strip() or len(input_text)>1200 or len(target)>1200:raise ValueError("Examples must be nonempty and at most 1200 characters each")
    if redact_text(input_text)!=input_text or redact_text(target)!=target:raise ValueError("Recognized secret in training example")
    from . import learning
    lesson=learning.approved(db,procedure_id)
    if not lesson:raise ValueError("Choose an approved user-authored procedure")
    row=(lesson["content"],)
    if db.execute("SELECT 1 FROM brain_training_examples WHERE procedure_id=? AND group_id=? AND split!=?",(procedure_id,group,split)).fetchone():
        raise ValueError("An evidence group cannot cross dataset splits")
    identifier=uuid.uuid4().hex
    db.execute("INSERT INTO brain_training_examples VALUES(?,?,?,?,?,?,?,?)",(identifier,procedure_id,input_text,target,split,group,hashlib.sha256(row[0].encode()).hexdigest(),now()))
    return identifier

def check_replay_group(groups,group,split):
    """Keep independently reviewed evidence groups in one split across replay."""
    prior=groups.setdefault(group,split)
    if prior!=split:
        raise ValueError("Evidence group crosses composite training/evaluation splits")


def dataset(db,procedure_id,replay_procedures=()):
    """Canonical reviewed examples from the current and previously learned sources."""
    from .graph import query_rows
    from .adapter_quality import normalized
    sources=list(dict.fromkeys([procedure_id,*replay_procedures]))
    if len(sources)>12:raise ValueError("Replay is limited to 12 reviewed procedures")
    rows=[];seen=set();groups={}
    for pid in sources:
        from . import learning
        lesson=learning.approved(db,pid)
        if not lesson:raise ValueError("Training or replay source is no longer approved")
        source=(lesson["content"],)
        records=query_rows(db,"SELECT * FROM brain_training_examples WHERE procedure_id=? ORDER BY created_at,id",(pid,))
        counts={k:sum(r["split"]==k for r in records) for k in ("train","eval","control")}
        if counts["train"]<2 or counts["eval"]<1 or counts["control"]<1:
            raise ValueError("Each source needs reviewed training, held-out and regression examples")
        for r in records:
            if r["source_hash"]!=hashlib.sha256(source[0].encode()).hexdigest():raise ValueError("Training source changed; review examples again")
            key=normalized(r["input"])
            if key in seen:raise ValueError("Duplicate or conflicting input across replay sources")
            seen.add(key)
            check_replay_group(groups,r["group_id"],r["split"])
            rows.append(r)
    if len(rows)>100:raise ValueError("Composite dataset exceeds 100 reviewed examples")
    return rows

def replay_sources(db,identifier,model_id,base_sha):
    if not identifier:return []
    from .adapter_quality import passed
    row=db.execute("""SELECT j.id FROM brain_training_jobs j JOIN brain_adapters a ON a.id=j.adapter_id
        WHERE a.id=? AND a.model_id=? AND a.base_sha256=? AND a.state IN ('evaluated','deployed') AND j.state='succeeded'""",
        (identifier,model_id,base_sha)).fetchone()
    if not row or not passed(db,identifier):raise ValueError("Replay requires a compatible previously validated local adapter")
    if not db.execute("SELECT 1 FROM brain_adapter_quality_cases WHERE adapter_id=? LIMIT 1",(identifier,)).fetchone():
        raise ValueError("Prior adapter needs a reviewed retained evaluation suite before replay")
    return [r[0] for r in db.execute("""SELECT DISTINCT e.procedure_id FROM brain_training_lineage l
          JOIN brain_training_examples e ON e.id=l.example_id WHERE l.job_id=? ORDER BY e.procedure_id""",(row[0],))]

def stage(db,procedure_id,model_id,base_sha,source,source_sha,steps,consent,prior_adapter_id=None):
    if not consent or not available()["supported"]:raise ValueError("Optional encrypted local training runtime and explicit temporary-file consent required")
    if not 1<=steps<=200:raise ValueError("Steps must be between 1 and 200")
    item=neural.model_item(model_id)
    if neural.fingerprint(item["path"])!=base_sha or source_hash(source)!=source_sha:raise ValueError("Checkpoint fingerprint mismatch")
    metadata=neural.inspect_gguf(item["path"])
    architecture=metadata["metadata"].get("general.architecture")
    if architecture not in SUPPORTED_ARCHITECTURES:raise ValueError("Unsupported text model architecture")
    format=checkpoint_identity.format_for_file_type(metadata["metadata"].get("general.file_type"))
    if format in checkpoint_identity.QUANTIZED:checkpoint_identity.quantizer()
    src=Path(source).expanduser().resolve()
    cfg=json.loads((src/"config.json").read_text())
    if cfg.get("model_type")!=architecture or cfg.get("auto_map") or cfg.get("num_hidden_layers",0)<1:raise ValueError("Unsupported or mismatched source architecture")
    layer=cfg["num_hidden_layers"]-1
    tensor=next((t for t in metadata["tensors"] if t["name"]==f"blk.{layer}.attn_output.weight"),None)
    if not tensor or len(tensor["shape"])!=2:raise ValueError("Expected projection is unavailable in installed GGUF")
    targets=[]
    descriptors={t["name"]:t for t in metadata["tensors"]}
    for index in range(max(0,layer-3),layer+1):
        for module,stem in (("self_attn.o_proj","attn_output"),("mlp.down_proj","ffn_down")):
            name=f"blk.{index}.{stem}.weight"
            desc=descriptors.get(name)
            if not desc or len(desc["shape"])!=2:raise ValueError("Missing supported adaptation projection: "+name)
            targets.append({"layer":index,"module":module,"tensor":name,"dimensions":desc["shape"]})
    rank=8
    bytes_estimate=sum(4*rank*sum(t["dimensions"]) for t in targets)
    if bytes_estimate>neural.MAX_ADAPTER//2:raise ValueError("Adaptation exceeds safe artifact budget")
    replay=replay_sources(db,prior_adapter_id,model_id,base_sha)
    if procedure_id in replay:
        raise ValueError("The new procedure is already in the parent adapter")
    examples=dataset(db,procedure_id,replay)
    if prior_adapter_id:
        from .adapter_quality import normalized
        prior_prompts={normalized(r[0]) for r in db.execute("SELECT prompt FROM brain_adapter_quality_cases WHERE adapter_id=?",(prior_adapter_id,))}
        if prior_prompts & {normalized(e["input"]) for e in examples}:
            raise ValueError("A retained independent evaluation prompt cannot enter training or validation")
    from ..runtime import response_policy
    device=os.environ.get("PODA_TRAINING_DEVICE","auto")
    if device not in {"auto","cpu","mps"}:raise ValueError("Unsupported local training device")
    identifier=uuid.uuid4().hex
    job={"source":str(src),"steps":steps,"seed":42,"rank":rank,"learning_rate":.0003,"max_tokens":384,"targets":targets,
         "layers":cfg["num_hidden_layers"],"dimensions":tensor["shape"],"temporary_consent":True,
         "source_provenance":"Exact local GGUF reconstruction required before gradient training","format":format,"architecture":architecture,
         "prior_adapter_id":prior_adapter_id,"replay_procedures":replay,"response_policy":response_policy.VERSION,"requested_device":device}
    db.execute("INSERT INTO brain_training_jobs(id,procedure_id,model_id,base_sha256,source_sha256,config_json,state,created_at,updated_at) VALUES(?,?,?,?,?,?,'queued',?,?)",
               (identifier,procedure_id,model_id,base_sha,source_sha,json.dumps(job),now(),now()))
    db.executemany("INSERT INTO brain_training_lineage VALUES(?,?)",[(identifier,e["id"]) for e in examples])
    return identifier

def status(db):
    from .graph import query_rows
    return {"capability":available(),"examples":query_rows(db,"SELECT * FROM brain_training_examples ORDER BY created_at DESC LIMIT 100"),
            "jobs":query_rows(db,"SELECT id,procedure_id,model_id,state,progress_json,metrics_json,adapter_id,error,created_at,updated_at FROM brain_training_jobs ORDER BY created_at DESC LIMIT 30")}

def cancel(db,id):
    db.execute("UPDATE brain_training_jobs SET state='cancelled',updated_at=? WHERE id=? AND state IN ('queued','running')",(now(),id))

def worker_failure(path):
    """Accept only known stage/category codes from the isolated worker."""
    from .training_worker import STAGES
    categories={"runtime","invalid_input","dependency","io","unexpected","memory_budget","unsupported_operation","precision","tensor_shape","nonfinite_supervised","nonfinite_preservation","nonfinite_gradient"}
    try:
        with open(path,"rb") as f:report=json.loads(f.read(1024))
        stage,category=report["code"].split(":",1)
        if stage in STAGES and category in categories:return "worker:"+stage+":"+category
    except (OSError,ValueError,KeyError,TypeError,AttributeError):pass
    return "worker:unreported_failure"

def prepare_parent(record, root, targets, rank):
    """Materialize only the reviewed trainer's exact FP32 factor layout."""
    artifact = record["artifact"]
    if hashlib.sha256(artifact).hexdigest() != record["adapter_sha256"]:
        raise ValueError("Parent adapter fingerprint changed")
    path = root / "parent.gguf"
    with path.open("xb") as file:
        file.write(artifact)
    layout = neural.inspect_gguf(path)
    expected = {}
    for target in targets:
        width, height = target["dimensions"]
        expected[target["tensor"] + ".lora_a"] = [width, rank]
        expected[target["tensor"] + ".lora_b"] = [rank, height]
    if layout["metadata"].get("adapter.lora.alpha") != rank or len(layout["tensors"]) != len(expected):
        raise ValueError("Parent adapter scale or target count changed")
    offsets = {}
    for tensor in layout["tensors"]:
        name = tensor["name"]
        if name in offsets or tensor["ggml_type"] != 0 or tensor["shape"] != expected.get(name):
            raise ValueError("Parent adapter factor type or dimensions changed")
        offsets[name] = layout["data_offset"] + tensor["offset"]
    return {"path": str(path), "sha256": record["adapter_sha256"], "offsets": offsets}

@contextmanager
def training_workspace():
    """Serialize recovery and claims across backend processes for this profile."""
    from ..runtime import config
    if os.name != "posix":
        yield None
        return
    import fcntl
    root = config.DATA_DIR / "brain-training-work"
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Invalid local training workspace")
    fd = os.open(root / ".lease", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "rb+") as lease:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield None
            return
        yield root, fd


def recover_workspace(db, root):
    for path in root.glob("job-*"):
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
    db.execute("UPDATE brain_training_jobs SET state='interrupted',error='Restarted before completion',updated_at=? WHERE state='running'",(now(),))


def next_job():
    with training_workspace() as workspace:
        if workspace:
            _run_claimed_worker(*workspace)


def _run_claimed_worker(work_root, lease_fd):
    from ..runtime.db import connect
    from ..runtime import inference
    if not _LOCK.acquire(blocking=False):return
    slot=False
    phase="claim"
    failure=None
    try:
        with closing(connect()) as db,db:
            recover_workspace(db, work_root)
        if not available()["supported"]:return
        # Hold the production inference lease for heavy work; queued chats
        # do not see trained weights. Users may cancel the worker in Learning.
        slot=inference._chat.lock.acquire(blocking=False)
        if not slot:return
        with closing(connect()) as db,db:
            row=db.execute("SELECT * FROM brain_training_jobs WHERE state='queued' ORDER BY created_at LIMIT 1").fetchone()
            if not row:return
            job=dict(row)
            if db.execute("UPDATE brain_training_jobs SET state='running',updated_at=? WHERE id=? AND state='queued'",(now(),job["id"])).rowcount!=1:return
            cfg=json.loads(job["config_json"])
            if cfg.get("prior_adapter_id") and replay_sources(db,cfg["prior_adapter_id"],job["model_id"],job["base_sha256"])!=cfg.get("replay_procedures",[]):
                raise ValueError("Prior adapter lineage changed")
            examples=dataset(db,job["procedure_id"],cfg.get("replay_procedures",[]))
            ids={r[0] for r in db.execute("SELECT example_id FROM brain_training_lineage WHERE job_id=?",(job["id"],))}
            if ids!={e["id"] for e in examples}:raise ValueError("Dataset changed after staging")
        phase="checkpoint_preflight"
        inference._chat.stop()
        cfg=json.loads(job["config_json"])
        from ..runtime import response_policy
        if cfg.get("response_policy",response_policy.VERSION)!=response_policy.VERSION:raise ValueError("Staged response policy changed; restage training")
        cfg.update(response_policy=response_policy.VERSION,system_prompt=response_policy.review_messages("")[0]["content"])
        if source_hash(cfg["source"])!=job["source_sha256"]:raise ValueError("Source checkpoint changed")
        with tempfile.TemporaryDirectory(prefix="job-", dir=work_root) as d:
            root=Path(d);os.chmod(root,0o700)
            if cfg.get("prior_adapter_id"):
                parent = neural.load(cfg["prior_adapter_id"], job["model_id"], evaluation=True)
                cfg["parent"] = prepare_parent(parent, root, cfg["targets"], cfg["rank"])
            source_order = list(dict.fromkeys([job["procedure_id"], *cfg.get("replay_procedures", [])]))
            cfg.update({"examples":[dict(input=e["input"], target=e["target"], split=e["split"],
                                          source_index=source_order.index(e["procedure_id"])) for e in examples],
                        "progress":str(root/"progress.json"),"metrics":str(root/"metrics.json"),"output":str(root/"adapter.gguf"),"failure":str(root/"failure.json")})
            path=root/"job.json"
            with os.fdopen(os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"w") as f:json.dump(cfg,f)
            env={**os.environ,"HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1","HF_HUB_DISABLE_TELEMETRY":"1","TOKENIZERS_PARALLELISM":"false","PYTHONDONTWRITEBYTECODE":"1"}
            base=neural.model_item(job["model_id"])["path"]
            phase="checkpoint_identity"
            proof=checkpoint_identity.verify(cfg["source"],job["source_sha256"],base,job["base_sha256"],root,cfg.get("format"),env)
            phase="worker_launch"
            worker=Path(__file__).with_name("training_worker.py")
            proc=subprocess.Popen(offline_worker.command([sys.executable,str(worker),str(path)]),
                                  cwd=root,env=env,pass_fds=(lease_fd,),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            phase="worker_execution"
            began=time.monotonic()
            try:
                while proc.poll() is None:
                    with closing(connect()) as db,db:
                        state=db.execute("SELECT state FROM brain_training_jobs WHERE id=?",(job["id"],)).fetchone()
                        if not state or state[0]!="running":return
                        try:
                            progress=json.loads(Path(cfg["progress"]).read_text())
                            db.execute("UPDATE brain_training_jobs SET progress_json=?,updated_at=? WHERE id=?",(json.dumps(progress),now(),job["id"]))
                        except (OSError,ValueError):pass
                    if time.monotonic()-began>1800:
                        failure="worker_execution:timeout"
                        raise RuntimeError("Training time budget exceeded")
                    time.sleep(1)
                if proc.returncode!=0:
                    failure=worker_failure(cfg["failure"])
                    raise RuntimeError("Local trainer failed")
                phase="worker_metrics"
                metrics=json.loads(Path(cfg["metrics"]).read_text())
                metrics["elapsed_s"]=round(time.monotonic()-began,3)
                if not 1<=metrics.get("selected_step",0)<=metrics.get("steps_executed",0)<=cfg["steps"] and metrics.get("gate_passed"):
                    raise ValueError("Training checkpoint step evidence invalid")
                if metrics.get("response_policy")!=cfg["response_policy"]:raise ValueError("Training response policy evidence differs")
                if metrics.get("device") not in {"cpu","mps"} or cfg.get("requested_device","auto") not in {"auto",metrics.get("device")}:raise ValueError("Training device evidence differs")
                metrics["checkpoint_identity"]=proof
                if not metrics.get("gate_passed"):
                    with closing(connect()) as db,db:
                        db.execute("UPDATE brain_training_jobs SET state='failed',metrics_json=?,error=?,updated_at=? WHERE id=? AND state='running'",(json.dumps(metrics),"Held-out training loss or regression gate failed",now(),job["id"]))
                    return
                phase="adapter_registration"
                with closing(connect()) as db,db:
                    db.execute("BEGIN IMMEDIATE")
                    state=db.execute("SELECT state FROM brain_training_jobs WHERE id=?",(job["id"],)).fetchone()
                    if not state or state[0]!="running":return
                    if ids!={e["id"] for e in dataset(db,job["procedure_id"],cfg.get("replay_procedures",[]))}:raise ValueError("Dataset changed")
                    if source_hash(cfg["source"])!=job["source_sha256"]:raise ValueError("Source checkpoint changed")
                    if cfg.get("prior_adapter_id"):
                        if replay_sources(db,cfg["prior_adapter_id"],job["model_id"],job["base_sha256"]) != cfg["replay_procedures"]:
                            raise ValueError("Parent adapter review changed during training")
                        if metrics.get("parent_sha256") != cfg["parent"]["sha256"]:
                            raise ValueError("Missing numerical parent initialization evidence")
                    adapter=neural.register(db,job["model_id"],job["base_sha256"],job["procedure_id"],cfg["output"])
                    db.execute("UPDATE brain_training_jobs SET state='succeeded',metrics_json=?,adapter_id=?,updated_at=? WHERE id=?",(json.dumps(metrics),adapter,now(),job["id"]))
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait()
    except Exception as exc:
        if "job" in locals():
            with closing(connect()) as db,db:
                db.execute("UPDATE brain_training_jobs SET state='failed',error=?,updated_at=? WHERE id=? AND state='running'",(failure or phase+":"+type(exc).__name__,now(),job["id"]))
    finally:
        if slot:inference._chat.lock.release()
        _LOCK.release()

def stop_all():
    from ..runtime.db import connect
    with closing(connect()) as db,db:
        db.execute("UPDATE brain_training_jobs SET state='cancelled',updated_at=? WHERE state IN ('queued','running')",(now(),))
    # The polling worker releases the slot and cleans its workspace.
    if _LOCK.acquire(timeout=10):_LOCK.release()

async def scheduler():
    import asyncio
    await asyncio.sleep(3)
    while True:
        await asyncio.sleep(8)
        await asyncio.to_thread(next_job)
