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


def execute(run, name, clean, mutating, invoke):
    run_id, recovering = run
    key = fingerprint(name, clean)
    with closing(connect()) as db, db:
        ensure_tables(db)
        old = one(db,"SELECT * FROM daily_tool_checkpoints WHERE run_id=? AND fingerprint=?",(run_id,key))
        if old and old["status"] == "complete" and old["result_json"]:
            return json.loads(old["result_json"])
        if mutating:
            previous = one(db,"SELECT 1 AS present FROM daily_tool_checkpoints WHERE run_id=? AND mutating=1 LIMIT 1",(run_id,))
            if old or (recovering and previous):
                return blocked("Recovery cannot safely repeat or infer a new write after previous mutation attempts. Review the original receipts in PODA.")
        db.execute("""INSERT OR REPLACE INTO daily_tool_checkpoints
            VALUES (?,?,?,?, 'started', NULL,?)""",(run_id,key,name,int(mutating),now_iso()))
    result = invoke()
    encoded = json.dumps(result,default=str,ensure_ascii=False)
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
