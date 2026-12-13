"""Reviewed reusable workflow evidence, never a source of execution authority."""
from datetime import datetime,timezone
import json
from .graph import query_rows
VERSION="single-brain-consolidation-v1"
PROOF_VERSION="single-brain-workflow-proof-set-v3"

def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS brain_workflow_lessons(
      procedure_id TEXT PRIMARY KEY REFERENCES brain_procedures(id) ON DELETE CASCADE,
      objective_id TEXT NOT NULL REFERENCES brain_objectives(id) ON DELETE CASCADE,
      verification_receipt_id TEXT NOT NULL REFERENCES action_receipts(id) ON DELETE CASCADE,
      criterion TEXT NOT NULL, recorded_at TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_workflow_evidence(
        procedure_id TEXT NOT NULL REFERENCES brain_workflow_lessons(procedure_id) ON DELETE CASCADE,
        receipt_id TEXT NOT NULL REFERENCES action_receipts(id) ON DELETE CASCADE,
        kind TEXT NOT NULL CHECK(kind IN ('verification','step')), ordinal INTEGER NOT NULL,
        criterion TEXT, proof_hash TEXT, tool TEXT NOT NULL,
        PRIMARY KEY(procedure_id,kind,ordinal))""")
    db.execute("CREATE INDEX IF NOT EXISTS brain_workflow_evidence_receipt ON brain_workflow_evidence(receipt_id)")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_workflow_lesson_invalid AFTER DELETE ON brain_workflow_lessons BEGIN
       UPDATE brain_procedures SET state='retired',version=version+1
       WHERE id=OLD.procedure_id AND state!='retired'; END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_workflow_lesson_receipt_delete BEFORE DELETE ON action_receipts BEGIN
       UPDATE brain_procedures SET state='retired',version=version+1
       WHERE state!='retired' AND id IN (SELECT procedure_id FROM brain_workflow_lessons WHERE verification_receipt_id=OLD.id);
       DELETE FROM brain_workflow_lessons WHERE verification_receipt_id=OLD.id; END""")
    db.execute("DROP TRIGGER IF EXISTS brain_workflow_lesson_source_edit")
    db.execute("""CREATE TRIGGER brain_workflow_lesson_source_edit AFTER UPDATE OF content ON messages
       WHEN NEW.content IS NOT OLD.content AND EXISTS(SELECT 1 FROM brain_workflow_lessons WHERE procedure_id=NEW.id) BEGIN
       DELETE FROM brain_sleep_edits WHERE event_id=NEW.id;
       DELETE FROM brain_workflow_lessons WHERE procedure_id=NEW.id;
       UPDATE brain_procedures SET state='retired',version=version+1
       WHERE id=NEW.id AND state!='retired'; END""")
    db.execute("DROP TRIGGER IF EXISTS brain_workflow_verification_retire")
    db.execute("""CREATE TRIGGER brain_workflow_verification_retire AFTER DELETE ON brain_goal_verifications BEGIN
       DELETE FROM brain_workflow_lessons WHERE objective_id=OLD.objective_id; END""")
    db.execute("DROP TRIGGER IF EXISTS brain_workflow_receipt_change")
    db.execute("""CREATE TRIGGER brain_workflow_receipt_change AFTER UPDATE OF outcome,verification ON action_receipts
       WHEN NEW.outcome!='succeeded' OR NEW.verification IS NOT OLD.verification BEGIN
       DELETE FROM brain_workflow_lessons WHERE verification_receipt_id=NEW.id OR procedure_id IN
           (SELECT procedure_id FROM brain_workflow_evidence WHERE receipt_id=NEW.id); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_workflow_all_receipts BEFORE DELETE ON action_receipts BEGIN
        DELETE FROM brain_workflow_lessons WHERE procedure_id IN
          (SELECT procedure_id FROM brain_workflow_evidence WHERE receipt_id=OLD.id); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_workflow_goal_change AFTER UPDATE OF version,state ON brain_objectives
        WHEN NEW.version!=OLD.version OR NEW.state!='completed' BEGIN
        DELETE FROM brain_workflow_lessons WHERE objective_id=NEW.id; END""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_workflow_queue(
        seq INTEGER PRIMARY KEY AUTOINCREMENT,objective_id TEXT UNIQUE NOT NULL REFERENCES brain_objectives(id) ON DELETE CASCADE)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_workflow_enqueue_goal AFTER UPDATE OF state ON brain_objectives
        WHEN NEW.state='completed' AND EXISTS(SELECT 1 FROM brain_goal_verifications WHERE objective_id=NEW.id)
        BEGIN INSERT OR IGNORE INTO brain_workflow_queue(objective_id) VALUES(NEW.id); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_workflow_enqueue_proof AFTER INSERT ON brain_goal_verifications
        BEGIN DELETE FROM brain_workflow_lessons WHERE objective_id=NEW.objective_id;
        INSERT OR IGNORE INTO brain_workflow_queue(objective_id)
        SELECT id FROM brain_objectives WHERE id=NEW.objective_id AND state='completed'; END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_workflow_step_change AFTER UPDATE OF receipt_id,tool,state ON brain_steps
        WHEN NEW.receipt_id IS NOT OLD.receipt_id OR NEW.tool!=OLD.tool OR NEW.state!=OLD.state
        BEGIN DELETE FROM brain_workflow_lessons WHERE objective_id=NEW.objective_id; END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_workflow_step_removed AFTER DELETE ON brain_steps
        BEGIN DELETE FROM brain_workflow_lessons WHERE objective_id=OLD.objective_id; END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_workflow_step_added AFTER INSERT ON brain_steps
        BEGIN DELETE FROM brain_workflow_lessons WHERE objective_id=NEW.objective_id; END""")
    if _has(db,"brain_terminal_proofs","brain_readback_proofs"):
        install_proofs(db)
    return bool(db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(VERSION,datetime.now(timezone.utc).isoformat())).rowcount)

