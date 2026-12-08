"""Local read-only chronology API. Existing PODA session middleware applies."""
from contextlib import closing

from fastapi import APIRouter, Query, Response

from ..runtime.db import connect, rows
from . import experiences

router = APIRouter(prefix="/brain")


@router.get("/status")
def brain_status(response: Response):
    response.headers["Cache-Control"] = "no-store"
    with closing(connect()) as conn:
        return experiences.status(conn)


@router.get("/streams")
def brain_streams(response: Response, limit: int = Query(30, ge=1, le=100)):
    response.headers["Cache-Control"] = "no-store"
    with closing(connect()) as conn:
        return {"streams": rows(conn, """SELECT substr(stream_id,9) AS session_id,
                   MAX(occurred_at) AS latest_at, COUNT(*) AS event_count
            FROM brain_events WHERE stream_id LIKE 'session:%' AND state!='deleted'
            GROUP BY stream_id ORDER BY latest_at DESC LIMIT ?""", (limit,))}


@router.get("/timeline")
def brain_timeline(response: Response, session_id: str = Query(..., min_length=1, max_length=256),
                   before: int | None = Query(None, ge=1), limit: int = Query(25, ge=1, le=100)):
    response.headers["Cache-Control"] = "no-store"
    with closing(connect()) as conn:
        events = experiences.stream(conn, session_id, before=before, limit=limit)
        return {"events": events, "before": events[0]["sequence_no"] if events and events[0]["sequence_no"] > 1 else None}
