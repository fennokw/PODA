"""Actual scheduler admission, tool effects, draft review and recovery in isolated local profiles."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime,timezone,timedelta
import json
from threading import Event
from time import monotonic,sleep
from uuid import uuid4

import pytest
from poda_app.agent import orchestrator,tools,sandbox_files,grants,approval_policy
from poda_app.brain import context,execution,objectives,planning,progression,plan_jobs,scheduler
from poda_app.connectors.calendar import service as calendar
from poda_app.runtime import inference,capability,models
from poda_app.runtime.db import connect,get_setting,set_setting
from test_brain_planning import setup_request,call,run_planner

@pytest.fixture
def tick(client,monkeypatch):
    real=progression.tick
    # The app's background workers must not race these deterministic manual ticks.
    monkeypatch.setattr(progression,'tick',lambda *a,**k:None)
    return real

def admitted(tick,kind=None):
    end=monotonic()+3
    while monotonic()<end:
        result=tick(kind)
        if result:return result
        sleep(.03)
    return None

def now():return datetime.now(timezone.utc)

def version(goal):
    with closing(connect()) as db:return db.execute('SELECT version FROM brain_objectives WHERE id=?',(goal,)).fetchone()[0]

def proposal(message,steps,priority=0):
    session,goal,res=setup_request(message)
    v=objectives.call(execution.configure,goal,1,priority,[])
    pid=uuid4().hex
    payload={'message':message,'steps':[{'tool':tool,'args':tools.validate_args(tool,args),'mutating':tools.TOOLS[tool]['mutating']} for tool,args in steps], 'calendar_binding':calendar.binding()}
    with closing(connect()) as db,db,execution.scope(res):
        db.execute('INSERT INTO agent_proposals(id,session_id,status,created_at,plan_json,receipt_ids_json) VALUES(?,?,?,?,?,?)',(pid,session,'pending',now().isoformat(),json.dumps(payload),'[]'))
        execution.bind_proposal(db,pid)
    return goal,pid,v

def schedule(goal,pid,v):
    current=now()
    objectives.call(plan_jobs.configure,goal,v,pid,current.isoformat(),(current+timedelta(hours=1)).isoformat(),True)

def enable_draft(goal,attempts=3):
    current=now()
    objectives.call(progression.configure,goal,version(goal),current.isoformat(),(current+timedelta(hours=1)).isoformat(),60,attempts,True)

def model_reply(monkeypatch,reply):
    monkeypatch.setattr(orchestrator,'_planner_models',lambda *_:['fixture'])
    monkeypatch.setattr(models,'resolve',lambda *a,**kw:{'profile':'balanced','model':'fixture','num_ctx':8192})
    monkeypatch.setattr(capability,'sync_ledger',lambda *a,**kw:{})
    monkeypatch.setattr(inference,'chat',lambda *a,**kw:{'message':reply})
    monkeypatch.setattr(grants,'broad_access_enabled',lambda:True)

def test_two_workers_progress_disjoint_objectives_without_same_domain_race(tick,monkeypatch):
    old=get_setting('calendar_provider_v1','');calendar.activate('local')
    tag=uuid4().hex;name=tag+'.txt';other=tag+'-other.txt';label='Scheduler '+tag
    a,pa,va=proposal('Write the first sandbox file',[('sandbox_write',{'path':name,'content':'first'})],10)
    b,pb,vb=proposal('Write another sandbox file',[('sandbox_write',{'path':other,'content':'second'})],9)
    c,pc,vc=proposal('Schedule a local calendar event',[('notion_calendar_create',{'title':label,'start':'2027-01-20T12:00:00Z'})],1)
    for g,p,v in ((a,pa,va),(b,pb,vb),(c,pc,vc)):schedule(g,p,v)
    entered=Event();release=Event();original=tools.TOOLS['sandbox_write']['handler']
    def wait_write(**args):
        if args['path']==name:
            entered.set();assert release.wait(10)
        return original(**args)
    monkeypatch.setitem(tools.TOOLS['sandbox_write'],'handler',wait_write)
    try:
        with ThreadPoolExecutor(2) as pool:
            first=pool.submit(admitted,tick)
            try:
                assert entered.wait(8)
                # Another interactive approval cannot consume this reserved domain.
                with pytest.raises(ValueError,match='reserves'):
                    orchestrator.approve(pb)
                assert orchestrator.get_proposal(pb)['status']=='pending'
                second=pool.submit(admitted,tick)
                assert second.result(8)=='plan'
                assert objectives.call(plan_jobs.status,c)[0]['state']=='executed'
                assert objectives.call(plan_jobs.status,b)[0]['state']=='queued'
                assert not (sandbox_files.root()/other).exists()
                assert any(e['title']==label for e in calendar.events_between('2027-01-20','2027-01-20')['events'])
            finally:release.set()
            assert first.result(8)=='plan'
        assert admitted(tick)=='plan'
        assert all(objectives.call(plan_jobs.status,g)[0]['state']=='executed' for g in (a,b,c))
        assert sandbox_files.read_bytes(name)==b'first' and sandbox_files.read_bytes(other)==b'second'
        states={g['id']:g['state'] for g in objectives.call(objectives.list_goals)}
        assert all(states[g]=='active' for g in (a,b,c))
        with closing(connect()) as db:
            assert not db.execute('SELECT 1 FROM brain_progression_leases WHERE objective_id IN (?,?,?)',(a,b,c)).fetchone()
    finally:
        for g in (a,b,c):
            if objectives.call(plan_jobs.status,g)[0]['state']=='queued':objectives.call(plan_jobs.cancel,g,{a:pa,b:pb,c:pc}[g])
        for e in calendar.events_between('2027-01-20','2027-01-20')['events']:
            if e['title']==label:calendar.archive_calendar_event(e['page_id'],direct=True)
        set_setting('calendar_provider_v1',old)

def test_cancel_scheduled_batch_stops_next_effect(tick,monkeypatch):
    tag=uuid4().hex;names=[tag+'-a.txt',tag+'-b.txt']
    goal,pid,v=proposal('Write both reviewed files',[('sandbox_write',{'path':n,'content':n}) for n in names],10)
    schedule(goal,pid,v)
    original=tools.TOOLS['sandbox_write']['handler']
    def write(**args):
        out=original(**args)
        if args['path']==names[0]:objectives.call(plan_jobs.cancel,goal,pid)
        return out
    monkeypatch.setitem(tools.TOOLS['sandbox_write'],'handler',write)
    assert tick()=='plan'
    assert sandbox_files.read_bytes(names[0])==names[0].encode()
    assert not (sandbox_files.root()/names[1]).exists()
    assert objectives.call(plan_jobs.status,goal)[0]['state']=='cancelled'
    assert orchestrator.get_proposal(pid)['status']=='failed'
    assert [r['state'] for r in objectives.call(planning.details,goal)['planned_actions']]==['observed','blocked']

def test_draft_continues_after_observed_stage_and_requires_fresh_approval(tick,monkeypatch):
    name=uuid4().hex+'.txt';message='Create a sandbox file and then read the file.'
    session,goal,res=setup_request(message)
    nodes=[{'id':'write','goal':'Write file','done_when':'File created','tool':'sandbox_write','depends_on':[]},
           {'id':'inspect','goal':'Read file','done_when':'Bytes observed','tool':'sandbox_read','depends_on':['write']}]
    planned=run_planner(monkeypatch,session,res,message,{'content':'PODA_PLAN '+json.dumps({'subgoals':nodes,'bindings':{'0':'write'}}),'tool_calls':[call('sandbox_write',{'path':name,'content':'evidence'})]})
    assert orchestrator.approve(planned['proposal_id'])['status']=='executed'
    enable_draft(goal)
    model_reply(monkeypatch,{'content':'PODA_PLAN '+json.dumps({'bindings':{'0':'inspect'}}),'tool_calls':[call('sandbox_read',{'path':name})]})
    assert tick('replan')=='replan'
    job=objectives.call(progression.status,goal)
    assert job['state']=='awaiting_review',job
    pid=job['proposal_id'];p=orchestrator.get_proposal(pid)
    assert p['status']=='pending' and p['receipt_ids']==[]
    assert p['plan']['brain_replan'] and p['plan']['steps'][0]['tool']=='sandbox_read'
    monkeypatch.setattr(approval_policy,'state',lambda:{'enabled':True,'generation':1})
    assert not approval_policy.permits(p)
    with pytest.raises(ValueError,match='individual review'):orchestrator.approve(pid,master=True)
    assert orchestrator.approve(pid)['status']=='executed'
    assert tick('replan') is None
    assert objectives.call(progression.status,goal)['state']=='finished'
    assert not objectives.call(planning.has_unfinished,goal)
    assert objectives.call(objectives.list_goals,session)[0]['state']=='active'

def test_replan_cancellation_during_inference_cannot_commit_new_proposal(tick,monkeypatch):
    name=uuid4().hex+'.txt';session,goal,res=setup_request('Create a sandbox file.')
    enable_draft(goal,1)
    model_reply(monkeypatch,{})
    def cancel(*a,**kw):
        objectives.call(progression.cancel,goal)
        return {'message':{'content':'Draft a file','tool_calls':[call('sandbox_write',{'path':name,'content':'never'})]}}
    monkeypatch.setattr(inference,'chat',cancel)
    assert tick('replan')=='replan'
    assert objectives.call(progression.status,goal)['state']=='cancelled'
    assert not (sandbox_files.root()/name).exists()
    assert objectives.call(objectives.list_goals,session)[0]['checkpoints']==[]


def test_failed_read_replaced_only_by_fresh_observed_receipt(tick,monkeypatch):
    name=uuid4().hex+'.txt';message='Inspect the sandbox file and create a report.'
    session,goal,res=setup_request(message)
    nodes=[{'id':'inspect','goal':'Inspect source','done_when':'Source bytes observed','tool':'sandbox_read','depends_on':[]},
           {'id':'report','goal':'Create report','done_when':'Report created','tool':'sandbox_write','depends_on':['inspect']}]
    # Initial read is a real failed dispatch, not a hypothetical failure.
    with execution.scope(res):
        binding=planning.accept_reply(goal,goal,{'subgoals':nodes,'bindings':{'0':'inspect'}},{'sandbox_read','sandbox_write'})[0]
        with planning.action_scope(binding):
            failed=tools.execute('sandbox_read',{'path':name},approved=False,session_id=session)
    assert failed['receipt']['outcome']!='succeeded'
    assert objectives.call(planning.details,goal)['subgoals'][0]['state']=='uncertain'
    assert tools.execute_direct('sandbox_write',{'path':name,'content':'recovered source'},approved=True)['result']['ok']
    enable_draft(goal)
    model_reply(monkeypatch,{'content':'PODA_PLAN '+json.dumps({'bindings':{'0':'inspect'}}),'tool_calls':[call('sandbox_read',{'path':name})]})
    assert admitted(tick,'replan')=='replan'
    job=objectives.call(progression.status,goal)
    assert job['state']=='awaiting_review',job
    assert objectives.call(planning.details,goal)['subgoals'][0]['state']=='uncertain'
    out=orchestrator.approve(job['proposal_id'])
    assert out['status']=='executed',out
    graph=objectives.call(planning.details,goal)
    assert graph['subgoals'][0]['state']=='observed'
    assert graph['subgoals'][1]['ready']
    assert graph['planned_actions'][0]['replaced_by_observed_action']
    assert graph['planned_actions'][0]['receipt_id']==failed['receipt']['id']
    objectives.call(progression.cancel,goal)


def test_uncertain_mutation_replanning_is_inspection_only(tick,monkeypatch):
    name=uuid4().hex+'.txt'
    goal,pid,v=proposal('Write a sandbox file',[('sandbox_write',{'path':name,'content':'once'})],3)
    original=tools.TOOLS['sandbox_write']['handler']
    def uncertain(**args):
        out=original(**args)
        assert out['ok']
        return {'ok':False,'error':'Synthetic lost response after file effect','result':None,'verification':'unconfirmed'}
    monkeypatch.setitem(tools.TOOLS['sandbox_write'],'handler',uncertain)
    assert orchestrator.approve(pid)['status']=='failed'
    assert sandbox_files.read_bytes(name)==b'once'
    assert objectives.call(progression._uncertain,goal)
    enable_draft(goal,1)
    model_reply(monkeypatch,{'content':'Inspect the uncertain file','tool_calls':[call('sandbox_write',{'path':name,'content':'twice'}),call('sandbox_read',{'path':name})]})
    assert admitted(tick,'replan')=='replan'
    job=objectives.call(progression.status,goal)
    assert job['state']=='awaiting_review',job
    draft=orchestrator.get_proposal(job['proposal_id'])
    assert [s['tool'] for s in draft['plan']['steps']]==['sandbox_read']
    assert draft['receipt_ids']==[] and sandbox_files.read_bytes(name)==b'once'
    assert orchestrator.approve(job['proposal_id'])['status']=='executed'
    assert tick('replan') is None
    assert objectives.call(progression.status,goal)['state']=='blocked'
    # The exact intended bytes were independently observed after the lost
    # response. Reconcile the historical effect, but never rewrite its receipt
    # or repeat the original mutation.
    from poda_app.brain import outcomes
    assert not objectives.call(progression._uncertain,goal)
    cases=objectives.call(outcomes.details,goal)['recoveries']
    assert len(cases)==1 and cases[0]['state']=='matched' and cases[0]['proof_receipt']
    original=orchestrator.get_proposal(pid)['receipt_ids'][0]
    assert cases[0]['receipt_id']==original
    assert objectives.call(outcomes.mutation_reason,goal,'sandbox_write',{'path':name,'content':'once'},True)
    assert sandbox_files.read_bytes(name)==b'once'


def test_actual_scheduled_readback_uses_existing_verifier(tick):
    import hashlib
    name=uuid4().hex+'.txt';data='verified bytes'
    assert tools.execute_direct('sandbox_write',{'path':name,'content':data},approved=True)['result']['ok']
    session,goal,res=setup_request('Verify the file has the reviewed content.')
    objectives.call(execution.add_criterion,goal,1,'sandbox_read',{'path':name},'sha256',hashlib.sha256(data.encode()).hexdigest())
    v=objectives.call(execution.seal,goal,version(goal),True)
    current=now()
    objectives.call(scheduler.configure,goal,v,current.isoformat(),(current+timedelta(hours=1)).isoformat(),60,2,True)
    assert admitted(tick,'verify')=='verify'
    assert objectives.call(scheduler.status,goal)['state']=='finished'
    assert objectives.call(objectives.list_goals,session)[0]['state']=='completed'
