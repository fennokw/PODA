"""Role-bound real-model evaluation. A changed answer is not an improvement.

Exact-answer cases deliberately measure narrow, reproducible abilities. No
model grades itself. A suite must be reviewed, independent of training inputs,
and include target and regression controls. An unvalidated role cannot select
an adapter. No role ever alters permission policy.
"""
import json
import re
from datetime import datetime,timezone
import hashlib
VERSION="single-brain-quality-v1"
ROLES={"communication","reasoning","coding"}
MIN_TARGET=4
MIN_CONTROL=4

def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS brain_adapter_quality(
      adapter_id TEXT NOT NULL REFERENCES brain_adapters(id) ON DELETE CASCADE,
      role TEXT NOT NULL,base_sha256 TEXT NOT NULL,adapter_sha256 TEXT NOT NULL,
      suite_hash TEXT NOT NULL,metrics_json TEXT NOT NULL,passed INTEGER NOT NULL,
      recorded_at TEXT NOT NULL,PRIMARY KEY(adapter_id,role))""")
    db.execute("""CREATE INDEX IF NOT EXISTS brain_quality_role ON brain_adapter_quality(role,passed)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_quality_retire AFTER UPDATE OF state ON brain_adapters
        WHEN NEW.state='retired' BEGIN DELETE FROM brain_adapter_quality WHERE adapter_id=NEW.id; END""")
    # Quarantine previously deployed artifacts that had only an output-difference
    # check. They remain stored and can be evaluated again under explicit review.
    first=db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(VERSION,datetime.now(timezone.utc).isoformat())).rowcount
    if first:db.execute("UPDATE brain_adapters SET state='evaluated',version=version+1 WHERE state='deployed'")
    return bool(first)

def normalized(text):return " ".join(str(text).casefold().split())

def validate_cases(cases,training_inputs=()):
    from ..security.redact import redact_text
    if not MIN_TARGET+MIN_CONTROL<=len(cases)<=24:raise ValueError("Provide 8–24 independently reviewed held-out cases")
    seen=set();out=[]
    train={normalized(x) for x in training_inputs}
    for c in cases:
        if set(c)!={"prompt","expected","split"} or c["split"] not in {"target","control"}:raise ValueError("Invalid case")
        prompt=c["prompt"].strip();expected=c["expected"].strip()
        if not prompt or not expected or len(prompt)>1500 or len(expected)>600:raise ValueError("Invalid case length")
        if redact_text(prompt)!=prompt or redact_text(expected)!=expected:raise ValueError("Recognized secret in suite")
        key=normalized(prompt)
        if key in seen or key in train:raise ValueError("Duplicate or training-set prompt in evaluation")
        seen.add(key);out.append({"prompt":prompt,"expected":expected,"split":c["split"]})
    if sum(c["split"]=="target" for c in out)<MIN_TARGET or sum(c["split"]=="control" for c in out)<MIN_CONTROL:
        raise ValueError("At least 4 target and 4 control cases required")
    return out

def measure(cases,baseline,candidate):
    if len(cases)!=len(baseline) or len(cases)!=len(candidate):raise ValueError("Incomplete evaluation")
    if not all(c.get("verified_loaded") for c in candidate) or any(b.get("verified_loaded") for b in baseline):raise ValueError("Adapter isolation not verified")
    result={}
    for split in ("target","control"):
        idx=[i for i,c in enumerate(cases) if c["split"]==split]
        before=sum(normalized(baseline[i]["text"])==normalized(cases[i]["expected"]) for i in idx)
        after=sum(normalized(candidate[i]["text"])==normalized(cases[i]["expected"]) for i in idx)
        regressions=sum(normalized(baseline[i]["text"])==normalized(cases[i]["expected"]) and normalized(candidate[i]["text"])!=normalized(cases[i]["expected"]) for i in idx)
        result[split]={"n":len(idx),"baseline_correct":before,"candidate_correct":after,"regressions":regressions}
    result["passed"]=(result["target"]["candidate_correct"]>result["target"]["baseline_correct"]
                      and result["target"]["regressions"]==0
                      and result["control"]["regressions"]==0
                      and result["control"]["baseline_correct"]>=MIN_CONTROL
                      and result["control"]["candidate_correct"]>=MIN_CONTROL)
    return result

def evaluate(identifier,model_id,role,cases,consent,*,public_fixture_diagnostics=None):
    if role not in ROLES or not consent:raise ValueError("Supported role and explicit review required")
    from contextlib import closing
    from ..runtime import inference
    from ..runtime.db import connect
    from . import neural
    record=neural.load(identifier,model_id,evaluation=True)
    with closing(connect()) as db:
        training=[r[0] for r in db.execute("SELECT input FROM brain_training_examples WHERE procedure_id=?",(record["procedure_id"],))]
    cases=validate_cases(cases,training)
    actual=inference.compare_brain_adapter_suite(model_id,record,[c["prompt"] for c in cases])
    metrics=measure(cases,actual["baseline"],actual["candidate"])
    # Only the explicitly synthetic acceptance harness requests raw output.
    # Never persist it in the production quality registry or expose via UI API.
    if public_fixture_diagnostics is not None:
        public_fixture_diagnostics.extend({"case":c,"baseline":b,"candidate":a} for c,b,a in zip(cases,actual["baseline"],actual["candidate"]))
    digest=hashlib.sha256(json.dumps(cases,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    metrics.update({"suite_hash":digest,"role":role,"method":"reviewed exact-answer test; narrow role validation, not universal competence",
                    "elapsed_ms":actual["elapsed_ms"],"base_sha256":record["base_sha256"],"adapter_sha256":record["adapter_sha256"]})
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        updated=db.execute("""UPDATE brain_adapters SET state='evaluated',version=version+1
           WHERE id=? AND version=? AND state IN ('candidate','evaluated')""",(identifier,record["version"]))
        if updated.rowcount!=1:raise ValueError("Adapter changed during evaluation")
        db.execute("INSERT OR REPLACE INTO brain_adapter_quality VALUES(?,?,?,?,?,?,?,?)",(identifier,role,record["base_sha256"],record["adapter_sha256"],digest,json.dumps(metrics,allow_nan=False),int(metrics["passed"]),datetime.now(timezone.utc).isoformat()))
        neural.revision(db,identifier,"evaluated")
    return metrics

def passed(db,identifier,role=None):
    return bool(db.execute("""SELECT 1 FROM brain_adapter_quality q JOIN brain_adapters a ON a.id=q.adapter_id
      WHERE q.adapter_id=? AND q.passed=1 AND q.base_sha256=a.base_sha256 AND q.adapter_sha256=a.adapter_sha256
      AND (? IS NULL OR q.role=?)""",(identifier,role,role)).fetchone())

def list_quality(db):
    from .graph import query_rows
    return query_rows(db,"SELECT * FROM brain_adapter_quality ORDER BY recorded_at DESC LIMIT 100")
