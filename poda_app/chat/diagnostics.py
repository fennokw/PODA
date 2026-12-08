"""Explicit local chat diagnostic recording and export. No network transport."""
from __future__ import annotations
import json
from contextlib import closing
from ..runtime.db import connect, rows, now_iso
from ..security.redact import redact_obj

MAX_RUN_BYTES=2_000_000
MAX_EVENTS=8000
HIDDEN_KEYS={"ticket","token","secret","key","app_password","authorization","password","api_key","cookie","cookies","access_token","refresh_token","private_key","image","images","tiles","patch","end_patch"}

def clean(value):
    if isinstance(value,dict):
        return {k:("[REDACTED]" if k.lower() in HIDDEN_KEYS else clean(v)) for k,v in value.items()}
    if isinstance(value,(list,tuple)): return [clean(v) for v in value]
    return redact_obj(value)

def decode(value):
    try: return json.loads(value or "{}")
    except (TypeError,ValueError): return value

class Recording:
    def __init__(self,enabled,session_id,trace_id,prompt):
        self.enabled=enabled
        self.session_id=session_id
        self.trace_id=trace_id
        self.prompt=clean(prompt) if enabled else ""
        self.events=[]
        self.bytes=0
        self.truncated=False
    def record(self,event,data):
        if not self.enabled:return
        # Capture only emitted operational events and local model's emitted
        # thought stream, not hidden state, raw images, or memory/connector data.
        if event=="recall":
            payload={"memory_count":len(data.get("results",[])),"relationship_count":len(data.get("knowledge_facts",[]))}
        elif event in {"thought","token","status","tool","proposal","error","native_choices","done","session","planner_decision","brain_context"}:
            payload=clean(data)
            if event in {"thought","token"}:
                from ..security.redact import redact_text
                payload={"text":redact_text(str(data.get("token","")))}
        else:return
        entry={"event":event,"at":now_iso(),"data":payload}
        size=len(json.dumps(entry,default=str).encode())
        if len(self.events)>=MAX_EVENTS or self.bytes+size>MAX_RUN_BYTES:
            self.truncated=True
            return
        self.events.append(entry)
        self.bytes+=size
    def save(self):
        if not self.enabled:return
        with closing(connect()) as db,db:
            db.execute("""CREATE TABLE IF NOT EXISTS chat_diagnostic_runs (
                id TEXT PRIMARY KEY,session_id TEXT NOT NULL,created_at TEXT NOT NULL,
                payload_json TEXT NOT NULL)""")
            db.execute("INSERT OR REPLACE INTO chat_diagnostic_runs VALUES (?,?,?,?)",
                       (self.trace_id,self.session_id,now_iso(),json.dumps({"prompt":self.prompt,"events":self.events,"truncated":self.truncated},default=str)))
            # Bound retained sensitive data. Explicit deletion is also available.
            db.execute("DELETE FROM chat_diagnostic_runs WHERE id NOT IN (SELECT id FROM chat_diagnostic_runs ORDER BY created_at DESC LIMIT 100)")
    @staticmethod
    def clear(session_id):
        with closing(connect()) as db,db:
            exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='chat_diagnostic_runs'").fetchone()
            if exists:db.execute("DELETE FROM chat_diagnostic_runs WHERE session_id=?",(session_id,))

def export(session_id):
    with closing(connect()) as db:
        messages=rows(db,"SELECT id,role,content,model,created_at,metadata_json FROM messages WHERE session_id=? ORDER BY rowid",(session_id,))
        receipts=rows(db,"SELECT * FROM action_receipts WHERE session_id=? ORDER BY started_at,rowid",(session_id,))
        proposals=rows(db,"SELECT * FROM agent_proposals WHERE session_id=? ORDER BY created_at,rowid",(session_id,))
        exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='chat_diagnostic_runs'").fetchone()
        runs=rows(db,"SELECT * FROM chat_diagnostic_runs WHERE session_id=? ORDER BY created_at,rowid",(session_id,)) if exists else []
    for records in (messages,receipts,proposals,runs):
        for record in records:
            for key in list(record):
                if key.endswith("_json"):
                    record[key[:-5]]=decode(record.pop(key))
    return clean({"schema":"poda.chat.diagnostic.v1","exported_at":now_iso(),"session_id":session_id,
                  "messages":messages,"receipts":receipts,"proposals":proposals,"recorded_runs":runs,
                  "coverage":"Saved messages may be pruned by ordinary-chat retention. Diagnostic runs exist only when recording was enabled; no hidden model state, raw screenshots or unrecorded tool results can be reconstructed. Receipts include sanitized arguments and bounded results. Redaction is best effort; inspect before sharing."})
