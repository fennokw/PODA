"""Encrypted SQLite-backed local scheduled prompts.

Run only while PODA is alive. Durable slot claims and bounded recovery
survive restart without replaying uncertain writes. No cloud scheduler.
"""
from __future__ import annotations

import asyncio
import json
import os
import platform
import re
import subprocess
import textwrap
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..runtime.db import connect, now_iso, one, rows, add_column

# On wake, recover the latest missed slot without replaying old digests.
MAX_GRACE_SECONDS = 24 * 3600
_RUNNING: set[str] = set()
_ACTIVE_SCHEDULES: set[str] = set()
_WORKERS: set[asyncio.Task] = set()
_PENDING_SCHEDULES: set[str] = set()


def is_running(schedule_id: str) -> bool:
    return schedule_id in _ACTIVE_SCHEDULES or schedule_id in _PENDING_SCHEDULES
_TIME = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")


def ensure_tables(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS daily_prompts (
        id TEXT PRIMARY KEY, title TEXT NOT NULL, prompt TEXT NOT NULL,
        times_json TEXT NOT NULL, timezone TEXT NOT NULL,
        enabled INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS daily_prompt_runs (
        id TEXT PRIMARY KEY, prompt_id TEXT NOT NULL, slot_key TEXT NOT NULL,
        scheduled_for TEXT NOT NULL, started_at TEXT, finished_at TEXT,
        status TEXT NOT NULL, response TEXT NOT NULL DEFAULT '', error TEXT,
        notified INTEGER NOT NULL DEFAULT 0,
        UNIQUE(prompt_id, slot_key))""")
    add_column(conn, "daily_prompt_runs", "message_delivery_status", "TEXT NOT NULL DEFAULT 'not_requested'")
    add_column(conn, "daily_prompt_runs", "message_delivery_detail", "TEXT")
    add_column(conn, "daily_prompt_runs", "phase", "TEXT NOT NULL DEFAULT ''")
    add_column(conn, "daily_prompt_runs", "schedule_revision", "TEXT")
    add_column(conn, "daily_prompt_runs", "recovery_count", "INTEGER NOT NULL DEFAULT 0")
    add_column(conn, "daily_prompt_runs", "generation_complete", "INTEGER NOT NULL DEFAULT 0")
    add_column(conn, "daily_prompt_runs", "notification_claimed", "INTEGER NOT NULL DEFAULT 0")
    add_column(conn, "daily_prompts", "calendar_write_target", "TEXT")
    add_column(conn, "daily_prompts", "permissions_json", "TEXT NOT NULL DEFAULT '[]'")
    add_column(conn, "daily_prompts", "mail_account_id", "TEXT")
    add_column(conn, "daily_prompts", "mail_account_ids_json", "TEXT NOT NULL DEFAULT '[]'")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_daily_runs_recent ON daily_prompt_runs(scheduled_for DESC)")


def clean_times(times: list[str]) -> list[str]:
    if not isinstance(times,list) or not 1 <= len(times) <= 12:
        raise ValueError("Choose one to twelve daily times")
    values = sorted(set(times))
    if len(values) != len(times) or not all(isinstance(v,str) and _TIME.fullmatch(v) for v in values):
        raise ValueError("Use unique local times HH:MM (24-hour format)")
    return values


def clean_timezone(value: str) -> str:
    if not isinstance(value,str) or len(value)>80:
        raise ValueError("Invalid timezone")
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError,ValueError,KeyError) as exc:
        raise ValueError("Select a valid IANA timezone such as America/New_York") from exc
    return value


def tasks() -> list[dict[str,Any]]:
    db=connect()
    try:
        ensure_tables(db)
        out=rows(db,"SELECT * FROM daily_prompts ORDER BY updated_at DESC")
        return [{**row,"times":json.loads(row["times_json"]), "enabled":bool(row["enabled"]),
                 "mail_account_ids":json.loads(row.get("mail_account_ids_json") or "[]") or
                   ([row["mail_account_id"]] if row.get("mail_account_id") else [])}
                for row in out]
    finally: db.close()


def save(title:str,prompt:str,times:list[str],timezone_name:str,enabled:bool=True,id:str|None=None,
         permissions:list[dict[str,Any]]|None=None, mail_account_id:str|None=None,
         mail_account_ids:list[str]|None=None, *, direct=False) -> dict[str,Any]:
    from ..brain.records import operation
    request={"id":id,"title":title,"prompt":prompt,"times":times,"timezone":timezone_name,"enabled":enabled,
             "permissions":permissions or [],"mail_account_id":mail_account_id,"mail_account_ids":mail_account_ids}
    def matches(parent):
        p=parent["args"]
        return parent["tool"]=="daily_updates_create" and request=={
            "id":None,"title":p["title"],"prompt":p["prompt"],"times":p["times"],"timezone":p["timezone"],
            "enabled":p.get("enabled",True),"permissions":[],"mail_account_id":None,"mail_account_ids":None}
    with operation("records.daily_save",request,direct=direct,validate=matches):
        return _save(title,prompt,times,timezone_name,enabled,id,permissions,mail_account_id,mail_account_ids)


def _save(title,prompt,times,timezone_name,enabled,id,permissions,mail_account_id,mail_account_ids):
    from ..brain.records import consume
    consume({"records.daily_save"},{"id":id,"title":title,"prompt":prompt,"times":times,"timezone":timezone_name,"enabled":enabled,
             "permissions":permissions or [],"mail_account_id":mail_account_id,"mail_account_ids":mail_account_ids})
    title=title.strip()
    prompt=prompt.strip()
    if not 1 <= len(title) <= 120 or not 1 <= len(prompt) <= 12000:
        raise ValueError("Title must be 1-120 chars; prompt must be 1-12000 chars")
    clean=clean_times(times); tz=clean_timezone(timezone_name); stamp=now_iso()
    from .permissions import prepare
    # Pausing must never depend on still-connected providers: a revoked token
    # must not trap the user in an enabled schedule they cannot disable.
    # Re-enabling always revalidates the full current policy and account.
    authorized = prepare(permissions or []) if enabled else (permissions or [])
    selected_accounts = mail_account_ids if mail_account_ids is not None else ([mail_account_id] if mail_account_id else [])
    if not isinstance(selected_accounts, list) or len(selected_accounts)>20 or any(
            not isinstance(x,str) for x in selected_accounts) or len(set(selected_accounts))!=len(selected_accounts):
        raise ValueError("Select at most twenty distinct connected mail accounts")
    if enabled and selected_accounts:
        from ..connectors.email.state import list_accounts
        if not set(selected_accounts).issubset({a["id"] for a in list_accounts()}):
            raise ValueError("Choose only accounts already connected in the Mail screen")
    for grant in authorized:
        if grant.get("tool","").startswith("mail_") and selected_accounts and grant.get("scope",{}).get("account_id") not in selected_accounts:
            raise ValueError("Unattended mail permissions must refer to one of this automation's selected accounts")
    db=connect()
    try:
        ensure_tables(db)
        if id:
            if not one(db,"SELECT id FROM daily_prompts WHERE id=?",(id,)):
                raise KeyError("Daily prompt not found")
            db.execute("UPDATE daily_prompts SET title=?,prompt=?,times_json=?,timezone=?,enabled=?,updated_at=?,calendar_write_target=?,permissions_json=?,mail_account_id=?,mail_account_ids_json=? WHERE id=?",
                       (title,prompt,json.dumps(clean),tz,int(bool(enabled)),stamp,None,json.dumps(authorized),selected_accounts[0] if selected_accounts else None,json.dumps(selected_accounts),id))
        else:
            id=str(uuid.uuid4())
            db.execute("""INSERT INTO daily_prompts
                      (id,title,prompt,times_json,timezone,enabled,created_at,updated_at,calendar_write_target,permissions_json,mail_account_id,mail_account_ids_json)
                      VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (id,title,prompt,json.dumps(clean),tz,int(bool(enabled)),stamp,stamp,None,json.dumps(authorized),selected_accounts[0] if selected_accounts else None,json.dumps(selected_accounts)))
        db.commit()
        stored=one(db,"SELECT * FROM daily_prompts WHERE id=?",(id,))
        if not stored or (stored["title"],stored["prompt"],json.loads(stored["times_json"]),stored["timezone"],bool(stored["enabled"]),json.loads(stored["permissions_json"]),json.loads(stored["mail_account_ids_json"]))!=(title,prompt,clean,tz,bool(enabled),authorized,selected_accounts):
            raise RuntimeError("Daily schedule readback differs from requested fields")
        return {**stored,"times":clean,"enabled":bool(enabled),"mail_account_ids":selected_accounts}
    finally: db.close()


def remove(id:str,*,direct=False) -> bool:
    from ..brain.records import operation
    with operation("records.daily_remove",{"id":id},direct=direct):
        return _remove(id)


def _remove(id):
    from ..brain.records import consume
    consume({"records.daily_remove"},{"id":id})
    db=connect()
    try:
        ensure_tables(db)
        # History is preserved for auditing after a schedule is removed.
        removed=db.execute("DELETE FROM daily_prompts WHERE id=?",(id,)).rowcount
        db.commit()
        if one(db,"SELECT id FROM daily_prompts WHERE id=?",(id,)):raise RuntimeError("Schedule removal readback failed")
        return bool(removed)
    finally:db.close()


def history(limit:int=100):
    db=connect()
    try:
        ensure_tables(db)
        return rows(db,"""SELECT r.*, COALESCE(p.title,'Deleted schedule') AS title
            FROM daily_prompt_runs r LEFT JOIN daily_prompts p ON p.id=r.prompt_id
            ORDER BY r.scheduled_for DESC LIMIT ?""",(max(1,min(limit,300)),))
    finally: db.close()


def _slots(row:dict[str,Any],now:datetime) -> list[tuple[str,datetime]]:
    tz=ZoneInfo(row["timezone"])
    local=now.astimezone(tz)
    output=[]
    for day in (local.date()-timedelta(days=1),local.date()):
        for clock in json.loads(row["times_json"]):
            hour,minute=map(int,clock.split(":"))
            planned=datetime(day.year,day.month,day.day,hour,minute,tzinfo=tz)
            # Skip nonexistent DST times; on fall-back use first occurrence.
            utc=planned.astimezone(timezone.utc)
            if utc.astimezone(tz).strftime("%Y-%m-%d %H:%M") != f"{day.isoformat()} {clock}":
                continue
            age=(now-utc).total_seconds()
            if 0 <= age <= MAX_GRACE_SECONDS:
                output.append((f"{day.isoformat()}@{clock}",utc))
    return output


def claim_due(now:datetime|None=None) -> list[dict[str,Any]]:
    now=now or datetime.now(timezone.utc)
    if now.tzinfo is None:raise ValueError("now must include timezone")
    db=connect()
    new=[]
    try:
        ensure_tables(db)
        for task in rows(db,"SELECT * FROM daily_prompts WHERE enabled=1"):
            if is_running(task["id"]):
                continue
            # Recover at most the most recent due slot. Never flood the user
            # with yesterday's missed notifications after a laptop wake.
            slots = sorted(_slots(task, now), key=lambda item: item[1], reverse=True)
            if not slots:
                continue
            slot, utc = slots[0]
            id=str(uuid.uuid4())
            rc=db.execute("""INSERT OR IGNORE INTO daily_prompt_runs
                  (id,prompt_id,slot_key,scheduled_for,status,schedule_revision)
                  VALUES (?,?,?,?,'queued',?)""",(id,task["id"],slot,utc.isoformat(),task["updated_at"]))
            if rc.rowcount:
                new.append({"run_id":id,"task":task,"slot":slot})
        db.commit()
        return new
    finally:db.close()


def start_run(run_id,task):
    """Only a queued, currently authorized run may enter generation."""
    from contextlib import closing
    with closing(connect()) as db,db:
        ensure_tables(db)
        return bool(db.execute("""UPDATE daily_prompt_runs SET status='running',started_at=COALESCE(started_at,?),finished_at=NULL,error=NULL
            WHERE id=? AND prompt_id=? AND schedule_revision=? AND status='queued'
            AND EXISTS(SELECT 1 FROM daily_prompts p WHERE p.id=prompt_id AND p.enabled=1
                       AND p.updated_at=schedule_revision AND p.prompt=?)""",
            (now_iso(),run_id,task["id"],task["updated_at"],task["prompt"])).rowcount)


def mark(run_id:str,status:str,response:str="",error:str|None=None,notified:bool=False):
    db=connect()
    try:
        ensure_tables(db)
        if status=="running":
            db.execute("UPDATE daily_prompt_runs SET status='running',started_at=COALESCE(started_at,?),finished_at=NULL,error=NULL WHERE id=?",
                       (now_iso(),run_id))
        else:
            db.execute("""UPDATE daily_prompt_runs SET status=?, response=CASE WHEN generation_complete=1 THEN response ELSE ? END, error=?,
                    notified=?,finished_at=? WHERE id=?""",
                       (status,response[:100000],(error or "")[:2000] or None,int(notified),now_iso(),run_id))
        db.commit()
    finally: db.close()


def _completed_run_matches(db,run_id,task,output):
    row=one(db,"""SELECT r.status,r.generation_complete,r.response,r.schedule_revision,
        p.title,p.prompt,p.enabled,p.updated_at,p.permissions_json
        FROM daily_prompt_runs r JOIN daily_prompts p ON p.id=r.prompt_id
        WHERE r.id=? AND p.id=?""",(run_id,task["id"]))
    return bool(row and row["status"]=="running" and row["generation_complete"] and
                row["response"]==output[:100000] and row["enabled"] and
                row["schedule_revision"]==row["updated_at"]==task["updated_at"] and
                row["title"]==task["title"] and row["prompt"]==task["prompt"] and
                json.loads(row["permissions_json"] or "[]")==json.loads(task.get("permissions_json") or "[]"))


def _delivery_live(run_id,task,output):
    from contextlib import closing
    with closing(connect()) as db:
        return _completed_run_matches(db,run_id,task,output)


def _claim_completion_effect(run_id,task,output,kind):
    """Reserve a completed run's exact effect once, before any provider call."""
    from contextlib import closing
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        if not _completed_run_matches(db,run_id,task,output):return False
        if kind=="message":
            return bool(db.execute("""UPDATE daily_prompt_runs SET message_delivery_status='sending',
                message_delivery_detail='Delivery started; it will not be automatically retried.'
                WHERE id=? AND message_delivery_status='not_requested'""",(run_id,)).rowcount)
        if kind=="notification":
            return bool(db.execute("UPDATE daily_prompt_runs SET notification_claimed=1 WHERE id=? AND notification_claimed=0",(run_id,)).rowcount)
        raise ValueError("Unknown completion effect")


def notify_run(run_id,task,output):
    from ..brain import provider_dispatch,unattended
    from ..agent import receipts
    if not _claim_completion_effect(run_id,task,output,"notification"):return False
    title,body=task["title"],output[:190]
    request={"run_id":run_id,"revision":task["updated_at"],"title":unattended.digest(title),"body":unattended.digest(body)}
    with provider_dispatch.dispatch("automation.notify",run_id,request,request,direct=True) as rid:
        if not _delivery_live(run_id,task,output):
            receipts.close_receipt(rid,"blocked","Automation changed before notification")
            return False
        submitted=_notify(title,body)
        receipts.close_receipt(rid,"unverified" if submitted else "failed",
            "Local notification process accepted request; visible delivery not verified" if submitted else "Notification unavailable or failed")
        return submitted


def _notify(title:str,body:str)->bool:
    from ..brain import provider_dispatch,unattended
    request,effect=provider_dispatch.require_effect("automation.notify",mutating=True)
    if request!=effect or request.get("title")!=unattended.digest(title) or request.get("body")!=unattended.digest(body):
        raise PermissionError("Notification differs from bound completed run")
    if platform.system() == "Windows":
        script = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
[Console]::InputEncoding = [Text.Encoding]::UTF8
$data = [Console]::In.ReadToEnd() | ConvertFrom-Json
$icon = New-Object System.Windows.Forms.NotifyIcon
try {
    $icon.Icon = [System.Drawing.SystemIcons]::Information
    $icon.Text = 'PODA Daily Automation'
    $icon.Visible = $true
    $icon.ShowBalloonTip(4000, $data.title, $data.body, [System.Windows.Forms.ToolTipIcon]::Info)
    Start-Sleep -Seconds 5
}
finally { $icon.Dispose() }
"""
        powershell = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                                  "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
        try:
            result = subprocess.run([powershell, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
                                    input=json.dumps({"title": title[:60], "body": body[:240] or "Automation completed."}),
                                    capture_output=True, text=True, encoding="utf-8", timeout=15,
                                    creationflags=subprocess.CREATE_NO_WINDOW)
            return result.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False
    if platform.system()!="Darwin":
        return False
    def quote(s):
        return '"' + s.replace("\\","\\\\").replace('"','\\"').replace("\n"," ")[:240] + '"'
    script=f"display notification {quote(body)} with title {quote('PODA Daily Automation')} subtitle {quote(title)}"
    try:
        result=subprocess.run(["osascript","-e",script],capture_output=True,text=True,timeout=12)
        return result.returncode==0
    except (OSError,subprocess.TimeoutExpired):
        return False


def _run_phase(run_id: str, phase: str) -> None:
    # Persist only stable operational stage names, never message content.
    name = re.sub(r'[^a-z_]', '', str(phase or '').lower())[:60]
    if not name:
        return
    db = connect()
    try:
        ensure_tables(db)
        db.execute("UPDATE daily_prompt_runs SET phase=? WHERE id=?", (name, run_id))
        db.commit()
    finally:
        db.close()


def _message_delivery_status(run_id: str, status: str, detail: str = '') -> None:
    db = connect()
    try:
        ensure_tables(db)
        db.execute("UPDATE daily_prompt_runs SET message_delivery_status=?, message_delivery_detail=? WHERE id=?",
                   (status, detail[:500] or None, run_id))
        db.commit()
    finally:
        db.close()


def _deliver_update(run_id: str, task: dict[str, Any], output: str) -> None:
    """Deliver the final generated response once; never silently retry an uncertain send."""
    from .permissions import authorize
    from ..connectors.messaging import service as messaging
    try:
        grants = json.loads(task.get('permissions_json') or '[]')
        targets = [g.get('scope') or {} for g in grants if g.get('tool') == 'messages_send']
        if not targets:
            return
        if len(targets) != 1:
            _message_delivery_status(run_id, 'failed', 'Expected one authorized message destination.')
            return
        scope = targets[0]
        provider, conversation_id = scope.get('provider', ''), scope.get('conversation_id', '')
        text = f"Daily update: {task['title']}\n\n{output}"
        chunks = textwrap.wrap(text, width=900, replace_whitespace=False, drop_whitespace=True,
                               break_long_words=True, break_on_hyphens=False) or []
        if len(chunks) > 5:
            chunks = chunks[:5]
            chunks[-1] = chunks[-1][:820] + '\n\n[Update shortened. Open PODA for the complete result.]'
        if not _claim_completion_effect(run_id,task,output,"message"):return
        submitted = 0
        unverified = False
        for index, chunk in enumerate(chunks):
            content = '[PODA]: ' + (f'({index + 1}/{len(chunks)})\n' if len(chunks) > 1 else '') + chunk
            args = {'provider': provider, 'conversation_id': conversation_id, 'text': content}
            if not _delivery_live(run_id,task,output):
                _message_delivery_status(run_id, 'failed', 'Automation revision changed during delivery.')
                return
            allowed, reason = authorize(task['id'], task['updated_at'], 'messages_send', args)
            if not allowed:
                _message_delivery_status(run_id, 'failed', f'Stopped after {submitted} of {len(chunks)} messages: {reason}')
                return
            with messaging.delivery_scope("daily",str(run_id)+":"+str(index),provider,conversation_id,content,
                                          lambda:_delivery_live(run_id,task,output) and authorize(task['id'],task['updated_at'],'messages_send',args)[0]):
                result=messaging.send(provider,conversation_id,content)
            submitted += 1
            unverified = unverified or not result.get('verified', False)
        state = 'submitted' if unverified else 'sent'
        detail = (f'{submitted} message(s) submitted to Messages.app; delivery not independently verified.' if unverified
                  else f'{submitted} message(s) accepted by GroupMe.')
        _message_delivery_status(run_id, state, detail)
    except Exception:
        _message_delivery_status(run_id, 'failed', 'Message delivery failed or could not be verified. Check the selected conversation before retrying.')


def run_state(run_id):
    from contextlib import closing
    with closing(connect()) as db, db:
        ensure_tables(db)
        return one(db,"SELECT * FROM daily_prompt_runs WHERE id=?",(run_id,)) or {}


def save_generation(run_id, output):
    from contextlib import closing
    with closing(connect()) as db, db:
        ensure_tables(db)
        db.execute("UPDATE daily_prompt_runs SET response=?,generation_complete=1,phase='delivery' WHERE id=?",
                   (output[:100000],run_id))


def recoverable_runs(now=None):
    """Recover at most the newest interrupted run per schedule once on startup."""
    now = now or datetime.now(timezone.utc)
    db = connect()
    try:
        ensure_tables(db)
        result = []
        chosen = set()
        candidates = rows(db, """SELECT * FROM daily_prompt_runs
                              WHERE status IN ('queued','running','interrupted')
                              ORDER BY scheduled_for DESC""")
        for run in candidates:
            task = one(db,"SELECT * FROM daily_prompts WHERE id=? AND enabled=1",(run["prompt_id"],))
            try:
                recent = 0 <= (now-datetime.fromisoformat(run["scheduled_for"])).total_seconds() <= MAX_GRACE_SECONDS
            except (ValueError,TypeError):
                recent = False
            eligible = (run["recovery_count"] == 0 and task and
                        run["schedule_revision"] == task["updated_at"] and recent and
                        run["prompt_id"] not in chosen)
            if not eligible:
                if run["status"] in {"queued", "running"}:
                    db.execute("UPDATE daily_prompt_runs SET status='interrupted',error='Recovery unavailable; review the run history.' WHERE id=?",(run["id"],))
                continue
            db.execute("UPDATE daily_prompt_runs SET status='queued',recovery_count=1 WHERE id=?",(run["id"],))
            chosen.add(run["prompt_id"])
            result.append({"run_id":run["id"],"task":task})
        db.commit()
        return result
    finally:
        db.close()


def claim_resume(run_id):
    """Manual resume of an existing run, never a new slot or new revision."""
    db = connect()
    try:
        ensure_tables(db)
        run = one(db,"SELECT * FROM daily_prompt_runs WHERE id=?",(run_id,))
        if not run:
            raise KeyError("Run not found")
        task = one(db,"SELECT * FROM daily_prompts WHERE id=? AND enabled=1",(run["prompt_id"],))
        if not task or task["updated_at"] != run["schedule_revision"]:
            raise ValueError("The automation was changed or disabled; review this run before starting a new one.")
        if is_running(task["id"]) or run["status"] not in {"failed","interrupted"}:
            raise ValueError("Only failed or interrupted runs can be resumed.")
        if run["message_delivery_status"] in {"sending","uncertain"} and not run["generation_complete"]:
            raise ValueError("An earlier send may have occurred; this run requires review.")
        if not db.execute("""UPDATE daily_prompt_runs SET status='queued', recovery_count=recovery_count+1
                    WHERE id=? AND status IN ('failed','interrupted')""",(run_id,)).rowcount:
            raise ValueError("Run is no longer available for recovery.")
        db.commit()
        return task
    finally:
        db.close()


def launch(run_id, task):
    if is_running(task["id"]):
        mark(run_id,"skipped",error="Previous run of this automation is still processing.")
        return None
    _PENDING_SCHEDULES.add(task["id"])
    worker = asyncio.create_task(execute(run_id,task),name="poda-daily-"+run_id[:8])
    _WORKERS.add(worker)
    def finished(done):
        _WORKERS.discard(done)
        _PENDING_SCHEDULES.discard(task["id"])
    worker.add_done_callback(finished)
    return worker


async def execute(run_id:str,task:dict[str,Any]):
    from ..chat.router import run_chat, ChatRequest
    class BackgroundRequest:
        async def is_disconnected(self): return False
    _PENDING_SCHEDULES.discard(task["id"])
    if task["id"] in _ACTIVE_SCHEDULES:
        mark(run_id, "skipped", error="Previous run of this automation is still processing")
        return
    _ACTIVE_SCHEDULES.add(task["id"])
    _RUNNING.add(run_id)
    captured=[]
    error=None
    got_done=False
    session_id="daily-"+run_id
    from . import checkpoints
    token = None
    authority = None
    try:
        state = await asyncio.to_thread(run_state, run_id)
        if state.get("schedule_revision"):
            current = next((t for t in await asyncio.to_thread(tasks) if t["id"] == task["id"]),None)
            if not current or not current["enabled"] or current["updated_at"] != state["schedule_revision"]:
                mark(run_id,"interrupted",error="Automation revision or permissions changed before execution.")
                return
        if not start_run(run_id,task):
            return
        recovering = bool(state.get("recovery_count"))
        token = checkpoints.ACTIVE.set((run_id, recovering))
        if state.get("generation_complete"):
            # A completed response is durable. Never re-send an uncertain
            # delivery, even if the server crashed immediately after submission.
            output = state.get("response") or ""
            if state.get("message_delivery_status") == "not_requested":
                await asyncio.to_thread(_deliver_update, run_id, task, output)
            elif state.get("message_delivery_status") == "sending":
                await asyncio.to_thread(_message_delivery_status,run_id,"uncertain","Previous delivery may have occurred; it was not retried.")
            mark(run_id,"completed",output)
            await asyncio.to_thread(checkpoints.prune,run_id)
            return
        # The same chat tools and model are used, but messages never enter
        # chat history, working context, summaries or the Brain graph.
        # Only the explicitly authorized calendar target may be mutated.
        from ..brain import unattended
        context=unattended.daily(run_id,task)
        context.__enter__()
        authority=context
        req=ChatRequest(message=task["prompt"],session_id=session_id,
                        mode="auto",thinking_level="balanced",use_memory=False)
        result=await run_chat(req,BackgroundRequest(),ephemeral=True,
                              unattended_target=task.get("id"), unattended_revision=task.get("updated_at"),
                              unattended_timezone=task["timezone"],
                              unattended_mail_accounts=json.loads(task.get("mail_account_ids_json") or "[]") or
                                     ([task["mail_account_id"]] if task.get("mail_account_id") else []))
        async def collect():
            nonlocal error, got_done
            async for frame in result.body_iterator:
                if isinstance(frame,bytes): frame=frame.decode("utf-8","replace")
                kind=None;payload={}
                for line in frame.splitlines():
                    if line.startswith("event:"): kind=line[6:].strip()
                    if line.startswith("data:"):
                        try: payload=json.loads(line[5:].strip())
                        except (ValueError,TypeError): pass
                if kind=="status":
                    await asyncio.to_thread(_run_phase, run_id, payload.get("message", ""))
                if kind=="token": captured.append(str(payload.get("token") or ""))
                if kind=="error": error=str(payload.get("message") or "Generation failed")
                if kind=="done":
                    got_done=True
                    if payload.get("done_reason") == "length":
                        error="Model output limit reached; the partial response was not delivered."
                if kind=="proposal":
                    captured.append("\n\n[An action needs approval in the interactive chat and was NOT performed.]")
        await asyncio.wait_for(collect(),timeout=900)
        authority.__exit__(None,None,None)
        authority=None
        output="".join(captured).strip()
        if error: mark(run_id,"failed",output,error)
        elif not got_done: mark(run_id,"failed",output,"The response ended before completion; no message was sent")
        elif not output: mark(run_id,"failed","","No response was generated")
        else:
            current=next((t for t in await asyncio.to_thread(tasks) if t["id"]==task["id"]),None)
            if not current or not current["enabled"] or current["updated_at"]!=task["updated_at"]:
                mark(run_id,"interrupted",output,error="Automation changed during generation; delivery suppressed.")
                return
            await asyncio.to_thread(save_generation,run_id,output)
            await asyncio.to_thread(_deliver_update, run_id, task, output)
            current=next((t for t in await asyncio.to_thread(tasks) if t["id"]==task["id"]),None)
            success=bool(current and current["enabled"] and current["updated_at"]==task["updated_at"] and
                         await asyncio.to_thread(notify_run,run_id,task,output))
            mark(run_id,"completed",output,notified=success)
            await asyncio.to_thread(checkpoints.prune,run_id)
    except asyncio.CancelledError:
        mark(run_id,"interrupted","".join(captured),"The local PODA server stopped")
        raise
    except Exception as exc:
        mark(run_id,"failed","".join(captured),f"{type(exc).__name__}: {exc}")
    finally:
        if authority is not None:
            authority.__exit__(None,None,None)
        if token is not None:
            checkpoints.ACTIVE.reset(token)
        _RUNNING.discard(run_id)
        _ACTIVE_SCHEDULES.discard(task["id"])


async def scheduler():
    """PODA's process-owned loop; schedules do not run while PODA is shut down."""
    try:
        try:
            recovered=await asyncio.to_thread(recoverable_runs)
            for item in recovered:
                launch(item["run_id"],item["task"])
        except Exception as exc:
            print(f"[PODA daily recovery] {type(exc).__name__}: {exc}")
        while True:
            try:
                due=await asyncio.to_thread(claim_due)
                for item in due:
                    launch(item["run_id"],item["task"])
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                print(f"[PODA daily scheduler] {type(exc).__name__}: {exc}")
            await asyncio.sleep(20)
    finally:
        workers=tuple(_WORKERS)
        for worker in workers:
            worker.cancel()
        if workers:
            await asyncio.gather(*workers,return_exceptions=True)
