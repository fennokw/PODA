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
from ..runtime import response_policy
VERSION="single-brain-quality-v1"
POLICY_MIGRATION="single-brain-quality-policy-"+response_policy.VERSION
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
    db.execute("""CREATE TABLE IF NOT EXISTS brain_adapter_quality_cases(
       adapter_id TEXT NOT NULL,role TEXT NOT NULL,ordinal INTEGER NOT NULL,
       prompt TEXT NOT NULL,expected TEXT NOT NULL,split TEXT NOT NULL CHECK(split IN ('target','control')),
       PRIMARY KEY(adapter_id,role,ordinal),
       FOREIGN KEY(adapter_id,role) REFERENCES brain_adapter_quality(adapter_id,role) ON DELETE CASCADE)""")
    db.execute("INSERT OR IGNORE INTO schema_migrations VALUES ('single-brain-quality-replay-v1',?)",(datetime.now(timezone.utc).isoformat(),))
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_quality_retire AFTER UPDATE OF state ON brain_adapters
        WHEN NEW.state='retired' BEGIN DELETE FROM brain_adapter_quality WHERE adapter_id=NEW.id; END""")
    # Quarantine previously deployed artifacts that had only an output-difference
    # check. They remain stored and can be evaluated again under explicit review.
    first=db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(VERSION,datetime.now(timezone.utc).isoformat())).rowcount
    policy_first=db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(POLICY_MIGRATION,datetime.now(timezone.utc).isoformat())).rowcount
    if first or policy_first:
        db.execute("UPDATE brain_adapter_quality SET passed=0")
        db.execute("UPDATE brain_adapters SET state='evaluated',version=version+1 WHERE state='deployed'")
    coding_policy = "single-brain-quality-case-sensitive-code-v1"
    if db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",
                  (coding_policy,datetime.now(timezone.utc).isoformat())).rowcount:
        db.execute("UPDATE brain_adapter_quality SET passed=0 WHERE role='coding'")
        db.execute("""UPDATE brain_adapters SET state='evaluated',version=version+1
            WHERE state='deployed' AND id IN (SELECT adapter_id FROM brain_adapter_quality WHERE role='coding')
            AND id NOT IN (SELECT adapter_id FROM brain_adapter_quality WHERE passed=1)""")
    return bool(first)

def normalized(text):return " ".join(str(text).casefold().split())

def validate_cases(cases,training_inputs=(),role="communication"):
    from ..security.redact import redact_text
    if not MIN_TARGET+MIN_CONTROL<=len(cases)<=24:raise ValueError("Provide 8–24 independently reviewed held-out cases")
    seen=set();out=[]
    train={normalized(x) for x in training_inputs}
    for c in cases:
        if set(c)!={"prompt","expected","split"} or c["split"] not in {"target","control"}:raise ValueError("Invalid case")
        prompt=c["prompt"].strip();expected=c["expected"].strip("\n") if role=="coding" else c["expected"].strip()
        if not prompt or not expected.strip() or len(prompt)>1500 or len(expected)>600:raise ValueError("Invalid case length")
        if redact_text(prompt)!=prompt or redact_text(expected)!=expected:raise ValueError("Recognized secret in suite")
        key=normalized(prompt)
        if key in seen or key in train:raise ValueError("Duplicate or training-set prompt in evaluation")
        seen.add(key);out.append({"prompt":prompt,"expected":expected,"split":c["split"]})
    if sum(c["split"]=="target" for c in out)<MIN_TARGET or sum(c["split"]=="control" for c in out)<MIN_CONTROL:
        raise ValueError("At least 4 target and 4 control cases required")
    return out

def answer_key(role):
    # Identifier case, string literals and indentation can change code semantics.
    if role == "coding":
        return lambda text: str(text).replace("\r\n","\n").strip("\n")
    return normalized


def measure(cases,baseline,candidate,role="communication"):
    key = answer_key(role)
    if len(cases)!=len(baseline) or len(cases)!=len(candidate):raise ValueError("Incomplete evaluation")
    if not all(c.get("verified_loaded") for c in candidate) or any(b.get("verified_loaded") for b in baseline):raise ValueError("Adapter isolation not verified")
    result={}
    for split in ("target","control"):
        idx=[i for i,c in enumerate(cases) if c["split"]==split]
        before=sum(key(baseline[i]["text"])==key(cases[i]["expected"]) for i in idx)
        after=sum(key(candidate[i]["text"])==key(cases[i]["expected"]) for i in idx)
        regressions=sum(key(baseline[i]["text"])==key(cases[i]["expected"]) and key(candidate[i]["text"])!=key(cases[i]["expected"]) for i in idx)
        result[split]={"n":len(idx),"baseline_correct":before,"candidate_correct":after,"regressions":regressions}
    result["passed"]=(result["target"]["candidate_correct"]>result["target"]["baseline_correct"]
                      and result["target"]["regressions"]==0
                      and result["control"]["regressions"]==0
                      and result["control"]["baseline_correct"]>=MIN_CONTROL
                      and result["control"]["candidate_correct"]>=MIN_CONTROL)
    return result

def measure_retention(cases,previous,candidate,role="communication"):
    key = answer_key(role)
    if len(cases)!=len(previous) or len(cases)!=len(candidate) or not all(x.get("verified_loaded") for x in previous+candidate):
        raise ValueError("Incomplete retained evaluation or adapter isolation failure")
    prior=[key(x["text"])==key(c["expected"]) for c,x in zip(cases,previous)]
    after=[key(x["text"])==key(c["expected"]) for c,x in zip(cases,candidate)]
    regressions=sum(a and not b for a,b in zip(prior,after))
    return {"n":len(cases),"prior_correct":sum(prior),"candidate_correct":sum(after),"regressions":regressions,
            "passed":sum(prior)>0 and regressions==0}

def evaluate(identifier,model_id,role,cases,consent,*,public_fixture_diagnostics=None):
    if role not in ROLES or not consent:raise ValueError("Supported role and explicit review required")
    from contextlib import closing
    from ..runtime import inference
    from ..runtime.db import connect
    from . import neural
    record=neural.load(identifier,model_id,evaluation=True)
    with closing(connect()) as db:
        job=db.execute("SELECT id,config_json FROM brain_training_jobs WHERE adapter_id=? AND state='succeeded'",(identifier,)).fetchone()
        training=[r[0] for r in db.execute("""SELECT input FROM brain_training_examples WHERE procedure_id=?
            UNION SELECT e.input FROM brain_training_examples e JOIN brain_training_lineage l ON l.example_id=e.id WHERE l.job_id=?""",
            (record["procedure_id"],job[0] if job else None))]
        prior_id=json.loads(job[1]).get("prior_adapter_id") if job else None
        retained=[]
        if prior_id:
            if not passed(db,prior_id,role):raise ValueError("Prior adapter lacks a passed evaluation for this role")
            retained=[dict(r) for r in db.execute("""SELECT prompt,expected,split FROM brain_adapter_quality_cases
                WHERE adapter_id=? AND role=? ORDER BY ordinal""",(prior_id,role))]
            if not retained:raise ValueError("Prior independent evaluation cases unavailable")
    cases=validate_cases(cases,training,role)
    if {normalized(c["prompt"]) for c in retained} & ({normalized(c["prompt"]) for c in cases}|{normalized(t) for t in training}):
        raise ValueError("Retained evaluation must remain independent of new training and evaluation")
    if len(cases)+len(retained)>96:raise ValueError("Retained evaluation exceeds the bounded 96-case budget")
    actual=inference.compare_brain_adapter_suite(model_id,record,[c["prompt"] for c in cases])
    if actual.get("response_policy")!=response_policy.VERSION:raise ValueError("Evaluation response policy differs")
    metrics=measure(cases,actual["baseline"],actual["candidate"],role)
    if prior_id:
        reference=neural.load(prior_id,model_id,evaluation=True)
        previous=[];candidate=[]
        for i in range(0,len(retained),24):
            batch=retained[i:i+24]
            evaluated=inference.compare_brain_adapter_suite(model_id,record,[c["prompt"] for c in batch],reference=reference)
            if evaluated.get("response_policy")!=response_policy.VERSION:raise ValueError("Retention response policy differs")
            previous.extend(evaluated["reference"]);candidate.extend(evaluated["candidate"])
        retention=measure_retention(retained,previous,candidate,role)
        metrics["retention"]={**retention,"prior_adapter_id":prior_id}
        metrics["passed"]=metrics["passed"] and retention["passed"]
    # Only the explicitly synthetic acceptance harness requests raw output.
    # Never persist it in the production quality registry or expose via UI API.
    if public_fixture_diagnostics is not None:
        public_fixture_diagnostics.extend({"case":c,"baseline":b,"candidate":a} for c,b,a in zip(cases,actual["baseline"],actual["candidate"]))
    digest=hashlib.sha256(json.dumps(cases,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    metrics.update({"suite_hash":digest,"role":role,"response_policy":response_policy.VERSION,"method":"reviewed exact-answer test; narrow role validation, not universal competence",
                    "elapsed_ms":actual["elapsed_ms"],"base_sha256":record["base_sha256"],"adapter_sha256":record["adapter_sha256"]})
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        updated=db.execute("""UPDATE brain_adapters SET state='evaluated',version=version+1
           WHERE id=? AND version=? AND state IN ('candidate','evaluated')""",(identifier,record["version"]))
        if updated.rowcount!=1:raise ValueError("Adapter changed during evaluation")
        db.execute("INSERT OR REPLACE INTO brain_adapter_quality VALUES(?,?,?,?,?,?,?,?)",(identifier,role,record["base_sha256"],record["adapter_sha256"],digest,json.dumps(metrics,allow_nan=False),int(metrics["passed"]),datetime.now(timezone.utc).isoformat()))
        if metrics["passed"]:
            db.execute("DELETE FROM brain_adapter_quality_cases WHERE adapter_id=? AND role=?",(identifier,role))
            db.executemany("INSERT INTO brain_adapter_quality_cases VALUES(?,?,?,?,?,?)",
                [(identifier,role,i,c["prompt"],c["expected"],c["split"]) for i,c in enumerate([*retained,*cases])])
        else:
            db.execute("DELETE FROM brain_adapter_quality_cases WHERE adapter_id=? AND role=?",(identifier,role))
        neural.revision(db,identifier,"evaluated")
    return metrics

def passed(db,identifier,role=None):
    return bool(db.execute("""SELECT 1 FROM brain_adapter_quality q JOIN brain_adapters a ON a.id=q.adapter_id
      WHERE q.adapter_id=? AND q.passed=1 AND q.base_sha256=a.base_sha256 AND q.adapter_sha256=a.adapter_sha256
      AND json_extract(q.metrics_json,'$.response_policy')=? AND (? IS NULL OR q.role=?)""",(identifier,response_policy.VERSION,role,role)).fetchone())

def list_quality(db):
    from .graph import query_rows
    return query_rows(db,"SELECT * FROM brain_adapter_quality ORDER BY recorded_at DESC LIMIT 100")
