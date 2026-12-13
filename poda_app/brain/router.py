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
        from . import lineage
        relations=lineage.parent_relations(conn,[event["id"] for event in events])
        for event in events:event["relations"]=relations.get(event["id"],[])
        return {"events": events, "before": events[0]["sequence_no"] if events and events[0]["sequence_no"] > 1 else None,
                "branch_origin":lineage.branch_origin(conn,session_id)}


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
    try:
        return learning.execute_sleep(limit)
    except ValueError as exc:
        raise HTTPException(409,str(exc)) from exc

class ProcedureReview(BaseModel):
    state: str
    expected_version: int = Field(ge=1)
    supersedes: str | None = None
    expected_superseded_version: int | None = Field(default=None,ge=1)
    details: dict[str,str] | None = None

@router.post("/learning/procedures/{identifier}/review")
def brain_procedure_review(identifier: str,body: ProcedureReview):
    try:
        if body.supersedes and body.expected_superseded_version is None:raise ValueError("Review the exact superseded revision")
        return {"version":learning.call(learning.review,identifier,body.expected_version,body.state,body.supersedes,reviewed_details=body.details,expected_superseded_version=body.expected_superseded_version)}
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


from . import neural

@router.get("/neural")
def brain_neural(response: Response):
    response.headers["Cache-Control"]="no-store"
    from ..runtime import model_catalog
    with closing(connect()) as db:
        return {"capability":neural.capability(),"adapters":neural.list_adapters(db),
                "models":[{"id":m["id"],"label":m.get("label",m["id"])} for m in model_catalog.inventory() if m.get("role")!="embedding" and not m.get("vision") and not m.get("shards")]}

@router.get("/neural/inspect")
def brain_neural_inspect(model_id: str=Query(...,max_length=256)):
    try:
        item=neural.model_item(model_id)
        data=neural.inspect_gguf(item["path"])
        return {"model_id":model_id,"base_sha256":neural.fingerprint(item["path"]),**data,"tensors":data["tensors"][:100]}
    except (ValueError,OSError) as exc:raise HTTPException(409,str(exc)) from exc

class AdapterRegistration(BaseModel):
    model_id: str
    base_sha256: str=Field(pattern="^[a-fA-F0-9]{64}$")
    procedure_id: str
    adapter_path: str
    confirm_local_artifact: bool=False

@router.post("/neural/register")
def brain_adapter_register(body:AdapterRegistration):
    if not body.confirm_local_artifact or not neural.capability()["supported"]:
        raise HTTPException(409,"Explicit local adapter approval and encrypted macOS runtime required")
    try:
        with closing(connect()) as db,db:
            return {"id":neural.register(db,body.model_id,body.base_sha256,body.procedure_id,body.adapter_path)}
    except (ValueError,OSError) as exc:raise HTTPException(409,str(exc)) from exc

class AdapterEvaluation(BaseModel):
    model_id: str
    prompt: str=Field(min_length=1,max_length=2000)

@router.post("/neural/{identifier}/evaluate")
def brain_adapter_evaluate(identifier:str,body:AdapterEvaluation):
    from ..runtime.inference import InferenceError
    try:return neural.evaluate(identifier,body.model_id,body.prompt)
    except (ValueError,InferenceError,OSError) as exc:raise HTTPException(409,str(exc)) from exc

class AdapterDeployment(BaseModel):
    state:str
    expected_version:int=Field(ge=1)
    reviewed:bool=False

@router.post("/neural/{identifier}/state")
def brain_adapter_state(identifier:str,body:AdapterDeployment):
    if body.state in {"deployed","evaluated"} and not body.reviewed:
        raise HTTPException(409,"Review the adapter deployment or deactivation")
    try:
        with closing(connect()) as db,db:
            return {"version":neural.deploy(db,identifier,body.expected_version,body.state)}
    except ValueError as exc:raise HTTPException(409,str(exc)) from exc


from . import regions

