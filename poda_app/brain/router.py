"""Local read-only chronology API. Existing PODA session middleware applies."""
from contextlib import closing

from fastapi import APIRouter, Query, Response, HTTPException
from pydantic import BaseModel, Field
from . import objectives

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


@router.get("/objectives")
def brain_objectives(response: Response, session_id: str | None = Query(None,max_length=256),
                     active_only: bool=False, limit: int=Query(30,ge=1,le=100)):
    response.headers["Cache-Control"]="no-store"
    return {"objectives":objectives.call(objectives.list_goals,session_id,active_only,limit)}


class ObjectiveState(BaseModel):
    state: str = Field(min_length=1,max_length=20)
    expected_version: int = Field(ge=1)


@router.post("/objectives/{objective_id}/state")
def brain_objective_state(objective_id: str, body: ObjectiveState):
    try:
        version=objectives.call(objectives.transition,objective_id,body.expected_version,body.state)
    except KeyError as exc:
        raise HTTPException(404,str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409,str(exc)) from exc
    return {"id":objective_id,"state":body.state,"version":version,"authorization_changed":False}
