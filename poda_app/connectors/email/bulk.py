"""Review-first batch mailbox actions, with strict matching and per-mailbox preflight.

No mutation occurs during preview. Apply is only exposed through the existing
agent proposal approval gate. We deliberately refuse ambiguous sender aliases.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from ...runtime.db import connect, now_iso, one
from . import service
from ...brain import execution,provider_dispatch

MAX_BATCH=50
TTL_MINUTES=20


def ensure_tables(db):
    db.execute("""CREATE TABLE IF NOT EXISTS mail_bulk_previews (
        id TEXT PRIMARY KEY, sender TEXT NOT NULL, exclusions_json TEXT NOT NULL,
        target_mailbox TEXT NOT NULL, items_json TEXT NOT NULL, status TEXT NOT NULL,
        complete INTEGER NOT NULL, created_at TEXT NOT NULL, outcome_json TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS mail_bulk_preview_bindings (
        preview_id TEXT PRIMARY KEY REFERENCES mail_bulk_previews(id) ON DELETE CASCADE,
        session_id TEXT NOT NULL, preview_hash TEXT NOT NULL,
        claimed_parent TEXT REFERENCES action_receipts(id) ON DELETE SET NULL)""")

def preview_hash(row):
    return execution.args_hash({k:row[k] for k in ("id","sender","exclusions_json","target_mailbox","items_json","complete","created_at")})

def bound_preview(db,preview_id,session,*,parent=None):
    row=one(db,"SELECT * FROM mail_bulk_previews WHERE id=?",(preview_id,))
    binding=db.execute("SELECT session_id,preview_hash,claimed_parent FROM mail_bulk_preview_bindings WHERE preview_id=?",(preview_id,)).fetchone()
    if not row or not binding or binding[0]!=session or binding[1]!=preview_hash(row):
        raise PermissionError("Bulk preview is missing, changed or belongs to another session")
    if parent is not None and binding[2]!=parent:
        raise PermissionError("Bulk preview was not claimed by this parent")
    return row


def preview(sender:str,target_mailbox:str,exclude_terms:list[str]|None=None,account_id:str|None=None) -> dict[str,Any]:
    sender=sender.strip()
    target_mailbox=target_mailbox.strip()
    if len(sender)<5 or sender.lower() in {"the ua","ua","mit","the school","university","unknown"}:
        raise ValueError("Identify the specific sender or organization, not an ambiguous alias such as UA.")
    if not target_mailbox or len(target_mailbox)>120 or "/" in target_mailbox or "\\" in target_mailbox:
        raise ValueError("Choose a valid existing mailbox name")
    exclusions=[str(s).lower().strip() for s in (exclude_terms or []) if str(s).strip()][:12]
    searched=service.search(query=sender,account_id=account_id,limit=100,include_body=True)
    seen=set();matched=[];protected=[]
    for msg in searched.get("messages") or []:
        key=(msg.get("account_id"),msg.get("id"))
        if key in seen:continue
        seen.add(key)
        actual=str(msg.get("from_name") or "")
        # Exact organizational phrase in sender name; subject matches alone are
        # NEVER grounds to modify an email. This excludes unrelated UA groups.
        if sender.lower() not in actual.lower():
            continue
        text=(" ".join(str(msg.get(k) or "") for k in ("subject","snippet"))).lower()
        if any(term in text for term in exclusions):
            protected.append({"subject":msg.get("subject"),"sender":actual,"reason":"excluded by content"})
            continue
        matched.append({k:msg.get(k) for k in
                ("id","account_id","subject","from_name","date","mailbox","read")})
    # Do not assert this is all mail when the backend scan is incomplete.
    complete=not searched.get("truncated") and not searched.get("errors")
    if len(matched)>MAX_BATCH:
        matched=matched[:MAX_BATCH]
        complete=False
    # Verify existence of target mailbox in EACH selected account before
    # offering the user a mutation proposal.
    accounts=set(item["account_id"] for item in matched)
    for aid in accounts:
        available=[v["name"] for v in service.mailboxes(aid)["mailboxes"]]
        if not any(target_mailbox.lower()==name.lower() for name in available):
            raise ValueError(f"Target mailbox '{target_mailbox}' is missing in connected account {aid}. Create it in Mail first.")
    pid=str(uuid.uuid4())
    db=connect()
    try:
        ensure_tables(db)
        db.execute("INSERT INTO mail_bulk_previews VALUES (?,?,?,?,?,?,?,?,?)",
                   (pid,sender,json.dumps(exclusions),target_mailbox,json.dumps(matched),
                    "pending",int(complete),now_iso(),None))
        row=one(db,"SELECT * FROM mail_bulk_previews WHERE id=?",(pid,))
        parent=provider_dispatch.HANDLER.get()
        owner=parent["session"] if parent and parent["tool"]=="mail_bulk_preview" else ""
        db.execute("INSERT INTO mail_bulk_preview_bindings VALUES(?,?,?,NULL)",(pid,owner,preview_hash(row)))
        db.commit()
    finally:db.close()
    return {"preview_id":pid,"sender":sender,"target_mailbox":target_mailbox,
            "candidates":matched[:MAX_BATCH],"excluded":protected[:25],"complete":complete,
            "count":len(matched),"errors":searched.get("errors") or [],
            "note":"Preview only. No email has been changed. If complete is false, these are NOT all messages by this sender."}


def apply(preview_id:str) -> dict[str,Any]:
    db=connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        ensure_tables(db)
        parent=provider_dispatch.require_parent(db,"mail.bulk",{"preview_id":preview_id},True)
        row=bound_preview(db,preview_id,parent["session"])
        created=datetime.fromisoformat(row["created_at"].replace("Z","+00:00"))
        if datetime.now(timezone.utc)-created>timedelta(minutes=TTL_MINUTES):
            raise ValueError("Preview expired; repeat the search before approving changes")
        if row["status"]!="pending":
            raise ValueError("This preview was already applied or consumed")
        items=json.loads(row["items_json"])
        if not items:raise ValueError("Nothing matched the sender/exclusion conditions")
        # It is safer to reject incomplete scans for "all messages" than silently
        # imply comprehensive coverage.
        if not row["complete"]:
            raise ValueError("Search was incomplete or exceeded the batch limit. Narrow the scope before changing mail.")
        if db.execute("UPDATE mail_bulk_previews SET status='started' WHERE id=? AND status='pending'",(preview_id,)).rowcount!=1:
            raise ValueError("Bulk preview already claimed")
        if db.execute("UPDATE mail_bulk_preview_bindings SET claimed_parent=? WHERE preview_id=? AND claimed_parent IS NULL",
                      (parent["receipt_id"],preview_id)).rowcount!=1:
            raise ValueError("Bulk preview already claimed")
        db.commit()
    finally:db.close()
    completed=[];failed=[]
    for msg in items:
        try:
            # Recheck identity and destination before the first mutation.
            # A moved/reused/stale message ID must never select a new message.
            live=service.read_message(msg["account_id"],msg["id"])
            if any(live.get(k)!=msg.get(k) for k in ("id","account_id","mailbox","subject","from_name")):
                raise ValueError("Message identity changed since preview")
            names=[v["name"] for v in service.mailboxes(msg["account_id"])["mailboxes"]]
            if row["target_mailbox"] not in names:
                raise ValueError("Destination mailbox changed since preview")
            if not msg.get("read"):
                service.act(msg["account_id"],msg["id"],"mark_read")
            service.act(msg["account_id"],msg["id"],"move",mailbox=row["target_mailbox"])
            completed.append({"id":msg["id"],"subject":msg.get("subject")})
        except Exception as exc:
            failed.append({"id":msg["id"],"error":str(exc)[:260]})
    db=connect()
    try:
        ensure_tables(db)
        db.execute("UPDATE mail_bulk_previews SET status=?,outcome_json=? WHERE id=?",
                   ("completed" if not failed else "partial_failure",json.dumps({"completed":completed,"failed":failed}),preview_id))
        db.commit()
    finally:db.close()
    return {"completed":len(completed),"failures":failed,
            "target_mailbox":row["target_mailbox"],
            "note":"Only the verified preview candidates were modified; any failures are listed."}
