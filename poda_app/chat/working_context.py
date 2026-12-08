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
    if not session_id or not work_discussion:
        return recent(session_id,exclude_message_id)
    with closing(connect()) as db:
        latest=graph.recent(db,session_id,exclude_message_id,limit=24)
        if sum(len(r["content"])+15 for r in latest)<=12000 and len(latest)<24:
            return "\n\n".join(f'{r["role"]}: {r["content"]}' for r in reversed(latest) if r["role"] in {"user","assistant"}) or "[no previous turns in this discussion]"
        recent_ids={r["id"] for r in latest[:8]}
        earlier=[r for r in graph.lexical(db,query,session_id,exclude_message_id,limit=24) if r["id"] not in recent_ids][:5]
    earlier.sort(key=lambda r:r["sequence_no"])
    blocks=["Earlier excerpts from this Work Discussion:"] if earlier else []
    blocks.extend(f'{r["role"]}: {r["content"][:740]}' for r in earlier)
    blocks.append("Latest turns from this Work Discussion:")
    blocks.extend(f'{r["role"]}: {r["content"][:950]}' for r in reversed(latest[:8]))
    return "\n\n".join(blocks)
