"""Exercise a real multi-stage planner/proposal/receipt lifecycle."""
import json
from uuid import uuid4
from contextlib import closing
import pytest
from poda_app.agent import orchestrator,tools,sandbox_files,grants
from poda_app.brain import context,execution,objectives,planning
from poda_app.memory import store
from poda_app.runtime.db import connect
from poda_app.runtime import inference

def setup_request(message):
    session="plan-"+uuid4().hex
    event=store.save_message("user",message,session_id=session,defer_memory=True)
    assert objectives.call(objectives.begin,event,session)==event
    res=context.resolve(message,message,session,request_id=event,classify=False)
    res.objective_id=event;res.operation_mode="mutate";res.unresolved_references=[]
    return session,event,res

def call(name,args):
    return {"function":{"name":name,"arguments":args}}

def run_planner(monkeypatch,session,res,message,reply,continuation=None):
    monkeypatch.setattr(orchestrator,"_planner_models",lambda *_:["fixture"])
    monkeypatch.setattr(grants,"broad_access_enabled",lambda:False)
    monkeypatch.setattr(inference,"chat",lambda *a,**kw:{"message":reply})
    return orchestrator.plan(message,{},session_id=session,profile_model="fixture",allowed_tools={"sandbox_write","sandbox_read"},brain_resolution=res,continuation_of=continuation)

def test_multistage_durable_and_resume(client,monkeypatch):
    name="plan-"+uuid4().hex+".txt"
    message="Create a sandbox file, inspect its contents, then prepare another report."
    session,goal,res=setup_request(message)
    nodes=[{"id":"write","goal":"Create the file","done_when":"Expected content saved","tool":"sandbox_write","depends_on":[]},
           {"id":"inspect","goal":"Inspect the new file","done_when":"Read back its content","tool":"sandbox_read","depends_on":["write"]},
           {"id":"report","goal":"Prepare remaining report","done_when":"Report exists","tool":"sandbox_write","depends_on":["inspect"]}]
    reply={"content":"PODA_PLAN "+json.dumps({"subgoals":nodes,"bindings":{"0":"write","1":"inspect"}}),
           "tool_calls":[call("sandbox_write",{"path":name,"content":"actual"}),call("sandbox_read",{"path":name})]}
    planned=run_planner(monkeypatch,session,res,message,reply)
    assert planned["proposal_id"] and not planned["executed"],planned
    assert [s["tool"] for s in planned["steps"]]==["sandbox_write","sandbox_read"]
    assert not (sandbox_files.root()/name).exists()
    before=objectives.call(planning.details,goal)
    assert [s["state"] for s in before["subgoals"]]==["pending","pending","unmaterialized"]
    assert before["subgoals"][0]["ready"] and not before["subgoals"][1]["ready"]
    out=orchestrator.approve(planned["proposal_id"])
    assert out["status"]=="executed",out
    assert sandbox_files.read_bytes(name)==b"actual"
    after=objectives.call(planning.details,goal)
    assert [s["state"] for s in after["subgoals"]]==["observed","observed","unmaterialized"]
    assert after["subgoals"][2]["ready"] and after["remaining_subgoals"]==["report"]
    assert len(after["planned_actions"])==2
    other="resume-"+uuid4().hex
    hint=objectives.call(objectives.resume_candidate,other,"Resume objective "+goal,selected=[goal])
    assert hint["resume_plan"] and hint["objective_id"]==goal and "proposal_id" not in hint,hint
    assert objectives.call(execution.compatible,goal,other)
    assert objectives.call(objectives.list_goals,session)[0]["state"]=="active"
    # Fresh process context sees the same graph, not reconstructed conversation.
    with closing(connect()) as db:
        assert planning.details(db,goal)==after
    ui=client.get("/brain/objectives",params={"session_id":other}).json()["objectives"]
    assert any(g["id"]==goal and g["remaining_subgoals"]==["report"] for g in ui)

