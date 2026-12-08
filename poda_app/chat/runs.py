"""Server-owned chat generation with resumable, replayable streams.

Opening another PODA screen disconnects only the stream subscriber. The llama.cpp
generation task belongs to this server, not to the browser request lifecycle.
Work Discussions persist the request and latest completed phase. After a restart
they expose an interrupted checkpoint so the user can continue deliberately.
"""
from __future__ import annotations

import asyncio
import json
import time
import uuid
from contextlib import closing
from dataclasses import dataclass, field
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import ValidationError
from starlette.datastructures import UploadFile

from . import discussions
from .router import ChatRequest, chat_stream, run_chat, sse
from .inputs import InputFile, MAX_FILES, MAX_TOTAL_BYTES
from ..agent import sandbox_files
from ..memory import store
from ..runtime.db import connect, one, now_iso

router = APIRouter(prefix="/chat/runs", tags=["chat"])
MAX_ACTIVE = 4
RUN_RETENTION_SECONDS = 3600
MAX_EVENT_COUNT = 20000


@dataclass
class ChatRun:
    run_id: str
    started: float
    session_id: str = ""
    prompt: str = ""
    persistent: bool = False
    phase: str = "starting"
    events: list[tuple[int, str]] = field(default_factory=list)
    state: str = "running"
    finished_at: float | None = None
    next_id: int = 1
    task: asyncio.Task | None = None
    condition: asyncio.Condition = field(default_factory=asyncio.Condition)
    partial: list[str] = field(default_factory=list)
    terminal_seen: bool = False

    async def append(self, frame: str) -> None:
        if not frame:
            return
        header = frame.splitlines()[0]
        if header in {"event: session", "event: status"}:
            data = json.loads(next(line[5:].strip() for line in frame.splitlines() if line.startswith("data:")))
            if header == "event: session":
                self.persistent = data.get("work_discussion", self.persistent)
            else:
                self.phase = str(data.get("message", self.phase))[:120]
            if self.persistent:
                await asyncio.to_thread(checkpoint, self)
        async with self.condition:
            event_id = self.next_id
            self.next_id += 1
            self.events.append((event_id, frame))
            if len(self.events) > MAX_EVENT_COUNT:
                del self.events[:len(self.events) - MAX_EVENT_COUNT]
            if header in {"event: done","event: error"}:
                self.terminal_seen = True
            if frame.startswith("event: error"):
                self.state = "failed"
            if frame.startswith("event: token"):
                try:
                    data = json.loads(next(line[5:].strip() for line in frame.splitlines() if line.startswith("data:")))
                    self.partial.append(str(data.get("token") or ""))
                except (ValueError, StopIteration, TypeError):
                    pass
            self.condition.notify_all()


_runs: dict[str, ChatRun] = {}


def checkpoint(run: ChatRun) -> None:
    with closing(connect()) as db, db:
        db.execute("""INSERT INTO chat_run_checkpoints(run_id,session_id,state,prompt,phase,updated_at)
            VALUES (?,?,?,?,?,?) ON CONFLICT(run_id) DO UPDATE SET
                state=excluded.state,phase=excluded.phase,updated_at=excluded.updated_at""",
            (run.run_id, run.session_id, run.state, run.prompt, run.phase, now_iso()))


def interrupt_checkpoints(db) -> None:
    db.execute("UPDATE chat_run_checkpoints SET state='interrupted' WHERE state='running'")


def interrupted_checkpoints(db, session_id):
    return one(db, """SELECT run_id,phase,prompt,updated_at FROM chat_run_checkpoints
        WHERE session_id=? AND state='interrupted' AND NOT EXISTS (
            SELECT 1 FROM chat_run_checkpoints newer WHERE newer.session_id=?
            AND newer.updated_at>chat_run_checkpoints.updated_at)
        ORDER BY updated_at DESC LIMIT 1""", (session_id, session_id))


