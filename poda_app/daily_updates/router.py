"""Manage recurring personal prompts; results are stored locally and surfaced in the UI."""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Any
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from . import service
from ..runtime.db import connect

router=APIRouter(prefix="/daily-updates",tags=["daily-updates"])

class DailyPrompt(BaseModel):
    title: str = Field(min_length=1,max_length=120)
    prompt: str = Field(min_length=1,max_length=12000)
    times: list[str] = Field(min_length=1,max_length=12)
    timezone: str = Field(min_length=2,max_length=80)
    enabled: bool = True
    permissions: list[dict[str,Any]] = []
    mail_account_id: str | None = None  # backwards-compatible request field
    mail_account_ids: list[str] | None = None

def _save(data:DailyPrompt,id:str|None=None):
    try:return service.save(data.title,data.prompt,data.times,data.timezone,data.enabled,id,
                            permissions=data.permissions,mail_account_id=data.mail_account_id,
                            mail_account_ids=data.mail_account_ids)
    except KeyError as exc:raise HTTPException(status_code=404,detail=str(exc)) from exc
    except ValueError as exc:raise HTTPException(status_code=422,detail=str(exc)) from exc

@router.get("/permissions/catalog")
def permission_catalog():
    from .permissions import catalog
    from ..connectors.email import state as email_state
    from ..connectors.messaging import service as messaging
    # A saved explicit selection is the authoritative list, not a fresh scan
    # of every Messages conversation (which may take tens of seconds or fail).
    # Show read-only selections too so the missing Send permission is clear.
    conversations = []
    messages_status = []
    access = messaging.config()
    for channel in messaging.channel_catalog():
        provider = channel["id"]
        cfg = access.get(provider) or {}
        writable = bool(cfg.get('write'))
        for chat_id in cfg.get('chats') or []:
            conversations.append({'provider': provider, 'id': chat_id,
                                  'name': (cfg.get('labels') or {}).get(chat_id) or
                                          ('Saved Apple Messages conversation' if provider == 'apple' else 'GroupMe group ' + chat_id),
                                  'writable': writable})
        if cfg.get('all_chats'):
            messages_status.append({'provider': provider, 'all_chats': True,
                                    'writable': writable,
                                    'hint': 'Search for a permitted conversation from the Alerts tab.'})
        elif not writable:
            messages_status.append({'provider': provider, 'all_chats': False,
                                    'writable': False,
                                    'hint': 'Enable Send in Messages for a selected conversation.'})
    return {"permissions":catalog(), "messaging_conversations": conversations,
            "messaging_status": messages_status,
            "mail_accounts":[email_state.public_account(a) for a in email_state.list_accounts()]}

@router.get("")
def list_updates():
    return {"schedules":service.tasks(),"runs":service.history(60),
            "scheduler":"runs while PODA is open; the latest missed slot is recovered on wake within 24 hours; actual sleep/quit cannot run jobs",
            "notifications":"macOS notifications require permissions for the local PODA process"}

@router.post("")
def create(data:DailyPrompt):
    return {"schedule":_save(data)}

@router.put("/{id}")
def update(id:str,data:DailyPrompt):
    return {"schedule":_save(data,id)}

@router.delete("/{id}")
def remove(id:str):
    if not service.remove(id):
        raise HTTPException(status_code=404,detail="Daily prompt not found")
    return {"deleted":True,"history_preserved":True}

@router.post("/{id}/run")
async def run_now(id:str):
    task=next((t for t in service.tasks() if t["id"]==id),None)
    if not task:raise HTTPException(status_code=404,detail="Daily prompt not found")
    if not task["enabled"]:
        raise HTTPException(status_code=409,detail="Resume the automation before running it.")
    if service.is_running(id):
        raise HTTPException(status_code=409,detail="This automation is already running. Check its run history.")
    run_id=str(uuid.uuid4())
    db=connect()
    try:
        service.ensure_tables(db)
        db.execute("""INSERT INTO daily_prompt_runs (id,prompt_id,slot_key,scheduled_for,status,schedule_revision)
                      VALUES (?,?,?,?, 'queued',?)""",
                   (run_id,id,"manual:"+run_id,datetime.now(timezone.utc).isoformat(),task["updated_at"]))
        db.commit()
    finally:db.close()
    service.launch(run_id,task)
    return {"run_id":run_id,"state":"queued"}

@router.get("/runs/{run_id}")
def result(run_id:str):
    runs=service.history(300)
    match=next((r for r in runs if r["id"]==run_id),None)
    if not match:raise HTTPException(status_code=404,detail="Daily update run not found")
    return {"run":match}


@router.post("/runs/{run_id}/resume")
async def resume_run(run_id: str):
    try:
        task=service.claim_resume(run_id)
    except KeyError as exc:
        raise HTTPException(404,str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409,str(exc)) from exc
    service.launch(run_id,task)
    return {"run_id":run_id,"state":"queued"}
