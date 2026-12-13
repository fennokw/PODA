"""Source-linked workflow learning. Verification receipts are evidence, not instructions."""
from datetime import datetime,timezone
from .graph import query_rows
VERSION="single-brain-consolidation-v1"

def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS brain_workflow_lessons(
      procedure_id TEXT PRIMARY KEY REFERENCES brain_procedures(id) ON DELETE CASCADE,
      objective_id TEXT NOT NULL REFERENCES brain_objectives(id) ON DELETE CASCADE,
      verification_receipt_id TEXT NOT NULL REFERENCES action_receipts(id) ON DELETE CASCADE,
      criterion TEXT NOT NULL, recorded_at TEXT NOT NULL)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_workflow_lesson_invalid AFTER DELETE ON brain_workflow_lessons BEGIN
       UPDATE brain_procedures SET state='retired',version=version+1
       WHERE id=OLD.procedure_id AND state!='retired'; END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_workflow_lesson_receipt_delete BEFORE DELETE ON action_receipts BEGIN
       UPDATE brain_procedures SET state='retired',version=version+1
       WHERE state!='retired' AND id IN (SELECT procedure_id FROM brain_workflow_lessons WHERE verification_receipt_id=OLD.id);
       DELETE FROM brain_workflow_lessons WHERE verification_receipt_id=OLD.id; END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_workflow_lesson_source_edit AFTER UPDATE OF content ON messages
       WHEN NEW.content!=OLD.content BEGIN
       DELETE FROM brain_workflow_lessons WHERE procedure_id=NEW.id;
       UPDATE brain_procedures SET state='retired',version=version+1
       WHERE id=NEW.id AND state!='retired'; END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_workflow_verification_retire AFTER DELETE ON brain_goal_verifications BEGIN
       DELETE FROM brain_workflow_lessons WHERE objective_id=OLD.objective_id AND verification_receipt_id=OLD.receipt_id; END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_workflow_receipt_change AFTER UPDATE OF outcome,verification ON action_receipts
       WHEN NEW.outcome!='succeeded' OR NEW.verification IS NOT OLD.verification BEGIN
       DELETE FROM brain_workflow_lessons WHERE verification_receipt_id=NEW.id; END""")
    return bool(db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(VERSION,datetime.now(timezone.utc).isoformat())).rowcount)

def has_lesson(db,identifier):
    return supported(db) and bool(db.execute("SELECT 1 FROM brain_workflow_lessons WHERE procedure_id=?",(identifier,)).fetchone())

def supported(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='brain_workflow_lessons'").fetchone())

def collect(db,limit=20):
    if not supported(db):return 0
    # Only an explicit supported goal verifier, not generic successful submission
    # or assistant prose, creates a workflow learning candidate.
    rows=db.execute("""SELECT o.id,v.receipt_id,v.criterion,v.recorded_at FROM brain_goal_verifications v
      JOIN brain_objectives o ON o.id=v.objective_id JOIN brain_events e ON e.id=o.id
      JOIN action_receipts r ON r.id=v.receipt_id
      WHERE o.state='completed' AND e.role='user' AND e.state!='deleted'
      AND r.outcome='succeeded' AND r.verification IS NOT NULL AND e.redacted=0
      AND NOT EXISTS(SELECT 1 FROM brain_procedures p WHERE p.id=o.id)
      ORDER BY v.recorded_at LIMIT ?""",(max(1,min(50,limit)),)).fetchall()
    created=0
    for row in rows:
        changed=db.execute("INSERT OR IGNORE INTO brain_procedures(id,state,updated_at) VALUES(?,'candidate',?)",(row[0],row[3])).rowcount
        if changed:
            db.execute("INSERT INTO brain_workflow_lessons VALUES(?,?,?,?,?)",(row[0],row[0],row[1],row[2],row[3]))
            created+=1
    return created

def evidence(db,procedure_id):
    if not supported(db):return None
    rows=query_rows(db,"""SELECT l.* FROM brain_workflow_lessons l
        JOIN brain_goal_verifications v ON v.objective_id=l.objective_id AND v.receipt_id=l.verification_receipt_id AND v.criterion=l.criterion
        JOIN brain_objectives o ON o.id=l.objective_id JOIN action_receipts r ON r.id=l.verification_receipt_id
        WHERE l.procedure_id=? AND o.state='completed' AND r.outcome='succeeded' AND r.verification IS NOT NULL""",(procedure_id,))
    if not rows:return None
    lesson=rows[0]
    lesson["steps"]=query_rows(db,"""SELECT s.tool,s.state,s.receipt_id
       FROM brain_steps s JOIN agent_proposals p ON p.id=s.proposal_id
       WHERE s.objective_id=? ORDER BY p.created_at,p.id,s.ordinal LIMIT 30""",(lesson["objective_id"],))
    return lesson