def _has(db,*names):
    return all(db.execute("SELECT 1 FROM sqlite_master WHERE name=?",(n,)).fetchone() for n in names)

def install_proofs(db):
    for table in ("brain_terminal_proofs","brain_readback_proofs","brain_dispatch_contracts"):
        for operation in ("DELETE","UPDATE"):
            trigger="brain_workflow_"+table+"_"+operation.lower()
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS {trigger} AFTER {operation} ON {table} BEGIN
                DELETE FROM brain_workflow_lessons WHERE procedure_id IN
                (SELECT procedure_id FROM brain_workflow_evidence WHERE receipt_id=OLD.receipt_id); END""")
    for operation,record in (("DELETE","OLD"),("UPDATE","OLD"),("INSERT","NEW")):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS brain_workflow_criteria_{operation.lower()} AFTER {operation} ON brain_objective_criteria
            BEGIN DELETE FROM brain_workflow_lessons WHERE objective_id={record}.objective_id; END""")
    if db.execute("SELECT 1 FROM schema_migrations WHERE version=?",(PROOF_VERSION,)).fetchone():return
    migrated=db.execute("SELECT 1 FROM schema_migrations WHERE version='single-brain-workflow-proof-set-v2'").fetchone()
    for row in list(db.execute("SELECT procedure_id,objective_id FROM brain_workflow_lessons")):
        if migrated:
            if not evidence(db,row[0]):db.execute("DELETE FROM brain_workflow_lessons WHERE procedure_id=?",(row[0],))
            continue
        snapshot=_snapshot(db,row[1])
        if snapshot:
            _save(db,row[0],snapshot)
        else:
            db.execute("DELETE FROM brain_workflow_lessons WHERE procedure_id=?",(row[0],))
    db.execute("""INSERT OR IGNORE INTO brain_workflow_queue(objective_id)
        SELECT DISTINCT o.id FROM brain_objectives o JOIN brain_goal_verifications v ON v.objective_id=o.id
        WHERE o.state='completed' AND NOT EXISTS(SELECT 1 FROM brain_procedures p WHERE p.id=o.id AND p.state!='candidate')""")
    db.executemany("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",[(PROOF_VERSION,datetime.now(timezone.utc).isoformat()),("single-brain-workflow-proof-set-v2",datetime.now(timezone.utc).isoformat())])

def has_lesson(db,identifier):
    return supported(db) and bool(db.execute("SELECT 1 FROM brain_workflow_lessons WHERE procedure_id=?",(identifier,)).fetchone())

def supported(db):
    return _has(db,"brain_workflow_lessons")