@router.get("/regions")
def brain_regions(response:Response):
    response.headers["Cache-Control"]="no-store"
    with closing(connect()) as db:return {"regions":regions.list_regions(db)}

@router.get("/regions/{identifier}")
def brain_region_members(identifier:str,response:Response):
    response.headers["Cache-Control"]="no-store"
    with closing(connect()) as db:
        return {"members":rows(db,"""SELECT m.node_id,m.membership,n.label,n.kind FROM brain_region_members m
            JOIN brain_node_view n ON n.node_id=m.node_id WHERE m.region_id=?
            ORDER BY m.membership DESC LIMIT 100""",(identifier,))}

@router.post("/regions/refresh")
def brain_regions_refresh():
    try:return regions.refresh(32)
    except (ValueError,RuntimeError,OSError) as exc:raise HTTPException(409,str(exc)) from exc

class RegionEdit(BaseModel):
    label:str=Field(min_length=1,max_length=120)
    expected_revision:int=Field(ge=1)
    locked:bool=False

@router.post("/regions/{identifier}/rename")
def brain_region_rename(identifier:str,body:RegionEdit):
    try:
        with closing(connect()) as db,db:regions.rename(db,identifier,body.expected_revision,body.label,body.locked)
    except ValueError as exc:raise HTTPException(409,str(exc)) from exc
    return {"revision":body.expected_revision+1}


from . import training

@router.get("/training")
def brain_training_status(response:Response):
    response.headers["Cache-Control"]="no-store"
    with closing(connect()) as db:return training.status(db)

class TrainingExample(BaseModel):
    procedure_id:str
    input:str=Field(min_length=1,max_length=1200)
    target:str=Field(min_length=1,max_length=1200)
    split:str
    group:str=Field(min_length=1,max_length=120)
    consent:bool=False

@router.post("/training/examples")
def brain_training_example(body:TrainingExample):
    try:
        with closing(connect()) as db,db:return {"id":training.add_example(db,body.procedure_id,body.input,body.target,body.split,body.group,body.consent)}
    except (ValueError,OSError) as exc:raise HTTPException(409,str(exc)) from exc

@router.delete("/training/examples/{identifier}")
def brain_training_delete_example(identifier:str):
    with closing(connect()) as db,db:
        db.execute("DELETE FROM brain_training_examples WHERE id=?",(identifier,))
    return {"deleted":True}

@router.get("/training/source-fingerprint")
def brain_training_fingerprint(path:str=Query(...,max_length=4096)):
    try:return {"sha256":training.source_hash(path)}
    except (ValueError,OSError) as exc:raise HTTPException(409,str(exc)) from exc

class TrainingStart(BaseModel):
    procedure_id:str
    model_id:str
    base_sha256:str=Field(pattern="^[a-f0-9]{64}$")
    source:str=Field(max_length=4096)
    source_sha256:str=Field(pattern="^[a-f0-9]{64}$")
    steps:int=Field(ge=1,le=200)
    prior_adapter_id:str|None=Field(default=None,max_length=128)
    consent:bool=False

@router.post("/training/start")
def brain_training_start(body:TrainingStart):
    try:
        with closing(connect()) as db,db:
            return {"id":training.stage(db,body.procedure_id,body.model_id,body.base_sha256,body.source,body.source_sha256,body.steps,body.consent,body.prior_adapter_id)}
    except (ValueError,OSError) as exc:raise HTTPException(409,str(exc)) from exc

@router.post("/training/{identifier}/cancel")
def brain_training_cancel(identifier:str):
    with closing(connect()) as db,db:training.cancel(db,identifier)
    return {"cancel_requested":True}

from . import lineage,privacy

@router.get("/episodes")
def brain_episodes(response:Response,session_id:str=Query(...,min_length=1,max_length=256)):
    response.headers["Cache-Control"]="no-store"
    with closing(connect()) as db:return {"episodes":lineage.episodes(db,session_id),"boundary_rule":"objective transitions, time gaps and possible subject shifts; bounded inferred projection"}