def test_out_of_order_and_unbound_mutations_cannot_materialize(client,monkeypatch):
    session,goal,res=setup_request("Write one file and then a second dependent file.")
    names=["a-"+uuid4().hex+".txt","b-"+uuid4().hex+".txt"]
    nodes=[{"id":"a","goal":"First","done_when":"First exists","tool":"sandbox_write","depends_on":[]},
           {"id":"b","goal":"Second","done_when":"Second exists","tool":"sandbox_write","depends_on":["a"]}]
    reply={"content":"PODA_PLAN "+json.dumps({"subgoals":nodes,"bindings":{"0":"b"}}),
           "tool_calls":[call("sandbox_write",{"path":names[1],"content":"b"}),call("sandbox_write",{"path":names[0],"content":"a"})]}
    planned=run_planner(monkeypatch,session,res,res.query,reply)
    assert not planned["proposal_id"],planned
    assert any("prerequisite" in x["reason"] for x in planned["flagged"])
    assert any("bound" in x["reason"] for x in planned["flagged"])
    assert not any((sandbox_files.root()/n).exists() for n in names)
    graph=objectives.call(planning.details,goal)
    with execution.scope(res),planning.action_scope(None):
        out=tools.execute("sandbox_write",{"path":names[0],"content":"a"},approved=True,session_id=session)
    assert out["receipt"]["outcome"]=="blocked"
    assert not (sandbox_files.root()/names[0]).exists()
    assert graph["plan_id"]


def test_concrete_fallback_and_sealed_completion_guard(client,monkeypatch):
    session,goal,res=setup_request("Write two dependent files; inspect both before completing the task.")
    names=["first-"+uuid4().hex+".txt","second-"+uuid4().hex+".txt"]
    reply={"content":"I will create both files.","tool_calls":[call("sandbox_write",{"path":n,"content":"x"}) for n in names]}
    plan=run_planner(monkeypatch,session,res,res.query,reply)
    assert plan["proposal_id"],plan
    before=objectives.call(planning.details,goal)
    assert before["plan_source"]=="concrete"
    assert len(before["subgoals"])==3
    assert before["subgoals"][1]["depends_on"]==[before["subgoals"][0]["id"]]
    assert not before["subgoals"][1]["ready"]
    assert orchestrator.approve(plan["proposal_id"])["status"]=="executed"
    after=objectives.call(planning.details,goal)
    assert [s["state"] for s in after["subgoals"]]==["observed","observed","unmaterialized"]
    assert after["remaining_subgoals"]==["review_remaining"]
    assert objectives.call(planning.has_unfinished,goal)
    assert all(sandbox_files.read_bytes(n)==b"x" for n in names)
    # The projection can be upgraded only with a new attached user request;
    # prior concrete actions and exact receipts remain historical evidence.
    new_message="Continue the same objective and inspect the two files."
    event=store.save_message("user",new_message,session_id=session,defer_memory=True)
    objectives.call(objectives.attach,goal,event)
    fresh=context.resolve(new_message,new_message,session,request_id=event,classify=False)
    fresh.objective_id=goal;fresh.operation_mode="mutate";fresh.unresolved_references=[]
    nodes=[{"id":"one","goal":"Read first","done_when":"Bytes read","tool":"sandbox_read","depends_on":[]},
           {"id":"two","goal":"Read second","done_when":"Bytes read","tool":"sandbox_read","depends_on":["one"]}]
    with execution.scope(fresh):
        assert planning.accept_reply(goal,event,{"subgoals":nodes,"bindings":{"0":"one"}},{"sandbox_read"})
    upgraded=objectives.call(planning.details,goal)
    assert upgraded["plan_source"]=="model"
    assert upgraded["plan_id"]!=after["plan_id"]
    assert len(upgraded["planned_actions"])==2


