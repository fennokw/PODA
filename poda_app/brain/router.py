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


from . import learning, associations

@router.get("/learning")
def brain_learning(response: Response):
    response.headers["Cache-Control"]="no-store"
    from ..runtime.db import get_setting
    with closing(connect()) as db:
        return {**learning.status(db),"scheduled":get_setting("brain_sleep_enabled","0")=="1"}

class SleepSettings(BaseModel):
    enabled: bool

@router.post("/learning/settings")
def brain_learning_settings(body: SleepSettings):
    from ..runtime.db import set_setting
    set_setting("brain_sleep_enabled","1" if body.enabled else "0")
    return {"scheduled":body.enabled}

@router.post("/learning/run")
def brain_sleep_run(limit:int=Query(100,ge=1,le=500)):
    return learning.call(learning.run_batch,limit)

class ProcedureReview(BaseModel):
    state: str
    expected_version: int = Field(ge=1)
    supersedes: str | None = None

@router.post("/learning/procedures/{identifier}/review")
def brain_procedure_review(identifier: str,body: ProcedureReview):
    try:
        return {"version":learning.call(learning.review,identifier,body.expected_version,body.state,body.supersedes)}
    except KeyError as exc:
        raise HTTPException(404,str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409,str(exc)) from exc

@router.get("/associations")
def brain_associations(response: Response,node_id: str=Query(...,max_length=256)):
    response.headers["Cache-Control"]="no-store"
    with closing(connect()) as db:
        return {"links":associations.list_links(db,node_id)}

@router.get("/associations/{identifier}/history")
def brain_association_history(identifier: str,response: Response):
    response.headers["Cache-Control"]="no-store"
    with closing(connect()) as db:
        return {"revisions":associations.history(db,identifier)}

class WeightEdit(BaseModel):
    expected_revision: str
    weight: float = Field(ge=0,le=1)

@router.post("/associations/{identifier}/commit")
def brain_association_commit(identifier:str,body:WeightEdit):
    try:
        return associations.call(associations.commit,identifier,body.expected_revision,body.weight)
    except KeyError as exc:
        raise HTTPException(404,str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409,str(exc)) from exc

@router.post("/associations/revisions/{identifier}/rollback")
def brain_association_rollback(identifier:str):
    try:
        return associations.call(associations.rollback,identifier)
    except KeyError as exc:
        raise HTTPException(404,str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409,str(exc)) from exc
