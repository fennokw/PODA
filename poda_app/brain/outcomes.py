"""Durable outcome evidence and conservative, read-only effect recovery.

The mutation receipt remains historical. A later matching observation establishes
the intended state now, not who caused it. It never authorizes another mutation.
Only built-in, exact, typed comparisons are supported; unknown or ambiguous
effects require explicit human inspection. No arbitrary verifier code.
"""
from contextlib import closing
from contextvars import ContextVar
from dataclasses import replace
import hashlib
import json
import os
import uuid
from . import objectives

VERSION="single-brain-outcome-evidence-v1"
BATCH=ContextVar("brain_outcome_batch",default=None)
MAX_INSPECTIONS=5

def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS brain_dispatch_clock(
        seq INTEGER PRIMARY KEY AUTOINCREMENT,receipt_id TEXT NOT NULL UNIQUE
        REFERENCES action_receipts(id) ON DELETE CASCADE,domain TEXT NOT NULL,mutating INTEGER NOT NULL)""")
    db.execute("""CREATE INDEX IF NOT EXISTS brain_dispatch_clock_domain ON brain_dispatch_clock(domain,mutating,seq)""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_domain_write_watermarks(
        domain TEXT PRIMARY KEY,seq INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_goal_write_watermarks(
        objective_id TEXT PRIMARY KEY REFERENCES brain_objectives(id) ON DELETE CASCADE,seq INTEGER NOT NULL)""")
    # Watermarks survive receipt retirement; removing a later write cannot
    # resurrect an earlier observation.
    db.execute("""INSERT INTO brain_domain_write_watermarks SELECT domain,MAX(seq)
        FROM brain_dispatch_clock WHERE mutating=1 GROUP BY domain
        ON CONFLICT(domain) DO UPDATE SET seq=MAX(seq,excluded.seq)""")
    db.execute("""INSERT INTO brain_goal_write_watermarks SELECT d.objective_id,MAX(c.seq)
        FROM brain_dispatch_clock c JOIN brain_dispatch_contracts d ON d.receipt_id=c.receipt_id
        WHERE c.mutating=1 AND d.objective_id IS NOT NULL GROUP BY d.objective_id
        ON CONFLICT(objective_id) DO UPDATE SET seq=MAX(seq,excluded.seq)""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_readback_proofs(
        criterion_id TEXT NOT NULL REFERENCES brain_objective_criteria(id) ON DELETE CASCADE,
        receipt_id TEXT NOT NULL REFERENCES action_receipts(id) ON DELETE CASCADE,
        objective_version INTEGER NOT NULL,comparison_hash TEXT NOT NULL,
        matched INTEGER NOT NULL CHECK(matched IN (0,1)),batch_id TEXT,observed_at TEXT NOT NULL,
        PRIMARY KEY(criterion_id,receipt_id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_native_block_revisions(
        receipt_id TEXT PRIMARY KEY REFERENCES action_receipts(id) ON DELETE CASCADE,
        objective_id TEXT NOT NULL REFERENCES brain_objectives(id) ON DELETE CASCADE,
        old_version INTEGER NOT NULL,new_version INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_terminal_proofs(
        receipt_id TEXT PRIMARY KEY REFERENCES action_receipts(id) ON DELETE CASCADE,
        criterion TEXT NOT NULL,comparison_hash TEXT NOT NULL,observed_at TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_recovery_cases(
        id TEXT PRIMARY KEY,receipt_id TEXT UNIQUE REFERENCES action_receipts(id) ON DELETE SET NULL,
        objective_id TEXT NOT NULL REFERENCES brain_objectives(id) ON DELETE CASCADE,
        request_id TEXT,tool TEXT NOT NULL,args_hash TEXT NOT NULL,domain TEXT NOT NULL,
        resources_json TEXT NOT NULL,descriptor_json TEXT,
        state TEXT NOT NULL CHECK(state IN ('claimed','observed','uncertain','matched','reviewed')),
        proof_receipt TEXT REFERENCES action_receipts(id) ON DELETE SET NULL,
        inspections INTEGER NOT NULL DEFAULT 0,updated_at TEXT NOT NULL)""")
    db.execute("""CREATE INDEX IF NOT EXISTS brain_recovery_goal ON brain_recovery_cases(objective_id,state)""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_recovery_observations(
        case_id TEXT NOT NULL REFERENCES brain_recovery_cases(id) ON DELETE CASCADE,
        receipt_id TEXT NOT NULL REFERENCES action_receipts(id) ON DELETE CASCADE,
        objective_version INTEGER NOT NULL,matched INTEGER NOT NULL CHECK(matched IN (0,1)),
        descriptor_hash TEXT NOT NULL,observed_at TEXT NOT NULL,PRIMARY KEY(case_id,receipt_id))""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_outcome_receipt_removed BEFORE DELETE ON action_receipts BEGIN
        UPDATE brain_objectives SET state='blocked',version=version+1,updated_at=STRFTIME('%Y-%m-%dT%H:%M:%fZ','now')
        WHERE state='completed' AND id IN (
          SELECT objective_id FROM brain_goal_verifications WHERE receipt_id=OLD.id
          UNION SELECT objective_id FROM brain_recovery_cases WHERE proof_receipt=OLD.id OR receipt_id=OLD.id);
        UPDATE brain_recovery_cases SET state='uncertain',proof_receipt=NULL
        WHERE proof_receipt=OLD.id OR receipt_id=OLD.id;
        END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_outcome_source_retired AFTER UPDATE OF state ON brain_events
        WHEN NEW.state='deleted' BEGIN
        DELETE FROM brain_recovery_cases WHERE request_id=NEW.id;
        END""")
    _migrate_uncertain(db)
    db.execute("INSERT OR IGNORE INTO schema_migrations VALUES(?,?)",(VERSION,objectives.now()))

def supported(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='brain_recovery_cases'").fetchone())

def claim_clock(db,rid,tool,mutating):
    from .execution import domain
    resource=domain(tool)
    seq=db.execute("INSERT INTO brain_dispatch_clock(receipt_id,domain,mutating) VALUES(?,?,?)",(rid,resource,int(mutating))).lastrowid
    if mutating:
        db.execute("INSERT INTO brain_domain_write_watermarks VALUES(?,?) ON CONFLICT(domain) DO UPDATE SET seq=excluded.seq",(resource,seq))
        goal=db.execute("SELECT objective_id FROM brain_dispatch_contracts WHERE receipt_id=?",(rid,)).fetchone()
        if goal and goal[0]:
            db.execute("INSERT INTO brain_goal_write_watermarks VALUES(?,?) ON CONFLICT(objective_id) DO UPDATE SET seq=excluded.seq",(goal[0],seq))

def fresh_clock(db,rid,goal):
    """Order actual claims, not receipt creation. A conflicting later write,
    including from a different objective, invalidates an uncommitted comparison."""
    return bool(db.execute("""SELECT 1 FROM brain_dispatch_clock c WHERE c.receipt_id=? AND c.mutating=0
        AND NOT EXISTS(SELECT 1 FROM brain_domain_write_watermarks w WHERE w.domain=c.domain AND w.seq>c.seq)
        AND NOT EXISTS(SELECT 1 FROM brain_goal_write_watermarks w WHERE w.objective_id=? AND w.seq>c.seq)""",(rid,goal)).fetchone())

def _hash(value):
    from .execution import args_hash
    return args_hash(value)

def criterion_hash(tool,args,field,expected):
    return _hash([tool,args,field,expected])

def record_criterion(db,cid,rid,goal,tool,args,field,expected,matched):
    version=db.execute("SELECT version FROM brain_objectives WHERE id=?",(goal,)).fetchone()[0]
    batch=BATCH.get()
    return bool(db.execute("""INSERT OR IGNORE INTO brain_readback_proofs
        VALUES(?,?,?,?,?,?,?)""",(cid,rid,version,criterion_hash(tool,args,field,expected),int(matched),batch,objectives.now())).rowcount)

def criteria_ready(db,goal):
    from .execution import fresh_observation
    rows=db.execute("""SELECT c.*,p.objective_version,p.comparison_hash,p.matched,p.batch_id,o.version AS current_version
        FROM brain_objective_criteria c JOIN brain_objectives o ON o.id=c.objective_id
        LEFT JOIN brain_readback_proofs p ON p.criterion_id=c.id AND p.receipt_id=c.receipt_id
        WHERE c.objective_id=?""",(goal,)).fetchall()
    if not rows:return False
    batches=set()
    for r in rows:
        if (not r["receipt_id"] or r["matched"]!=1 or r["objective_version"]!=r["current_version"]
            or r["comparison_hash"]!=criterion_hash(r["tool"],json.loads(r["args_json"]),r["field"],json.loads(r["expected_json"]))
            or not fresh_observation(db,goal,r["receipt_id"])):return False
        batches.add(r["batch_id"])
    return len(rows)==1 or (len(batches)==1 and None not in batches)

def native_recovery_revision(db,goal,version,pid,rid):
    """Only an internal block caused by this exact failed native dispatch may
    advance a pinned resolution. Caller must establish no-input preflight failure
    and obtain fresh observations/tickets before proposing another action."""
    row=db.execute("""SELECT o.version,o.state,v.objective_version,c.tool,c.state,r.outcome,
        b.old_version,b.new_version,p.status,p.receipt_ids_json
        FROM brain_objectives o JOIN brain_proposal_contracts pc ON pc.objective_id=o.id
        JOIN agent_proposals p ON p.id=pc.proposal_id
        JOIN brain_dispatch_contracts c ON c.contract_id=pc.contract_id AND c.objective_id=o.id
        JOIN brain_dispatch_revisions v ON v.receipt_id=c.receipt_id
        JOIN action_receipts r ON r.id=c.receipt_id
        LEFT JOIN brain_native_block_revisions b ON b.receipt_id=r.id
        WHERE o.id=? AND p.id=? AND r.id=?""",(goal,pid,rid)).fetchone()
    if not row or row[1] not in {"active","blocked"} or row[2]!=version or row[3] not in {"desktop_native_connect","desktop_native_action","desktop_native_point"} or row[4]!="dispatched" or row[5] in {"succeeded","submitted","running"} or row[8]!="failed" or rid not in json.loads(row[9]):return None
    if row[0]==version:return version
    if row[0]==version+1 and row[1]=="blocked" and (row[6],row[7])==(version,version+1):return row[0]
    return None


def record_terminal(db,rid,tool,args,payload):
    """Trusted observation adapters publish facts, not a model success string."""
    if tool=="desktop_native_windows":
        windows=payload.get("windows")
        if not isinstance(windows,list) or not windows or not all(isinstance(w,dict) and w.get("id") for w in windows):return
        if payload.get("bundle")!=args.get("bundle") or payload.get("pid")!=args.get("pid"):return
        name="app_window_detected"
        facts=[args.get("bundle"),args.get("pid"),[w["id"] for w in windows]]
    elif tool=="desktop_native_virtualdj_verify":
        if (payload.get("verified") is not True or payload.get("deck")!=args.get("deck")
            or payload.get("track_hash")!=args.get("track_hash") or not args.get("track_hash")):return
        name="virtualdj_playhead";facts=[args.get("scope"),args.get("deck"),args.get("track_hash"),True]
    else:return
    db.execute("INSERT OR IGNORE INTO brain_terminal_proofs VALUES(?,?,?,?)",(rid,name,_hash(facts),objectives.now()))

def terminal_proven(db,rid,criterion):
    return bool(db.execute("SELECT 1 FROM brain_terminal_proofs WHERE receipt_id=? AND criterion=?",(rid,criterion)).fetchone())

def _resources(tool,args):
    """Conservative stable target identity. Unknown identity conflicts with
    the entire domain, rather than guessing that a retry is unrelated."""
    if tool in {"fs_write","fs_edit","fs_trash","fs_move"}:
        names=[args.get("src"),args.get("dst")] if tool=="fs_move" else [args.get("path")]
        return [_hash(["file",os.path.normcase(os.path.abspath(os.path.expanduser(p)))]) for p in names if isinstance(p,str) and p]
    if tool=="sandbox_write" and args.get("path"):
        # Case-fold conservatively for case-insensitive filesystems.
        return [_hash(["sandbox",args["path"].casefold()])]
    if tool in {"mail_mark","mail_move"} and args.get("account_id") and args.get("message_id"):
        return [_hash(["mail",args["account_id"],args["message_id"]])]
    if tool in {"notion_calendar_update","notion_calendar_archive"} and args.get("page_id"):
        return [_hash(["calendar",args["page_id"]])]
    if tool=="workload_update" and args.get("item_id"):return [_hash(["workload",args["item_id"]])]
    if tool=="project_task_update" and args.get("task_id"):return [_hash(["workload",args["task_id"]])]
    return []

def descriptor(tool,args):
    """Exact readback condition known before effect. Rendered/edited file bytes
    are filled in by the existing materialized write claim, not by the model."""
    if tool=="fs_write" and isinstance(args.get("content"),str) and args.get("path"):
        return {"tool":"fs_read","args":{"path":args["path"]},"field":"sha256","expected":hashlib.sha256(args["content"].encode()).hexdigest()}
    if tool=="mail_mark" and args.get("account_id") and args.get("message_id"):
        action=args.get("action")
        fields={"mark_read":("read",True),"mark_unread":("read",False),"flag":("flagged",True),"unflag":("flagged",False)}
        if action in fields:
            field,expected=fields[action]
            return {"tool":"mail_read","args":{"account_id":args["account_id"],"message_id":args["message_id"]},"field":field,"expected":expected}
    if tool=="workload_update" and args.get("item_id"):
        fields={k:v for k,v in args.items() if k in {"title","status","progress","deadline","user_minutes","actual_minutes"} and v is not None}
        if fields:return {"tool":"workload_details","args":{"item_id":args["item_id"]},"field":"fields","expected":fields}
    if tool in {"notion_calendar_update","notion_calendar_archive"} and args.get("page_id"):
        # The already pinned calendar binding is local context, not a fresh
        # provider lookup while holding the receipt writer transaction.
        from ..connectors.calendar.service import _expected
        source=_expected.get()
        if not source:return None
        if tool=="notion_calendar_archive":fields={"archived":True}
        else:
            if any(k in args for k in ("commitment","area","completed","task_kind","event_kind")):return None
            fields={k:args[k] for k in ("title","start","end") if args.get(k)}
            if not fields:return None
            fields["archived"]=False
        return {"tool":"notion_calendar_read","args":{k:source[k] for k in ("provider","data_source_id")}|{"page_id":args["page_id"]},"field":"fields","expected":fields}
    return None

def _safe_descriptor(desc):
    from ..security.redact import redact_obj
    return desc if desc and redact_obj(desc)==desc else None

def _migrate_uncertain(db):
    """Do not guess a materialized target from old, redacted receipts.
    Preserve legacy unresolved effects and allow exact readback only if the
    original immutable argument digest can be recovered."""
    from .execution import domain,canonical,args_hash
    cols={r[1] for r in db.execute("PRAGMA table_info(action_receipts)")}
    if "args_json" not in cols:return
    for r in db.execute("""SELECT c.receipt_id,c.objective_id,c.request_id,c.tool,c.args_hash,r.args_json
        FROM brain_dispatch_contracts c JOIN action_receipts r ON r.id=c.receipt_id
        LEFT JOIN brain_provider_dispatches p ON p.receipt_id=c.receipt_id
        WHERE c.objective_id IS NOT NULL AND c.state='dispatched' AND c.mutating=1
        AND c.tool NOT LIKE 'desktop%' AND p.parent_receipt_id IS NULL
        AND (r.outcome!='succeeded' OR COALESCE(r.verification,'')='')
        AND NOT EXISTS(SELECT 1 FROM brain_recovery_cases old WHERE old.receipt_id=c.receipt_id)""").fetchall():
        rid,goal,source,tool,digest,raw=r
        try:
            args=json.loads(raw or "{}")
            if not isinstance(args,dict) or args_hash(args)!=digest:args={}
        except (ValueError,TypeError):args={}
        # Calendar binding and transformed file bytes cannot be reconstructed
        # from the current connector or current file.
        desc=_safe_descriptor(descriptor(tool,args)) if args and tool in {"fs_write","mail_mark","workload_update"} else None
        if not db.execute("SELECT 1 FROM brain_dispatch_clock WHERE receipt_id=?",(rid,)).fetchone():claim_clock(db,rid,tool,True)
        db.execute("""INSERT INTO brain_recovery_cases VALUES(?,?,?,?,?,?,?,?,?,'uncertain',NULL,0,?)""",
            (rid,rid,goal,source,tool,digest,domain(tool),canonical(_resources(tool,args)),canonical(desc) if desc else None,objectives.now()))

def claim_effect(db,rid,current,tool,args,mutating):
    from .execution import domain,args_hash,canonical
    # Native input has a separate one-shot ticket and fresh-window-observation
    # recovery path. Do not reinterpret ordinary submitted UI input as failure.
    if not current.objective or not mutating or tool.startswith("desktop"):return
    desc=_safe_descriptor(descriptor(tool,args or {}))
    db.execute("""INSERT INTO brain_recovery_cases VALUES(?,?,?,?,?,?,?,?,?,'claimed',NULL,0,?)""",
        (rid,rid,current.objective,current.request,tool,args_hash(args),domain(tool),canonical(_resources(tool,args or {})),
         canonical(desc) if desc else None,objectives.now()))

def materialized_file(db,rid,tool,path,digest):
    """Called only in a successfully validated materialized local effect claim."""
    from .execution import canonical
    if tool not in {"fs_write","fs_edit","sandbox_write"}:return
    desc=_safe_descriptor({"tool":"sandbox_read" if tool=="sandbox_write" else "fs_read","args":{"path":path},"field":"sha256","expected":digest})
    db.execute("""UPDATE brain_recovery_cases SET descriptor_json=?,resources_json=?,updated_at=?
        WHERE receipt_id=? AND state='claimed' AND tool=?""",
        (canonical(desc) if desc else None,canonical(_resources(tool,{"path":path})),objectives.now(),rid,tool))

def _case_state(row):
    state=row["state"]
    if state=="matched" and row["proof_receipt"] is None:return "uncertain"
    if state=="observed" and (row["receipt_id"] is None or row["outcome"]!="succeeded" or not row["verification"]):return "uncertain"
    # A committed receipt but missing observation transaction is uncertain,
    # even if the process died after the effect succeeded.
    if state=="claimed" and row["outcome"]!="running":return "uncertain"
    return state

def cases(db,goal):
    if not supported(db):return []
    return [dict(r) for r in db.execute("""SELECT c.*,r.outcome,r.verification FROM brain_recovery_cases c
        LEFT JOIN action_receipts r ON r.id=c.receipt_id WHERE c.objective_id=? ORDER BY c.rowid""",(goal,))]

def mutation_reason(db,goal,tool,args,mutating):
    if not goal or not mutating or not supported(db):return None
    from .execution import domain
    resources=set(_resources(tool,args or {}));d=domain(tool)
    for row in cases(db,goal):
        state=_case_state(row)
        if state=="observed":continue
        if row["tool"]==tool and row["args_hash"]==_hash(args):
            return "A previously claimed uncertain mutation must not be replayed; inspect its original effect."
        if state in {"matched","reviewed"}:continue
        old=set(json.loads(row["resources_json"]))
        # An unresolved filesystem effect can be aliased by a symlink or by
        # arbitrary code. Only exact sandbox names have a self-contained namespace.
        file_alias=d=="filesystem" and (row["tool"]!="sandbox_write" or tool!="sandbox_write")
        if row["domain"]==d and (file_alias or not old or not resources or old.intersection(resources)):
            return "A prior effect on this resource is unresolved. Inspect it before proposing another change."
    return None

def unresolved(db,goal):
    return any(_case_state(r) not in {"observed","matched","reviewed"} for r in cases(db,goal))

def recovered(db,rid):
    if not rid or not supported(db):return False
    row=db.execute("""SELECT c.descriptor_json,o.descriptor_hash FROM brain_recovery_cases c JOIN brain_recovery_observations o
        ON o.case_id=c.id AND o.receipt_id=c.proof_receipt JOIN action_receipts r ON r.id=o.receipt_id
        JOIN brain_dispatch_contracts d ON d.receipt_id=r.id
        WHERE c.receipt_id=? AND c.state='matched' AND o.matched=1 AND r.outcome='succeeded'
        AND r.verification IS NOT NULL AND r.verification!=''
        AND d.state='dispatched' AND d.mutating=0 AND d.objective_id=c.objective_id""",(rid,)).fetchone()
    return bool(row and row[0] and _hash(json.loads(row[0]))==row[1])

def mutation_result_matches(db,rid,result):
    """Check exact materialized file bytes, not arbitrary success text.
    Other providers retain their own typed read-after-write verifiers."""
    row=db.execute("SELECT descriptor_json,tool FROM brain_recovery_cases WHERE receipt_id=?",(rid,)).fetchone()
    if not row or row[1] not in {"fs_write","fs_edit","sandbox_write"} or not row[0]:return None
    desc=json.loads(row[0]);payload=result.get("result")
    if not isinstance(payload,dict):return False
    from .execution import check_value
    return check_value(desc["tool"],desc["field"],desc["expected"],desc["args"],payload)

def record_mutation(db,rid,result):
    row=db.execute("SELECT outcome,verification FROM action_receipts WHERE id=?",(rid,)).fetchone()
    payload=result.get("result")
    observed=bool(row and row[0]=="succeeded" and row[1] and result.get("ok")
        and not (isinstance(payload,dict) and (payload.get("verified") is False or payload.get("timed_out")))
        and mutation_result_matches(db,rid,result) is not False)
    db.execute("UPDATE brain_recovery_cases SET state=?,updated_at=? WHERE receipt_id=? AND state='claimed'",
        ("observed" if observed else "uncertain",objectives.now(),rid))

def _compare(desc,tool,args,payload):
    from .execution import check_value,canonical
    if desc["tool"]!=tool or any(args.get(k)!=v for k,v in desc["args"].items()):return None
    field=desc["field"];expected=desc["expected"]
    if field!="fields":return check_value(tool,field,expected,desc["args"],payload)
    if tool=="workload_details":
        if payload.get("id")!=desc["args"]["item_id"]:return False
    elif tool=="notion_calendar_read":
        if any(payload.get(k)!=v for k,v in desc["args"].items()):return False
    else:return False
    try:
        from .verification import _time
        return all(k in payload and (_time(payload[k])==_time(v) if tool=="notion_calendar_read" and k in {"start","end"} else canonical(payload[k])==canonical(v)) for k,v in expected.items())
    except (ValueError,TypeError,KeyError):return False

def observe_recovery(db,goal,rid,tool,args,payload):
    for row in cases(db,goal):
        if _case_state(row)!="uncertain" or not row["descriptor_json"]:continue
        desc=json.loads(row["descriptor_json"])
        matched=_compare(desc,tool,args,payload)
        if matched is None:continue
        version=db.execute("SELECT version FROM brain_objectives WHERE id=?",(goal,)).fetchone()[0]
        # Explicit readback is newer than the effect's actual claim, not just
        # newer than its receipt creation. Legacy/missing claims cannot be inferred.
        order=db.execute("""SELECT a.seq<b.seq FROM brain_dispatch_clock a,brain_dispatch_clock b
            WHERE a.receipt_id=? AND b.receipt_id=?""",(row["receipt_id"],rid)).fetchone()
        if not order or not order[0]:continue
        added=db.execute("INSERT OR IGNORE INTO brain_recovery_observations VALUES(?,?,?,?,?,?)",
            (row["id"],rid,version,int(matched),_hash(desc),objectives.now())).rowcount
        if matched and added:
            db.execute("UPDATE brain_recovery_cases SET state='matched',proof_receipt=?,updated_at=? WHERE id=?",
                (rid,objectives.now(),row["id"]))

def _current_case(db,goal,case,version):
    row=db.execute("SELECT session_id,version,state FROM brain_objectives WHERE id=?",(goal,)).fetchone()
    if not row or row[1]!=version or row[2] not in {"active","blocked"}:raise ValueError("Objective changed or is not reviewable")
    match=next((r for r in cases(db,goal) if r["id"]==case),None)
    if not match or _case_state(match)!="uncertain":raise ValueError("No unresolved effect to inspect")
    if match["outcome"]=="running":raise ValueError("Effect is still running")
    return row[0],match

def inspect(goal,case,version,confirm):
    """Explicit read-only recovery against the exact previously claimed target."""
    from . import execution
    from ..agent import tools
    from ..runtime.db import connect
    if not confirm:raise ValueError("Explicit inspection consent required")
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        session,row=_current_case(db,goal,case,version)
        if not row["descriptor_json"]:raise ValueError("No safe automatic readback; inspect this effect manually")
        desc=json.loads(row["descriptor_json"])
        if row["inspections"]>=MAX_INSPECTIONS:raise ValueError("Inspection budget exhausted; manual review required")
        tool=desc["tool"];args=tools.validate_args(tool,desc["args"])
        if tool not in execution.READBACK and tool!="workload_details":raise ValueError("Unsupported recovery observation")
        if tools.TOOLS[tool]["mutating"]:raise ValueError("Recovery may not mutate")
        db.execute("UPDATE brain_recovery_cases SET inspections=inspections+1 WHERE id=?",(case,))
    with execution.scope(goal=goal,session=session) as scope:
        with execution._activate(replace(scope,objective_version=version,exact=(execution.call_key(tool,args),))):
            run=tools.execute(tool,args,approved=False,session_id=session)
    with closing(connect()) as db:
        return {"receipt_id":run["receipt"]["id"],"outcome":run["receipt"]["outcome"],"recovery":details(db,goal)["recoveries"]}

def resume_ready(db,goal):
    """Only explicit resume after exact reconciled effects; never restore an old proposal."""
    from . import progression
    if not any(_case_state(r)=="matched" and recovered(db,r["receipt_id"]) for r in cases(db,goal)):return False
    if progression._uncertain(db,goal):return False
    return not db.execute("""SELECT 1 FROM brain_objective_checkpoints c JOIN agent_proposals p ON p.id=c.proposal_id
        WHERE c.objective_id=? AND p.status IN ('pending','running')""",(goal,)).fetchone() and not db.execute(
        "SELECT 1 FROM brain_dispatch_contracts WHERE objective_id=? AND tool LIKE 'desktop%'",(goal,)).fetchone()


def acknowledge(db,goal,case,version,confirm):
    """User records manual inspection, not a verified outcome. The exact old
    operation remains fenced; a different correction needs a fresh proposal."""
    if not confirm:raise ValueError("Explicit manual review required")
    _,row=_current_case(db,goal,case,version)
    if row["descriptor_json"] and row["inspections"]==0:
        raise ValueError("Attempt exact readback before recording manual inspection")
    if db.execute("UPDATE brain_objectives SET version=version+1,updated_at=? WHERE id=? AND version=?",
        (objectives.now(),goal,version)).rowcount!=1:raise ValueError("Objective changed during review")
    db.execute("UPDATE brain_recovery_cases SET state='reviewed',updated_at=? WHERE id=?",(objectives.now(),case))
    return version+1

def recover(db):
    """Startup: an abandoned claimed effect never becomes permission to retry."""
    if not supported(db):return
    from . import progress
    for goal, in db.execute("SELECT DISTINCT objective_id FROM brain_recovery_cases WHERE state='claimed'").fetchall():
        progress.update_state(db,goal,"blocked")
    db.execute("UPDATE brain_recovery_cases SET state='uncertain',updated_at=? WHERE state='claimed'",(objectives.now(),))
    db.execute("""UPDATE action_receipts SET outcome='unverified',verification=NULL
        WHERE outcome='running' AND id IN (SELECT receipt_id FROM brain_recovery_cases WHERE state='uncertain')""")

def details(db,goal):
    if not supported(db):return {}
    rows=[]
    for r in cases(db,goal):
        state=_case_state(r)
        if state=="observed":continue
        desc=json.loads(r["descriptor_json"]) if r["descriptor_json"] else None
        rows.append({"id":r["id"],"receipt_id":r["receipt_id"],"tool":r["tool"],"state":state,
            "readback":desc,"proof_receipt":r["proof_receipt"],"inspections":r["inspections"],
            "max_inspections":MAX_INSPECTIONS,"observations":[dict(x) for x in db.execute(
                "SELECT receipt_id,matched,observed_at FROM brain_recovery_observations WHERE case_id=? ORDER BY rowid DESC LIMIT 10",(r["id"],))]})
    proof=[dict(r) for r in db.execute("""SELECT p.criterion_id,p.receipt_id,p.matched,p.observed_at,
        p.objective_version,p.batch_id FROM brain_readback_proofs p JOIN brain_objective_criteria c ON c.id=p.criterion_id
        WHERE c.objective_id=? ORDER BY p.rowid DESC LIMIT 100""",(goal,))]
    return {"recoveries":rows[-50:],"readback_evidence":proof}
