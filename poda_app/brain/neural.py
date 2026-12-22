"""Experimental, explicitly deployed LoRA artifacts; never a tool permission.

A registered adapter is stored as a BLOB in the encrypted local DB, keyed to a
particular base fingerprint and approved procedure. The llama.cpp worker
must actually load and report it before use. No automatic training or claims
of semantic weight localization are made here.
"""
from __future__ import annotations
from contextlib import closing
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import math
import os
import shutil
from pathlib import Path
import struct
import uuid

VERSION="single-brain-neural-v1"
MAX_ADAPTER=64*1024*1024

def now():
    return datetime.now(timezone.utc).isoformat()

def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS brain_adapters(
       id TEXT PRIMARY KEY, model_id TEXT NOT NULL, base_sha256 TEXT NOT NULL,
       adapter_sha256 TEXT NOT NULL, architecture TEXT NOT NULL,
       procedure_id TEXT REFERENCES brain_procedures(id) ON DELETE CASCADE,
       artifact BLOB NOT NULL, state TEXT NOT NULL CHECK(state IN ('candidate','evaluated','deployed','retired')),
       version INTEGER NOT NULL DEFAULT 1, evaluation_json TEXT, created_at TEXT NOT NULL,
       UNIQUE(model_id,adapter_sha256,procedure_id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_adapter_revisions(
       id TEXT PRIMARY KEY, adapter_id TEXT NOT NULL REFERENCES brain_adapters(id) ON DELETE CASCADE,
       state TEXT NOT NULL, created_at TEXT NOT NULL)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_adapter_retire AFTER UPDATE OF state ON brain_procedures
       WHEN NEW.state='retired' BEGIN UPDATE brain_adapters SET state='retired',version=version+1 WHERE procedure_id=NEW.id AND state!='retired'; END""")
    return bool(db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(VERSION,now())).rowcount)

def inspect_gguf(path):
    """Bounded little-endian GGUF v3 metadata and actual tensor descriptors.
    Do not reinterpret quantized tensor bytes as individual floating weights.
    """
    path=Path(path)
    size=path.stat().st_size
    with path.open("rb") as f:
        def read(n):
            if n<0 or n>16*1024*1024 or f.tell()+n>size: raise ValueError("Invalid GGUF bounds")
            b=f.read(n)
            if len(b)!=n: raise ValueError("Truncated GGUF")
            return b
        def num(code): return struct.unpack("<"+code,read(struct.calcsize("<"+code)))[0]
        def skip(n):
            if n<0 or f.tell()+n>size: raise ValueError("Invalid GGUF bounds")
            f.seek(n,1)
        def string(keep=True):
            n=num("Q")
            if not keep:
                skip(n);return None
            if n>1024*1024: raise ValueError("GGUF string too large")
            return read(n).decode("utf-8")
        scalar={0:"B",1:"b",2:"H",3:"h",4:"I",5:"i",6:"f",7:"?",10:"Q",11:"q",12:"d"}
        def value(t,keep=False):
            if t in scalar:
                return num(scalar[t])
            if t==8:return string(keep)
            if t==9:
                elem,n=num("I"),num("Q")
                if n>5_000_000: raise ValueError("GGUF array too large")
                if elem in scalar:skip(n*struct.calcsize("<"+scalar[elem]))
                elif elem==8:
                    for _ in range(n):string(False)
                else:raise ValueError("Unsupported GGUF array")
                return None
            raise ValueError("Unsupported GGUF metadata type")
        if read(4)!=b"GGUF" or num("I")!=3: raise ValueError("Only little-endian GGUF v3 is supported")
        nt,nk=num("Q"),num("Q")
        if nt>100_000 or nk>100_000:raise ValueError("GGUF header too large")
        meta={}
        keys={"general.architecture","general.type","general.file_type","general.alignment","quantize.imatrix.file","adapter.type","adapter.lora.alpha"}
        for _ in range(nk):
            key=string(); t=num("I"); v=value(t,key in keys)
            if key in keys:meta[key]=v
        tensors=[]
        for _ in range(nt):
            name=string();nd=num("I")
            if not 1<=nd<=4:raise ValueError("Invalid tensor dimensions")
            dims=[num("Q") for _ in range(nd)]
            kind,offset=num("I"),num("Q")
            if not all(dims) or offset>=size:raise ValueError("Invalid tensor descriptor")
            tensors.append({"name":name,"shape":dims,"ggml_type":kind,"offset":offset})
        alignment=meta.get("general.alignment",32)
        if not isinstance(alignment,int) or alignment<1 or alignment>4096 or alignment&(alignment-1):raise ValueError("Invalid tensor alignment")
        data=(f.tell()+alignment-1)//alignment*alignment
        for t in tensors:
            start=data+t["offset"]
            if start>=size:raise ValueError("Tensor outside file")
            if t["ggml_type"] in (0,1):
                n=math.prod(t["shape"])
                itemsize=4 if t["ggml_type"]==0 else 2
                if start+n*itemsize>size:raise ValueError("Truncated float tensor")
                f.seek(start)
                t["sample"]=list(struct.unpack("<"+("f" if itemsize==4 else "e")*min(n,4),read(min(n,4)*itemsize)))
                t["sample"]=[v if math.isfinite(v) else None for v in t["sample"]]
        return {"metadata":meta,"tensor_count":nt,"data_offset":data,"tensors":tensors}

@lru_cache(maxsize=8)
def _hash(path,size,mtime,ctime,inode):
    h=hashlib.sha256()
    with open(path,"rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    return h.hexdigest()

def fingerprint(path):
    path=Path(path);s=path.stat()
    return _hash(str(path),s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_ino)

def model_item(model_id):
    from ..runtime import model_catalog
    item=model_catalog.installed(model_id)
    if not item or item.get("role")=="embedding" or item.get("vision") or item.get("shards"):
        raise ValueError("Select an installed single-file text GGUF")
    return item

def capability():
    from ..runtime import db, config, llama_install
    import sys
    from . import offline_worker
    return {"supported":(sys.platform=="darwin" or sys.platform.startswith("linux")) and not config.WINDOWS and db.encryption_enabled() and bool(llama_install.executable()) and offline_worker.available(),
            "runtime":llama_install.RELEASE,"limit_bytes":MAX_ADAPTER,
            "training":"optional verified standard Llama/Qwen local gradient worker with reviewed replay; see Learning","feature_steering":"offline contrastive residual-stream direction and held-out logit intervention",
            "direct_weight_editing":"offline F32/F16 copy experiment; not semantic or automatically deployed","tensor_inspection":"GGUF descriptors and F32/F16 samples",
            "notes":"Experimental LoRA; explicit review required. No training provenance is inferred."}

def register(db,model_id,base_sha256,procedure_id,adapter_path):
    item=model_item(model_id)
    if fingerprint(item["path"])!=base_sha256.lower():raise ValueError("Base checkpoint fingerprint does not match")
    if not db.execute("SELECT 1 FROM brain_procedures WHERE id=? AND state='approved'",(procedure_id,)).fetchone():
        raise ValueError("Select an approved procedure")
    path=Path(adapter_path).expanduser()
    if not path.is_absolute() or path.is_symlink() or not path.is_file() or path.suffix.lower()!=".gguf" or path.stat().st_size>MAX_ADAPTER:
        raise ValueError("Select an absolute regular GGUF adapter, at most 64 MiB")
    before=fingerprint(path)
    base=inspect_gguf(item["path"])
    adapter=inspect_gguf(path)
    arch=base["metadata"].get("general.architecture")
    meta=adapter["metadata"]
    if not arch or meta.get("general.architecture")!=arch or meta.get("general.type")!="adapter" or meta.get("adapter.type")!="lora":
        raise ValueError("LoRA type or architecture is incompatible")
    names={t["name"] for t in adapter["tensors"]}
    if not names or any(not name.endswith((".lora_a",".lora_b")) for name in names):
        raise ValueError("Unsupported adapter tensor names")
    for name in names:
        if name.endswith(".lora_a") and name[:-7]+".lora_b" not in names:
            raise ValueError("Incomplete LoRA factor pair")
        if name.endswith(".lora_b") and name[:-7]+".lora_a" not in names:
            raise ValueError("Incomplete LoRA factor pair")
    base_tensors={t["name"]:t for t in base["tensors"]}
    factors={t["name"]:t for t in adapter["tensors"]}
    for name,a in factors.items():
        if not name.endswith(".lora_a"):continue
        source=base_tensors.get(name[:-7]);b=factors[name[:-7]+".lora_b"]
        if not source or len(source["shape"])!=2 or len(a["shape"])!=2 or len(b["shape"])!=2:
            raise ValueError("Unsupported or missing target tensor")
        if a["shape"][0]!=source["shape"][0] or b["shape"][1]!=source["shape"][1] or a["shape"][1]!=b["shape"][0]:
            raise ValueError("Adapter tensor dimensions do not match base")
    artifact=path.read_bytes()
    if hashlib.sha256(artifact).hexdigest()!=before:raise ValueError("Adapter changed during registration")
    if len(artifact)>MAX_ADAPTER:raise ValueError("Adapter exceeded size limit")
    digest=hashlib.sha256(artifact).hexdigest()
    identifier=uuid.uuid4().hex
    db.execute("""INSERT INTO brain_adapters(id,model_id,base_sha256,adapter_sha256,architecture,procedure_id,artifact,state,created_at)
                  VALUES(?,?,?,?,?,?,?,'candidate',?)""",(identifier,model_id,base_sha256.lower(),digest,arch,procedure_id,artifact,now()))
    revision(db,identifier,"candidate")
    return identifier

def revision(db,identifier,state):
    db.execute("INSERT INTO brain_adapter_revisions VALUES(?,?,?,?)",(uuid.uuid4().hex,identifier,state,now()))

def list_adapters(db):
    from .graph import query_rows
    return query_rows(db,"""SELECT id,model_id,base_sha256,adapter_sha256,architecture,procedure_id,state,version,evaluation_json,created_at
                           FROM brain_adapters ORDER BY created_at DESC LIMIT 100""")

def selected(db,model_id,procedures,role='communication'):
    if not procedures:return None
    ids=[p["id"] for p in procedures][:4]
    marks=",".join("?" for _ in ids)
    from .adapter_quality import ROLES
    from ..runtime.response_policy import VERSION as RESPONSE_POLICY
    if role not in ROLES:return None
    has_training=bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='brain_training_lineage'").fetchone())
    replay=f""" OR EXISTS(
         SELECT 1 FROM brain_training_jobs j JOIN brain_training_lineage l ON l.job_id=j.id
         JOIN brain_training_examples e ON e.id=l.example_id
         JOIN brain_procedures source ON source.id=e.procedure_id
         WHERE j.adapter_id=a.id AND j.state='succeeded' AND source.state='approved' AND e.procedure_id IN ({marks}))""" if has_training else ""
    result=db.execute(f"""SELECT a.id FROM brain_adapters a JOIN brain_procedures p ON p.id=a.procedure_id
       JOIN brain_adapter_quality q ON q.adapter_id=a.id AND q.role=? AND q.passed=1
         AND q.base_sha256=a.base_sha256 AND q.adapter_sha256=a.adapter_sha256
         AND json_extract(q.metrics_json,'$.response_policy')=?
       WHERE a.model_id=? AND a.state='deployed' AND p.state='approved'
       AND (a.procedure_id IN ({marks}){replay})
       ORDER BY a.created_at DESC LIMIT 2""",(role,RESPONSE_POLICY,model_id,*ids,*(ids if has_training else []))).fetchall()
    return result[0][0] if len(result)==1 else None

def verify_record(record,item=None):
    item=item or model_item(record["model_id"])
    if item["id"]!=record["model_id"] or hashlib.sha256(record["artifact"]).hexdigest()!=record["adapter_sha256"] or fingerprint(item["path"])!=record["base_sha256"]:
        raise ValueError("Adapter or base fingerprint changed")
    return True

def load(identifier,model_id,evaluation=False):
    from ..runtime.db import connect
    if not capability()["supported"]:raise ValueError("Encrypted local LoRA runtime unavailable")
    with closing(connect()) as db:
        row=db.execute("""SELECT a.* FROM brain_adapters a JOIN brain_procedures p ON p.id=a.procedure_id
          WHERE a.id=? AND a.model_id=? AND p.state='approved'""",(identifier,model_id)).fetchone()
        if not evaluation and row:
            from .adapter_quality import passed
            require_training_identity(db,identifier)
            if not passed(db,identifier):raise ValueError("Current reviewed adapter quality is missing")
    if not row or row["state"] not in ({"candidate","evaluated","deployed"} if evaluation else {"deployed"}):
        raise ValueError("Adapter is unavailable or not deployed")
    verify_record(dict(row))
    return dict(row)

def evaluate(identifier,model_id,prompt):
    from ..runtime import inference, db as runtime_db
    record=load(identifier,model_id,evaluation=True)
    result=inference.compare_brain_adapter(model_id,record,prompt)
    with closing(runtime_db.connect()) as db,db:
        updated=db.execute("""UPDATE brain_adapters SET evaluation_json=?,state='evaluated',version=version+1
           WHERE id=? AND version=? AND state IN ('candidate','evaluated')""",
           (json.dumps(result,ensure_ascii=False),identifier,record["version"]))
        if updated.rowcount!=1:raise ValueError("Adapter changed during evaluation; results not committed")
        revision(db,identifier,"evaluated")
    return result

def require_training_identity(db,identifier):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='brain_training_jobs'").fetchone():return
    job=db.execute("SELECT state,metrics_json,source_sha256,base_sha256 FROM brain_training_jobs WHERE adapter_id=?",(identifier,)).fetchone()
    if job:
        from .checkpoint_identity import valid
        metrics=json.loads(job[1]) if job[1] else {}
        if job[0]!="succeeded" or not metrics.get("gate_passed") or not valid(metrics,job[2],job[3]):
            raise ValueError("Locally trained adapter lacks exact checkpoint identity or passed training gate; retraining required")
        if db.execute("""SELECT 1 FROM brain_training_jobs j JOIN brain_training_lineage l ON l.job_id=j.id
            JOIN brain_training_examples e ON e.id=l.example_id JOIN brain_procedures p ON p.id=e.procedure_id
            WHERE j.adapter_id=? AND p.state!='approved' LIMIT 1""",(identifier,)).fetchone():
            raise ValueError("A source used for continual learning is no longer approved")
        # A review can change without removing the procedure. Revalidate every
        # training source against the exact reviewed content at each load/deploy.
        from . import learning
        sources=db.execute("""SELECT DISTINCT e.procedure_id,e.source_hash
            FROM brain_training_jobs j JOIN brain_training_lineage l ON l.job_id=j.id
            JOIN brain_training_examples e ON e.id=l.example_id
            WHERE j.adapter_id=?""",(identifier,)).fetchall()
        if not sources:
            raise ValueError("Continual-learning lineage is missing")
        for source_id,source_hash in sources:
            lesson=learning.approved(db,source_id)
            if not lesson or hashlib.sha256(lesson["content"].encode()).hexdigest()!=source_hash:
                raise ValueError("Continual-learning source changed; review and retrain")

def deploy(db,identifier,version,state):
    if state not in {"deployed","evaluated","retired"}:raise ValueError("Invalid state")
    if state=="deployed":
        require_training_identity(db,identifier)
        from .adapter_quality import passed
        row=db.execute("""SELECT a.* FROM brain_adapters a JOIN brain_procedures p ON p.id=a.procedure_id
              WHERE a.id=? AND a.state='evaluated' AND p.state='approved'""",(identifier,)).fetchone()
        if not row or not passed(db,identifier):
            raise ValueError("A passed reviewed held-out role evaluation with target improvement and no control regression is required")
        verify_record(dict(row))
    if state=="evaluated" and not db.execute("SELECT 1 FROM brain_adapters WHERE id=? AND version=? AND state='deployed'",(identifier,version)).fetchone():
        raise ValueError("Only a current deployment may be deactivated")
    result=db.execute("""UPDATE brain_adapters SET state=?,version=version+1 WHERE id=? AND version=? AND state!='retired'""",
                      (state,identifier,version))
    if result.rowcount!=1:raise ValueError("Adapter revision changed")
    if state=="deployed" and db.execute("SELECT 1 FROM sqlite_master WHERE name='brain_training_jobs'").fetchone():
        job=db.execute("SELECT config_json FROM brain_training_jobs WHERE adapter_id=? AND state='succeeded'",(identifier,)).fetchone()
        prior=json.loads(job[0]).get("prior_adapter_id") if job else None
        if prior:
            # A validated composite supersedes the previous deployment. Keep the
            # previously validated artifact available for explicit rollback.
            if db.execute("UPDATE brain_adapters SET state='evaluated',version=version+1 WHERE id=? AND state='deployed'",(prior,)).rowcount:
                revision(db,prior,"evaluated")
    revision(db,identifier,state)
    return version+1


def perturb_copy(source, destination, tensor, index, delta, expected_sha256):
    """Actual bounded float parameter edit on a separate GGUF artifact.

    Explicitly selected unquantized tensor and flat index only. No interpretation
    of a quantized block, no model/adapter deployment, no network access.
    """
    source=Path(source)
    destination=Path(destination)
    if source.is_symlink() or not source.is_file() or source.suffix.lower()!=".gguf":
        raise ValueError("Source must be a regular GGUF")
    if destination.suffix.lower()!=".gguf" or destination.exists() or destination.is_symlink() or source.resolve()==destination.resolve():
        raise ValueError("Destination must be a new GGUF file")
    if type(index) is not int or index<0 or not math.isfinite(delta) or not 0<abs(delta)<=1.0:
        raise ValueError("Specify a non-negative index and a finite nonzero delta with magnitude <=1")
    base=fingerprint(source)
    if base!=expected_sha256.lower():
        raise ValueError("Source fingerprint mismatch")
    description=inspect_gguf(source)
    matches=[t for t in description["tensors"] if t["name"]==tensor]
    if len(matches)!=1:
        raise ValueError("Tensor name must identify exactly one tensor")
    t=matches[0]
    if t["ggml_type"] not in (0,1) or index>=math.prod(t["shape"]):
        raise ValueError("Only an in-range F32/F16 tensor parameter is supported")
    fmt="<f" if t["ggml_type"]==0 else "<e"
    width=struct.calcsize(fmt)
    offset=description["data_offset"]+t["offset"]+width*index
    with source.open("rb") as original:
        original.seek(offset)
        old=struct.unpack(fmt,original.read(width))[0]
    if not math.isfinite(old):
        raise ValueError("Non-finite parameter")
    try:
        patch=struct.pack(fmt,old+delta)
    except (OverflowError,struct.error) as exc:
        raise ValueError("Delta exceeds tensor precision") from exc
    new=struct.unpack(fmt,patch)[0]
    if not math.isfinite(new) or new==old:
        raise ValueError("Delta is not representable at this precision")
    if shutil.disk_usage(destination.parent).free<source.stat().st_size+1024*1024:
        raise ValueError("Not enough free disk space for a separate checkpoint")
    created=False
    try:
        fd=os.open(destination,os.O_CREAT|os.O_EXCL|os.O_RDWR,0o600)
        created=True
        with os.fdopen(fd,"w+b") as out,source.open("rb") as original:
            shutil.copyfileobj(original,out,length=1024*1024)
            out.flush()
            # Detect concurrent source changes before applying the edit.
            if fingerprint(destination)!=base or fingerprint(source)!=base:
                raise ValueError("Source changed while copying")
            out.seek(offset)
            out.write(patch)
            out.flush()
            os.fsync(out.fileno())
            out.seek(offset)
            if out.read(width)!=patch:
                raise RuntimeError("Parameter verification failed")
        digest=fingerprint(destination)
        if digest==base or fingerprint(source)!=base:
            raise RuntimeError("Checkpoint integrity verification failed")
        return {"base_sha256":base,"edited_sha256":digest,"tensor":tensor,"index":index,
                "before":old,"after":new,"actual_delta":new-old,"automatically_deployed":False}
    except BaseException:
        if created:
            destination.unlink(missing_ok=True)
        raise