def test_cross_domain_calendar_then_workload_dependencies(client,monkeypatch):
    from poda_app.connectors.calendar import service as calendar
    from poda_app.workload import service as workload
    from poda_app.runtime.db import get_setting,set_setting
    old=get_setting("calendar_provider_v1","")
    calendar.activate("local")
    label="Planning fixture "+uuid4().hex
    message="Schedule a local calendar event, then record the related workload item."
    session,goal,res=setup_request(message)
    nodes=[{"id":"calendar","goal":"Schedule the event","done_when":"Event is stored","tool":"notion_calendar_create","depends_on":[]},
           {"id":"work","goal":"Track workload","done_when":"Item is stored","tool":"workload_add","depends_on":["calendar"]}]
    reply={"content":"PODA_PLAN "+json.dumps({"subgoals":nodes,"bindings":{"0":"calendar","1":"work"}}),
           "tool_calls":[call("notion_calendar_create",{"title":label,"start":"2027-02-09T10:00:00Z"}),
                         call("workload_add",{"title":label,"project":label})]}
    try:
        monkeypatch.setattr(orchestrator,"_planner_models",lambda *_:["fixture"])
        monkeypatch.setattr(grants,"broad_access_enabled",lambda:False)
        monkeypatch.setattr(inference,"chat",lambda *a,**kw:{"message":reply})
        planned=orchestrator.plan(message,{"calendar":{"tool_access":calendar.capability()}},
            session_id=session,profile_model="fixture",allowed_tools={"notion_calendar_create","workload_add"},brain_resolution=res)
        assert planned["proposal_id"],planned
        before=objectives.call(planning.details,goal)
        assert before["plan_source"]=="model"
        assert [s["state"] for s in before["subgoals"]]==["pending","pending"]
        assert not any(i["title"]==label for i in workload.all_items(True))
        out=orchestrator.approve(planned["proposal_id"])
        assert out["status"]=="executed",out
        assert [r["outcome"] for r in out["receipts"]]==["succeeded","succeeded"]
        after=objectives.call(planning.details,goal)
        assert [s["state"] for s in after["subgoals"]]==["observed","observed"]
        assert after["planned_actions"][1]["depends_on"]==[after["planned_actions"][0]["id"]]
        assert any(e["title"]==label for e in calendar.events_between("2027-02-09","2027-02-09")["events"])
        assert any(i["title"]==label for i in workload.all_items(True))
        assert objectives.call(objectives.list_goals,session)[0]["state"]=="active"
    finally:
        for i in workload.all_items(True):
            if i["title"]==label:workload.delete_item(i["id"],direct=True)
        for e in calendar.events_between("2027-02-09","2027-02-09")["events"]:
            if e["title"]==label:calendar.archive_calendar_event(e["page_id"],direct=True)
        set_setting("calendar_provider_v1",old)


def test_correction_invalidates_unexecuted_exact_plan(client,monkeypatch):
    session,goal,res=setup_request("Write a file and inspect it afterwards.")
    name="stale-"+uuid4().hex+".txt"
    nodes=[{"id":"write","goal":"Write file","done_when":"Written","tool":"sandbox_write","depends_on":[]},
           {"id":"check","goal":"Check file","done_when":"Read","tool":"sandbox_read","depends_on":["write"]}]
    reply={"content":"PODA_PLAN "+json.dumps({"subgoals":nodes,"bindings":{"0":"write"}}),
           "tool_calls":[call("sandbox_write",{"path":name,"content":"old"})]}
    planned=run_planner(monkeypatch,session,res,res.query,reply)
    assert planned["proposal_id"],planned
    event=store.save_message("user","Correction: write a different file",session_id=session,defer_memory=True)
    objectives.call(objectives.attach,goal,event)
    objectives.call(planning.revise,goal,event,session)
    with pytest.raises(ValueError,match="Objective changed"):
        orchestrator.approve(planned["proposal_id"])
    assert not (sandbox_files.root()/name).exists()
    assert objectives.call(planning.details,goal)["planned_actions"][0]["state"]=="stale"
