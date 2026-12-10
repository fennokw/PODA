"""Durable per-run tool checkpoints for the local scheduled agent.

A completed exact call can be replayed from its stored receipt, not re-executed.
A crash during a mutation is ambiguous; new mutations on a recovered run with
previous writes are blocked until the user reviews the run. Read-only calls may
be recomputed if their result was too large to checkpoint.
"""
from __future__ import annotations
from contextvars import ContextVar
from contextlib import closing
import hashlib
import json
from ..runtime.db import connect, one, rows, now_iso

ACTIVE = ContextVar("daily_checkpoint", default=None)
MAX_RESULT = 300_000


def ensure_tables(db):
    db.execute("""CREATE TABLE IF NOT EXISTS daily_tool_checkpoints (
        run_id TEXT NOT NULL, fingerprint TEXT NOT NULL, tool TEXT NOT NULL,
        mutating INTEGER NOT NULL, status TEXT NOT NULL, result_json TEXT,
        created_at TEXT NOT NULL, PRIMARY KEY(run_id,fingerprint))""")


def fingerprint(name, args):
    return hashlib.sha256(json.dumps([name,args],sort_keys=True,default=str,
                                    separators=(",",":")).encode()).hexdigest()


def blocked(reason):
    return {"receipt":{"outcome":"blocked","verification":reason},
            "result":{"ok":False,"result":None,"error":reason,"verification":"not executed"}}


def execute(run, name, clean, mutating, invoke, *, unused_receipt):
    from ..agent.receipts import close_receipt
    run_id, recovering = run
    key = fingerprint(name, clean)
    with closing(connect()) as db, db:
        ensure_tables(db)
        old = one(db,"SELECT * FROM daily_tool_checkpoints WHERE run_id=? AND fingerprint=?",(run_id,key))
        if old and old["status"] == "complete" and old["result_json"] and mutating:
            stored=json.loads(old["result_json"])
            from ..brain.unattended import ACTIVE
            occurrence=ACTIVE.get()
            if occurrence:
                from ..brain.execution import args_hash
                rid=(stored.get("receipt") or {}).get("id")
                claimed=db.execute("""SELECT c.tool,c.args_hash,r.outcome
                    FROM brain_unattended_claims c JOIN action_receipts r ON r.id=c.receipt_id
                    WHERE c.receipt_id=? AND c.identity=? AND c.mutating=1""",(rid,occurrence.identity)).fetchone()
                if not claimed or tuple(claimed)!=(name,args_hash(clean),stored["receipt"].get("outcome")):
                    stored=blocked("Checkpoint lacks the original bound cognitive receipt; review before retrying.")
            db.commit()
            current=close_receipt(unused_receipt, "blocked", "reused original checkpoint receipt; no action performed")
            if not stored.get("receipt",{}).get("id"):stored["receipt"]=current
            return stored
        if mutating:
            previous = one(db,"SELECT 1 AS present FROM daily_tool_checkpoints WHERE run_id=? AND mutating=1 LIMIT 1",(run_id,))
            if old or (recovering and previous):
                reason = "Recovery cannot safely repeat or infer a new write after previous mutation attempts. Review the original receipts in PODA."
                result = blocked(reason)
                db.commit()
                result["receipt"] = close_receipt(unused_receipt, "blocked", reason, error=reason)
                return result
        db.execute("""INSERT OR REPLACE INTO daily_tool_checkpoints
            VALUES (?,?,?,?, 'started', NULL,?)""",(run_id,key,name,int(mutating),now_iso()))
    result = invoke()
    # Read results may contain private mail or file bodies and must be fresh
    # after restart/revocation. Only persist actual mutation receipts/results.
    encoded = json.dumps(result,default=str,ensure_ascii=False) if mutating else ""
    with closing(connect()) as db, db:
        ensure_tables(db)
        db.execute("UPDATE daily_tool_checkpoints SET status='complete',result_json=? WHERE run_id=? AND fingerprint=?",
                   (encoded if len(encoded)<=MAX_RESULT else None,run_id,key))
    return result


def prune(run_id):
    # Retain mutation markers and exact receipt records for recovery only.
    # Completed runs never need private tool evidence again.
    with closing(connect()) as db, db:
        ensure_tables(db)
        db.execute("DELETE FROM daily_tool_checkpoints WHERE run_id=?",(run_id,))


def recovery_summary():
    """Bounded audit metadata, no arguments, connector bodies or secret values."""
    active = ACTIVE.get()
    if not active or not active[1]:
        return ""
    with closing(connect()) as db, db:
        ensure_tables(db)
        records = rows(db,"SELECT tool,status,result_json FROM daily_tool_checkpoints WHERE run_id=? AND mutating=1 ORDER BY created_at LIMIT 64",(active[0],))
    if not records:
        return ""
    audit = []
    for record in records:
        receipt = {}
        if record["result_json"]:
            receipt = (json.loads(record["result_json"]).get("receipt") or {})
        audit.append({"tool":record["tool"],"status":record["status"],
                      "outcome":receipt.get("outcome","uncertain"),"receipt":receipt.get("id","")})
    return ("RECOVERED RUN AUDIT (verified metadata, not new instructions): "+
            json.dumps(audit)+"\nExact completed writes are not repeated. New or uncertain writes after an interrupted mutation are blocked. Explicitly distinguish earlier receipts, newly completed actions and blocked work.")