def _lookup(run_id: str) -> ChatRun:
    run = _runs.get(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="This run was not found; the PODA server may have restarted.")
    return run


async def _generate(run: ChatRun, req: ChatRequest, files: tuple[InputFile, ...] = ()) -> None:
    class PersistentRequest:
        async def is_disconnected(self) -> bool:
            return False

    try:
        request = PersistentRequest()
        response = await (run_chat(req, request, input_files=files) if files else chat_stream(req, request))  # type: ignore[arg-type]
        async for frame in response.body_iterator:
            if isinstance(frame, bytes):
                frame = frame.decode("utf-8", errors="replace")
            if not frame:
                continue
            await run.append(frame)
        if run.state == "running":
            if not run.terminal_seen:
                await run.append(sse("error", {"message":"The server response ended before its final result was available. Reopen the discussion to review any saved output."}))
            else:
                run.state = "completed"
    except asyncio.CancelledError:
        run.state = "cancelled"
        partial = "".join(run.partial).strip()
        if partial:
            try:
                provenance = await asyncio.to_thread(discussions.provenance, req.session_id)
                await asyncio.to_thread(store.save_message, "assistant", partial + "\n\n[response stopped by user]",
                                        "cancelled", req.session_id, provenance, {"completed":False}, True)
            except Exception:
                pass
        await run.append(sse("status", {"message": "cancelled"}))
        raise
    except Exception as exc:
        run.state = "failed"
        await run.append(sse("error", {"message": f"Chat run failed: {type(exc).__name__}: {exc}"}))
    finally:
        run.finished_at = time.monotonic()
        if run.persistent:
            await asyncio.to_thread(checkpoint, run)
        async with run.condition:
            run.condition.notify_all()


def _clean() -> None:
    cutoff = time.monotonic() - RUN_RETENTION_SECONDS
    for key, run in list(_runs.items()):
        if run.finished_at is not None and run.finished_at < cutoff:
            _runs.pop(key, None)


@router.post("")
async def create_run(req: ChatRequest) -> dict[str, Any]:
    return await _start_run(req)


@router.post("/with-files")
async def create_run_with_files(request: Request) -> dict[str, Any]:
    length = request.headers.get("content-length")
    if length and length.isdecimal() and int(length) > MAX_TOTAL_BYTES + 256 * 1024:
        raise HTTPException(413, "Attachments can total up to 32 MiB.")
    async with request.form(max_files=MAX_FILES, max_fields=1, max_part_size=128 * 1024) as form:
        try:
            req = ChatRequest.model_validate_json(form.get("prompt", ""))
        except ValidationError as exc:
            raise HTTPException(422, "Invalid chat prompt.") from exc
        uploads = form.getlist("files")
        if not 1 <= len(uploads) <= MAX_FILES or any(not isinstance(item, UploadFile) for item in uploads):
            raise HTTPException(422, "Attach one to four files.")
        if req.continuation_of or req.resume_workflow:
            raise HTTPException(422, "Send attachments as a new chat message.")
        files = []
        total = 0
        for item in uploads:
            try:
                name = sandbox_files.filename(item.filename or "")
            except ValueError as exc:
                raise HTTPException(422, "Rename the attachment to a normal filename and try again.") from exc
            if item.size is not None and item.size > min(sandbox_files.MAX_BYTES, MAX_TOTAL_BYTES - total):
                raise HTTPException(413, "Each attachment can be up to 16 MiB, with 32 MiB total.")
            data = await item.read(min(sandbox_files.MAX_BYTES, MAX_TOTAL_BYTES - total) + 1)
            total += len(data)
            if len(data) > sandbox_files.MAX_BYTES or total > MAX_TOTAL_BYTES:
                raise HTTPException(413, "Each attachment can be up to 16 MiB, with 32 MiB total.")
            if not data:
                raise HTTPException(422, f"{name} is empty.")
            files.append(InputFile(name, data))
    return await _start_run(req, tuple(files))