@router.get("/events/{identifier}/revisions")
def brain_event_revisions(identifier:str,response:Response):
    response.headers["Cache-Control"]="no-store"
    with closing(connect()) as db:return {"revisions":lineage.revisions(db,identifier)}

@router.post("/events/{identifier}/branch")
def brain_create_branch(identifier:str):
    """Explicit user operation: create a fresh, persistent Work Discussion.
    No prior messages, task filing, proposals, receipts or approvals are copied.
    """
    from uuid import uuid4
    from ..chat import discussions
    if not identifier or len(identifier)>256:
        raise HTTPException(422,"Invalid source experience")
    session_id=str(uuid4())
    try:
        with closing(connect()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            origin=lineage.create_branch(db,identifier,session_id)
            discussions.promote(db,session_id)
            db.execute("UPDATE chat_discussions SET title=? WHERE session_id=?",("Branched discussion",session_id))
            return {"session_id":session_id,"branch_origin":origin,"authorization_changed":False}
    except KeyError as exc:raise HTTPException(404,str(exc)) from exc
    except ValueError as exc:raise HTTPException(409,str(exc)) from exc


class ForgetExperience(BaseModel):
    confirm:bool=False

@router.post("/events/{identifier}/forget")
def brain_event_forget(identifier:str,body:ForgetExperience):
    if not body.confirm:raise HTTPException(409,"Explicit confirmation required")
    try:
        with closing(connect()) as db,db:return privacy.forget_event(db,identifier)
    except KeyError as exc:raise HTTPException(404,str(exc)) from exc
    except ValueError as exc:raise HTTPException(409,str(exc)) from exc

from . import features,topology
class FeatureExperiment(BaseModel):
    procedure_id:str
    source:str=Field(max_length=4096)
    source_sha256:str=Field(pattern="^[a-f0-9]{64}$")
    layer:int=Field(ge=0,le=200)
    strength:float=Field(ge=-2,le=2)
    positive:list[str]=Field(min_length=2,max_length=12)
    negative:list[str]=Field(min_length=2,max_length=12)
    heldout:list[str]=Field(min_length=2,max_length=12)
    consent:bool=False

@router.get("/features")
def brain_features(response:Response):
    response.headers["Cache-Control"]="no-store"
    with closing(connect()) as db:return {"capability":training.available(),"experiments":features.list_experiments(db)}

@router.post("/features")
def brain_feature_run(body:FeatureExperiment):
    try:return features.run(**body.model_dump())
    except ValueError as exc:raise HTTPException(409,str(exc)) from exc

@router.get("/neighborhood")
def brain_neighborhood(response:Response,node_id:str=Query(...,max_length=512),limit:int=Query(64,ge=1,le=100)):
    response.headers["Cache-Control"]="no-store"
    try:
        with closing(connect()) as db:
            return {**topology.neighborhood(db,node_id,limit),"detail":topology.detail(db,node_id)}
    except KeyError as exc:raise HTTPException(404,str(exc)) from exc

from . import patches
class PatchRequest(BaseModel):
    model_id:str
    base_sha256:str=Field(pattern="^[a-f0-9]{64}$")
    tensor:str=Field(min_length=1,max_length=256)
    index:int=Field(ge=0)
    delta:float=Field(ge=-1,le=1)
    consent:bool=False

@router.get("/patches")
def brain_patches(response:Response):
    response.headers["Cache-Control"]="no-store"
    with closing(connect()) as db:return {"patches":patches.list_patches(db)}

@router.post("/patches")
def brain_patch_create(body:PatchRequest):
    try:return patches.create(**body.model_dump())
    except (ValueError,OSError) as exc:raise HTTPException(409,str(exc)) from exc

class PatchEvaluation(BaseModel):
    prompt:str=Field(min_length=1,max_length=2000)

@router.post("/patches/{identifier}/evaluate")
def brain_patch_evaluate(identifier:str,body:PatchEvaluation):
    from ..runtime.inference import InferenceError
    try:return patches.evaluate(identifier,body.prompt)
    except (ValueError,OSError,InferenceError) as exc:raise HTTPException(409,str(exc)) from exc

@router.delete("/patches/{identifier}")
def brain_patch_discard(identifier:str):
    try:return patches.discard(identifier)
    except (ValueError,OSError) as exc:raise HTTPException(409,str(exc)) from exc


from . import adapter_quality

class QualityCase(BaseModel):
    prompt:str=Field(min_length=1,max_length=1500)
    expected:str=Field(min_length=1,max_length=600)
    split:str

class QualitySuite(BaseModel):
    model_id:str
    role:str
    cases:list[QualityCase]=Field(min_length=8,max_length=24)
    consent:bool=False

@router.get("/quality")
def brain_quality(response:Response):
    response.headers["Cache-Control"]="no-store"
    with closing(connect()) as db:return {"evaluations":adapter_quality.list_quality(db),"supported_roles":sorted(adapter_quality.ROLES)}

@router.post("/neural/{identifier}/quality")
def brain_quality_run(identifier:str,body:QualitySuite):
    from ..runtime.inference import InferenceError
    try:return adapter_quality.evaluate(identifier,body.model_id,body.role,[c.model_dump() for c in body.cases],body.consent)
    except (ValueError,OSError,InferenceError) as exc:raise HTTPException(409,str(exc)) from exc


from . import execution

class ObjectivePolicy(BaseModel):
    expected_version:int=Field(ge=1)
    priority:int=Field(ge=-10,le=10)
    dependencies:list[str]=Field(default_factory=list,max_length=50)

class ObjectiveCriterion(BaseModel):
    expected_version:int=Field(ge=1)
    tool:str
    args:dict
    field:str
    expected:object

class ObjectiveReview(BaseModel):
    expected_version:int=Field(ge=1)
    confirm:bool=False

@router.post("/objectives/{identifier}/seal")
def brain_objective_seal(identifier:str,body:ObjectiveReview):
    try:return {"version":objectives.call(execution.seal,identifier,body.expected_version,body.confirm)}
    except (ValueError,KeyError) as exc:raise HTTPException(409,str(exc)) from exc

@router.post("/objectives/{identifier}/verify")
def brain_verify_objective(identifier:str,body:ObjectiveReview):
    try:return execution.verify_objective(identifier,body.expected_version,body.confirm)
    except (ValueError,KeyError) as exc:raise HTTPException(409,str(exc)) from exc

@router.get("/queue")
def brain_queue(response:Response):
    response.headers["Cache-Control"]="no-store"
    from . import progression
    with closing(connect()) as db:
        return {"objectives":execution.ready(db),"work":progression.queue_view(db)}

@router.post("/objectives/{identifier}/policy")
def brain_objective_policy(identifier:str,body:ObjectivePolicy):
    try:return {"version":objectives.call(execution.configure,identifier,body.expected_version,body.priority,body.dependencies)}
    except (ValueError,KeyError) as exc:raise HTTPException(409,str(exc)) from exc

@router.post("/objectives/{identifier}/criteria")
def brain_objective_criteria(identifier:str,body:ObjectiveCriterion):
    try:return {"id":objectives.call(execution.add_criterion,identifier,body.expected_version,body.tool,body.args,body.field,body.expected)}
    except (ValueError,KeyError) as exc:raise HTTPException(409,str(exc)) from exc


class VerificationSchedule(BaseModel):
    expected_version:int=Field(ge=1)
    due_at:str
    deadline:str|None=None
    interval_seconds:int=Field(default=300,ge=60,le=86400)
    max_attempts:int=Field(default=3,ge=1,le=10)
    confirm:bool=False

@router.post("/objectives/{identifier}/schedule-verification")
def schedule_verification(identifier:str,body:VerificationSchedule):
    from . import scheduler
    try:
        objectives.call(scheduler.configure,identifier,body.expected_version,body.due_at,body.deadline,body.interval_seconds,body.max_attempts,body.confirm)
        return {"schedule":objectives.call(scheduler.status,identifier)}
    except (ValueError,KeyError) as exc:raise HTTPException(409,str(exc)) from exc

@router.delete("/objectives/{identifier}/schedule-verification")
def cancel_verification(identifier:str):
    from . import scheduler
    objectives.call(scheduler.cancel,identifier)
    return {"schedule":objectives.call(scheduler.status,identifier)}


class PlanSchedule(BaseModel):
    expected_version:int=Field(ge=1)
    proposal_id:str=Field(min_length=1,max_length=128)
    due_at:str
    deadline:str
    confirm:bool=False

@router.post("/objectives/{identifier}/schedule-plan")
def schedule_plan(identifier:str,body:PlanSchedule):
    from . import plan_jobs
    try:
        with closing(connect()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            plan_jobs.configure(db,identifier,body.expected_version,body.proposal_id,body.due_at,body.deadline,body.confirm)
            return {"scheduled_plans":plan_jobs.status(db,identifier)}
    except (ValueError,KeyError) as exc:raise HTTPException(409,str(exc)) from exc

@router.delete("/objectives/{identifier}/schedule-plan/{proposal_id}")
def cancel_plan(identifier:str,proposal_id:str):
    from . import plan_jobs
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        plan_jobs.cancel(db,identifier,proposal_id)
        return {"scheduled_plans":plan_jobs.status(db,identifier)}


class ObjectiveParent(BaseModel):
    expected_version:int=Field(ge=1)
    parent_id:str|None=Field(default=None,max_length=128)
    parent_version:int|None=Field(default=None,ge=1)

@router.post("/objectives/{identifier}/parent")
def brain_objective_parent(identifier:str,body:ObjectiveParent):
    try:
        with closing(connect()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            version=execution.configure_parent(db,identifier,body.expected_version,body.parent_id,body.parent_version)
            return {"version":version,**execution.policy(db,identifier)}
    except (ValueError,KeyError) as exc:raise HTTPException(409,str(exc)) from exc


class ReplanSchedule(BaseModel):
    expected_version:int=Field(ge=1)
    due_at:str
    deadline:str
    interval_seconds:int=Field(default=300,ge=60,le=86400)
    max_attempts:int=Field(default=3,ge=1,le=5)
    confirm:bool=False

@router.post("/objectives/{identifier}/schedule-replanning")
def schedule_replanning(identifier:str,body:ReplanSchedule):
    from . import progression
    try:
        with closing(connect()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            progression.configure(db,identifier,body.expected_version,body.due_at,body.deadline,body.interval_seconds,body.max_attempts,body.confirm)
            return {"replan":progression.status(db,identifier)}
    except (ValueError,KeyError) as exc:raise HTTPException(409,str(exc)) from exc

@router.delete("/objectives/{identifier}/schedule-replanning")
def cancel_replanning(identifier:str):
    from . import progression
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        progression.cancel(db,identifier)
        return {"replan":progression.status(db,identifier)}


@router.post("/objectives/{identifier}/recoveries/{case}/inspect")
def inspect_recovery(identifier:str,case:str,body:ObjectiveReview):
    from . import outcomes
    try:return outcomes.inspect(identifier,case,body.expected_version,body.confirm)
    except (ValueError,KeyError) as exc:raise HTTPException(409,str(exc)) from exc

@router.post("/objectives/{identifier}/recoveries/{case}/acknowledge")
def acknowledge_recovery(identifier:str,case:str,body:ObjectiveReview):
    from . import outcomes
    try:
        with closing(connect()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            return {"version":outcomes.acknowledge(db,identifier,case,body.expected_version,body.confirm)}
    except (ValueError,KeyError) as exc:raise HTTPException(409,str(exc)) from exc
