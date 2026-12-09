"""Compatibility working-context views over the canonical experience graph."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
import re

from ..runtime.db import connect
from ..brain import graph
from .artifacts import is_attachment_retry


def request_before_retry(session_id):
    return next((s for s in recent_user_requests(session_id) if not is_attachment_retry(s)),None)


def recent_user_requests(session_id,limit=12):
    with closing(connect()) as db:
        return [r["content"] for r in graph.recent(db,session_id,limit=min(24,limit),role="user") if r["content"].strip()]


def recent(session_id,exclude_message_id=None,max_messages=12,per_message=950):
    if not session_id:
        return "[new session]"
    with closing(connect()) as db:
        found=graph.recent(db,session_id,exclude_message_id,limit=max_messages)
    return "\n\n".join(f'{r["role"]}: {r["content"][:per_message]}' for r in reversed(found) if r["role"] in {"user","assistant"}) or "[no previous turns in this session]"


def for_request(session_id,exclude_message_id,query,work_discussion):
    """Compatibility projection; selection belongs to the canonical resolver."""
    from ..brain.context import resolve
    return resolve(query,query,session_id or "",request_id=exclude_message_id,classify=False).prompt(6000)
