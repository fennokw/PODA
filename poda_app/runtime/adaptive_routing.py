"""Local operational traces and conservative, feedback-driven profile selection.

Inspired by OpenJarvis's trace-driven routing; no prompt, response, arguments,
recipient, connector results or thought text is retained here.
"""
from __future__ import annotations

import re
import time
import uuid
from statistics import median
from contextlib import closing
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from .db import connect, rows, now_iso, get_setting, set_setting

router = APIRouter(prefix="/system/adaptive-routing", tags=["runtime"])
KEY = "adaptive_routing_enabled"
MIN_SAMPLES = 5


def ensure_tables(db):
    db.execute("""CREATE TABLE IF NOT EXISTS routing_traces (
        id TEXT PRIMARY KEY, created_at TEXT NOT NULL, category TEXT NOT NULL,
        model TEXT NOT NULL, profile TEXT NOT NULL, elapsed_ms INTEGER NOT NULL,
        first_token_ms INTEGER, tool_count INTEGER NOT NULL, tool_failures INTEGER NOT NULL,
        completed INTEGER NOT NULL, rating INTEGER, scheduled INTEGER NOT NULL)""")


def category(message):
    if re.search(r"\b(code|python|javascript|debug|script|repository|refactor|implement)\b", message, re.I):
        return "coding"
    if re.search(r"\b(calendar|email|inbox|schedule|agenda|notion|task|project|mail|message|remind)\b", message, re.I):
        return "connected"
    if re.search(r"\b(derive|proof|solve|math|equation|analyze|compare|explain|optimize)\b", message, re.I):
        return "reasoning"
    return "short-chat" if len(message) <= 220 else "general"


class Trace:
    def __init__(self, message, scheduled=False):
        self.id = str(uuid.uuid4())
        self.category = category(message)
        self.scheduled = scheduled
        self.started = time.monotonic()
        self.model = self.profile = ""
        self.first_token_ms = None
        self.tool_count = self.tool_failures = 0
        self.completed = False
        self.failed = False
        self.saved = False

    def observe(self, event, data):
        if event == "status" and data.get("profile") and data.get("model"):
            self.profile = str(data["profile"])[:40]
            self.model = str(data["model"])[:180]
        elif event == "tool":
            self.tool_count += 1
            self.tool_failures += int(data.get("outcome") != "succeeded")
        elif event == "token" and self.first_token_ms is None:
            self.first_token_ms = int((time.monotonic() - self.started)*1000)
        elif event == "error" or event == "proposal":
            self.failed = True
        elif event == "done":
            self.completed = data.get("done_reason") != "length"
            self.model = str(data.get("model") or self.model)[:180]
            self.profile = str(data.get("profile") or self.profile)[:40]

    def save(self):
        if self.saved or not self.model or not self.profile:
            return
        with closing(connect()) as db, db:
            ensure_tables(db)
            db.execute("""INSERT OR IGNORE INTO routing_traces VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (self.id, now_iso(), self.category, self.model, self.profile,
                        int((time.monotonic()-self.started)*1000), self.first_token_ms,
                        self.tool_count, self.tool_failures,
                        int(self.completed and not self.failed), None, int(self.scheduled)))
            db.execute("""DELETE FROM routing_traces WHERE id NOT IN
                       (SELECT id FROM routing_traces ORDER BY created_at DESC LIMIT 500)""")
        self.saved = True


def enabled():
    return get_setting(KEY, "1") == "1"


def select(message, mode, thinking, baseline, profiles):
    # Explicit selections, vision, coding, connected data and complex reasoning
    # are never downgraded. Only comparable feedback-rated ordinary chat is used.
    if mode != "auto" or thinking != "balanced" or baseline not in {"fast", "balanced"}:
        return baseline
    group = category(message)
    if group not in {"short-chat", "general"} or not enabled():
        return baseline
    with closing(connect()) as db, db:
        ensure_tables(db)
        samples = rows(db, """SELECT profile,model,elapsed_ms,completed,rating
            FROM routing_traces WHERE category=? AND scheduled=0 AND tool_count=0
            AND rating IS NOT NULL ORDER BY created_at DESC LIMIT 120""", (group,))
    eligible = {}
    for role in ("fast", "balanced"):
        model = profiles.get(role, {}).get("model")
        observations = [x for x in samples if x["profile"] == role and x["model"] == model]
        if not model or len(observations) < MIN_SAMPLES:
            continue
        passed = [x for x in observations if x["completed"] and x["rating"] == 1]
        if len(passed)/len(observations) >= .9:
            eligible[role] = median(x["elapsed_ms"] for x in passed)
    if len(eligible) == 2:
        faster = min(eligible, key=eligible.get)
        if eligible[faster] < eligible[baseline]*.85:
            return faster
    return baseline


@router.get("")
def report():
    with closing(connect()) as db, db:
        ensure_tables(db)
        return {"enabled": enabled(), "minimum_rated_samples": MIN_SAMPLES,
                "traces": rows(db, "SELECT * FROM routing_traces ORDER BY created_at DESC LIMIT 30")}


class Settings(BaseModel):
    enabled: bool


@router.put("")
def settings(req: Settings):
    set_setting(KEY, "1" if req.enabled else "0")
    return {"enabled": req.enabled}


class Feedback(BaseModel):
    helpful: bool


@router.put("/{trace_id}/feedback")
def feedback(trace_id: str, req: Feedback):
    with closing(connect()) as db, db:
        ensure_tables(db)
        if not db.execute("UPDATE routing_traces SET rating=? WHERE id=?",
                          (1 if req.helpful else 0, trace_id)).rowcount:
            raise HTTPException(404, "Trace not found")
    return {"rated": True}


@router.delete("")
def clear():
    with closing(connect()) as db, db:
        ensure_tables(db)
        db.execute("DELETE FROM routing_traces")
    return {"deleted": True}