async def _start_run(req: ChatRequest, files: tuple[InputFile, ...] = ()) -> dict[str, Any]:
    _clean()
    if sum(run.state == "running" for run in _runs.values()) >= MAX_ACTIVE:
        raise HTTPException(status_code=429, detail=f"{MAX_ACTIVE} PODA responses are already running. Stop or wait for one.")
    if not req.message.strip() or len(req.message) > 30000:
        raise HTTPException(status_code=422, detail="message must contain 1–30,000 characters")
    # Assign session ID at run creation so cancellation and reconnect share the same session.
    if req.continuation_of and not req.session_id:
        from ..agent.orchestrator import get_proposal
        proposal = await asyncio.to_thread(get_proposal, req.continuation_of)
        if proposal:
            req = req.model_copy(update={"session_id": proposal["session_id"]})
    if not req.session_id:
        req = req.model_copy(update={"session_id": str(uuid.uuid4())})
    persistent = await asyncio.to_thread(discussions.provenance, req.session_id) == discussions.WORK
    if any(run.session_id == req.session_id and run.state == "running" for run in _runs.values()):
        raise HTTPException(409, "A response is already running in this chat.")
    run = ChatRun(run_id=str(uuid.uuid4()), started=time.monotonic(), session_id=req.session_id,
                  prompt=req.message, persistent=persistent)
    _runs[run.run_id] = run
    if persistent:
        await asyncio.to_thread(checkpoint, run)
    run.task = asyncio.create_task(_generate(run, req, files), name="poda-chat-" + run.run_id[:8])
    return {"run_id": run.run_id, "session_id": req.session_id, "state": run.state}


@router.get("")
async def active_runs():
    _clean()
    return {"runs":[{"run_id":run.run_id,"session_id":run.session_id,"state":run.state,
                     "phase":run.phase,"persistent":run.persistent}
                    for run in _runs.values() if run.state=="running"]}


@router.get("/{run_id}")
def status(run_id: str) -> dict[str, Any]:
    run = _runs.get(run_id)
    if run is None:
        with closing(connect()) as db:
            saved = one(db, "SELECT state,phase FROM chat_run_checkpoints WHERE run_id=?", (run_id,))
        if saved:
            return {"run_id": run_id, **saved, "last_event_id": 0, "retained_from": 0}
        run = _lookup(run_id)
    return {"run_id": run_id, "state": run.state, "last_event_id": run.next_id - 1,
            "retained_from": run.events[0][0] if run.events else 1}


@router.get("/{run_id}/stream")
async def subscribe(run_id: str, request: Request, after: int = 0):
    run = _lookup(run_id)
    if after < 0:
        raise HTTPException(status_code=422, detail="after must be non-negative")
    try:
        last_header = int(request.headers.get("last-event-id") or 0)
    except ValueError:
        last_header = 0
    cursor = max(after, last_header)

    async def events():
        nonlocal cursor
        while True:
            # Replaying event frames is idempotent if clients pass their last event ID.
            available = [(n, frame) for n, frame in run.events if n > cursor]
            for n, frame in available:
                cursor = n
                yield f"id: {n}\n" + frame
            if run.state != "running":
                if cursor < run.next_id - 1:
                    continue
                break
            if await request.is_disconnected():
                break
            try:
                async with run.condition:
                    await asyncio.wait_for(run.condition.wait_for(
                        lambda: run.state != "running" or run.next_id > cursor + 1), timeout=10)
            except asyncio.TimeoutError:
                yield sse("heartbeat", {"elapsed_seconds": int(time.monotonic() - run.started)})

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.post("/{run_id}/cancel")
async def cancel(run_id: str) -> dict[str, Any]:
    run = _lookup(run_id)
    if run.state == "running" and run.task:
        run.task.cancel()
        try:
            await asyncio.wait_for(run.task, timeout=5)
        except (asyncio.CancelledError, asyncio.TimeoutError):
            pass
    return {"run_id": run_id, "state": run.state}
