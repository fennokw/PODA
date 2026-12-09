"""Compatibility working-context views over the canonical experience graph."""
from __future__ import annotations

from contextlib import closing

from ..runtime.db import connect
from ..brain import graph


def request_before_retry(session_id):
    from ..brain.context import resolve
    from ..brain.routing import attachment_retry
    res=resolve("Try again","Try again",session_id,classify=False)
    selected=attachment_retry(res,"Try again")
    return selected if selected!="Try again" else None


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