def _snapshot(db,goal):
    if not _has(db,"brain_terminal_proofs","brain_readback_proofs","brain_dispatch_contracts"):return None
    o=db.execute("SELECT state,version FROM brain_objectives WHERE id=?",(goal,)).fetchone()
    source=db.execute("SELECT role,state,redacted,content FROM brain_experience_view WHERE id=?",(goal,)).fetchone()
    if not o or o[0]!="completed" or not source or source[0]!="user" or source[1]=="deleted" or source[2]:return None
    from ..security.redact import redact_text
    if not source[3] or redact_text(source[3])!=source[3]:return None
    proofs=query_rows(db,"""SELECT v.receipt_id,v.criterion,v.recorded_at,r.tool,r.outcome,r.verification,
        d.state AS dispatch_state,d.mutating,d.objective_id AS dispatch_goal
        FROM brain_goal_verifications v JOIN action_receipts r ON r.id=v.receipt_id
        LEFT JOIN brain_dispatch_contracts d ON d.receipt_id=r.id
        WHERE v.objective_id=? ORDER BY v.recorded_at,v.receipt_id LIMIT 21""",(goal,))
    if not proofs or len(proofs)>20:return None
    from . import outcomes,execution
    criteria=query_rows(db,"SELECT * FROM brain_objective_criteria WHERE objective_id=? ORDER BY id LIMIT 21",(goal,))
    if len(criteria)>20:return None
    if criteria:
        if {c["receipt_id"] for c in criteria}!={p["receipt_id"] for p in proofs}:return None
        expanded=[]
        for p in proofs:
            group=[c for c in criteria if c["receipt_id"]==p["receipt_id"]]
            if p["criterion"] not in {"readback:"+c["id"] for c in group}:return None
            for c in sorted(group,key=lambda c:("readback:"+c["id"]!=p["criterion"],c["id"])):
                expanded.append({**p,"criterion":"readback:"+c["id"]})
        proofs=expanded
    batches=set()
    # Do not associate an old outcome with an edited request. Archived,
    # redacted or deleted source versions are never reconstructed here.
    if _has(db,"brain_event_versions") and db.execute("""SELECT 1 FROM brain_event_versions
        WHERE event_id=? AND julianday(recorded_at)>=julianday(?)""",(goal,proofs[0]["recorded_at"])).fetchone():return None
    for p in proofs:
        if p["outcome"]!="succeeded" or not p["verification"] or p["dispatch_state"]!="dispatched" or p["mutating"]!=0 or p["dispatch_goal"]!=goal:return None
        criterion=p["criterion"]
        if criterion.startswith("readback:"):
            cid=criterion[9:]
            c=next((c for c in criteria if c["id"]==cid and c["receipt_id"]==p["receipt_id"]),None)
            match=db.execute("""SELECT comparison_hash,objective_version,matched,batch_id FROM brain_readback_proofs
                WHERE criterion_id=? AND receipt_id=?""",(cid,p["receipt_id"])).fetchone()
            if not c or not match or not match[2] or match[1]!=o[1]-1 or p["tool"]!=c["tool"]:return None
            args=json.loads(c["args_json"])
            if match[0]!=outcomes.criterion_hash(c["tool"],args,c["field"],json.loads(c["expected_json"])):return None
            binding=db.execute("""SELECT d.args_hash,v.objective_version FROM brain_dispatch_contracts d
                JOIN brain_dispatch_revisions v ON v.receipt_id=d.receipt_id WHERE d.receipt_id=?""",(p["receipt_id"],)).fetchone()
            if not binding or binding[0]!=execution.args_hash(args) or binding[1]!=match[1]:return None
            batches.add(match[3])
        else:
            if criteria:return None
            from ..agent.verification_capabilities import terminal_tool
            if p["tool"]!=terminal_tool(criterion):return None
            match=db.execute("SELECT comparison_hash FROM brain_terminal_proofs WHERE receipt_id=? AND criterion=?",(p["receipt_id"],criterion)).fetchone()
            if not match:return None
        p["proof_hash"]=match[0]
    if len(criteria)>1 and (len(batches)!=1 or None in batches):return None
    steps=query_rows(db,"""SELECT s.tool,s.state,s.receipt_id,r.outcome,d.state AS dispatch_state,d.objective_id AS dispatch_goal
        FROM brain_steps s JOIN agent_proposals p ON p.id=s.proposal_id
        LEFT JOIN action_receipts r ON r.id=s.receipt_id
        LEFT JOIN brain_dispatch_contracts d ON d.receipt_id=s.receipt_id
        WHERE s.objective_id=? ORDER BY p.created_at,p.id,s.ordinal LIMIT 101""",(goal,))
    if len(steps)>100:return None
    # Only observed successful, contract-bound steps are reusable.
    # Failed attempts remain historical, not recommended actions.
    steps=[s for s in steps if s["state"]=="observed" and s["outcome"]=="succeeded" and s["dispatch_state"]=="dispatched" and s["dispatch_goal"]==goal]
    return proofs,steps

def _save(db,pid,snapshot):
    proofs,steps=snapshot
    for kind,rows in (("verification",proofs),("step",steps)):
        db.executemany("INSERT INTO brain_workflow_evidence VALUES(?,?,?,?,?,?,?)",
            [(pid,r["receipt_id"],kind,i,r.get("criterion"),r.get("proof_hash"),r["tool"]) for i,r in enumerate(rows)])

def collect(db,limit=20):
    if not supported(db):return 0
    # The objective is eligible only when every terminal comparison has a
    # retained, successful, nonmutating dispatch and typed proof.
    rows=db.execute("SELECT seq,objective_id FROM brain_workflow_queue ORDER BY seq LIMIT ?",(max(1,min(50,limit)),)).fetchall()
    created=0
    for seq,goal in rows:
        db.execute("DELETE FROM brain_workflow_queue WHERE seq=?",(seq,))
        if has_lesson(db,goal) or db.execute("SELECT 1 FROM brain_procedures WHERE id=? AND state!='candidate'",(goal,)).fetchone():continue
        snapshot=_snapshot(db,goal)
        if not snapshot:continue
        proofs,_=snapshot
        at=proofs[0]["recorded_at"]
        inserted=db.execute("INSERT OR IGNORE INTO brain_procedures(id,state,updated_at) VALUES(?,'candidate',?)",(goal,at)).rowcount
        db.execute("INSERT INTO brain_workflow_lessons VALUES(?,?,?,?,?)",(goal,goal,proofs[0]["receipt_id"],proofs[0]["criterion"],at))
        _save(db,goal,snapshot)
        if not inserted:
            db.execute("UPDATE brain_procedures SET version=version+1,updated_at=? WHERE id=?",(at,goal))
        created+=inserted
    return created

def evidence(db,procedure_id):
    if not supported(db):return None
    rows=query_rows(db,"SELECT * FROM brain_workflow_lessons WHERE procedure_id=?",(procedure_id,))
    if not rows:return None
    lesson=rows[0]
    snapshot=_snapshot(db,lesson["objective_id"])
    if not snapshot:return None
    recorded=query_rows(db,"SELECT receipt_id,kind,ordinal,criterion,proof_hash,tool FROM brain_workflow_evidence WHERE procedure_id=? ORDER BY kind,ordinal",(procedure_id,))
    proofs,steps=snapshot
    expected=[{"receipt_id":r["receipt_id"],"kind":kind,"ordinal":i,"criterion":r.get("criterion"),"proof_hash":r.get("proof_hash"),"tool":r["tool"]} for kind,rs in (("step",steps),("verification",proofs)) for i,r in enumerate(rs)]
    if recorded!=expected:return None
    lesson["verifications"]=[r for r in recorded if r["kind"]=="verification"]
    lesson["steps"]=[{"tool":r["tool"],"receipt_id":r["receipt_id"],"state":"observed"} for r in recorded if r["kind"]=="step"]
    # Full profiles retain redacted argument data; tiny unit fixtures have
    # only the receipt identity. This is review evidence, never dispatch data.
    if "args_json" in {r[1] for r in db.execute("PRAGMA table_info(action_receipts)")}:
        from ..security.redact import redact_obj,redact_text
        for item in lesson["steps"]+lesson["verifications"]:
            row=db.execute("SELECT args_json,verification FROM action_receipts WHERE id=?",(item["receipt_id"],)).fetchone()
            try:args=redact_obj(json.loads(row[0] or "{}"))
            except (ValueError,TypeError):args={}
            item["review_observation"]={"argument_names":sorted(args)[:32] if isinstance(args,dict) else [],
                "verification":redact_text(row[1] or "")[:500],"historical_only":True}
    return lesson
