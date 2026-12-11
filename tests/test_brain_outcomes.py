"""Exercise real effects and readback, not a model's assertion of success."""
import hashlib
from contextlib import closing
from uuid import uuid4
import pytest
from poda_app.agent import tools, orchestrator, sandbox_files
from poda_app.brain import execution, objectives, outcomes, planning
from poda_app.runtime.db import connect,get_setting,set_setting
from poda_app.connectors.calendar import service as calendar
from test_brain_progression import proposal,version
from test_brain_planning import setup_request


def digest(text):return hashlib.sha256(text.encode()).hexdigest()


def lose_response(monkeypatch,tool):
    original=tools.TOOLS[tool]['handler']
    def lost(**args):
        result=original(**args)
        assert result['ok'],result
        return {'ok':False,'result':None,'error':'response lost after effect','verification':'not confirmed'}
    monkeypatch.setitem(tools.TOOLS[tool],'handler',lost)
    return original


def case(goal):
    rows=objectives.call(outcomes.details,goal)['recoveries']
    assert len(rows)==1,rows
    return rows[0]


def read_scope(session,goal):return execution.scope(goal=goal,session=session)


def test_real_file_recovery_exact_target_and_explicit_resume(client,monkeypatch):
    path='recover-'+uuid4().hex+'.txt';args={'path':path,'content':'intended'}
    goal,pid,_=proposal('Save exact file',[('sandbox_write',args)])
    original=lose_response(monkeypatch,'sandbox_write')
    result=orchestrator.approve(pid)
    assert result['status']=='failed' and sandbox_files.read_bytes(path)==b'intended'
    rid=result['receipts'][0]['id'];session=orchestrator.get_proposal(pid)['session_id']
    c=case(goal);assert c['state']=='uncertain' and c['receipt_id']==rid and c['readback']['expected']==digest('intended')
    assert objectives.call(outcomes.mutation_reason,goal,'sandbox_write',args,True)
    assert objectives.call(outcomes.mutation_reason,goal,'sandbox_write',dict(args,content='changed'),True)
    monkeypatch.setitem(tools.TOOLS['sandbox_write'],'handler',original)
    wrong=path+'-other.txt';assert tools.execute_direct('sandbox_write',{'path':wrong,'content':'intended'},approved=True)['result']['ok']
    with read_scope(session,goal):assert tools.execute('sandbox_read',{'path':wrong},session_id=session)['result']['ok']
    assert case(goal)['state']=='uncertain'
    url=f'/brain/objectives/{goal}/recoveries/{rid}/inspect';v=version(goal)
    assert client.post(url,json={'expected_version':v,'confirm':False}).status_code==409
    assert client.post(url,json={'expected_version':v-1,'confirm':True}).status_code==409
    response=client.post(url,json={'expected_version':v,'confirm':True});assert response.status_code==200,response.text
    c=case(goal);assert c['state']=='matched' and c['proof_receipt']!=rid and c['inspections']==1
    assert orchestrator.get_proposal(pid)['status']=='failed'
    with closing(connect()) as db:
        assert db.execute('SELECT outcome FROM action_receipts WHERE id=?',(rid,)).fetchone()[0]==result['receipts'][0]['outcome']
        assert outcomes.recovered(db,rid)
    assert objectives.call(outcomes.mutation_reason,goal,'sandbox_write',args,True)
    hint=objectives.call(objectives.resume_candidate,session,'Resume objective '+goal,selected=[goal]);assert hint['resume_plan'] and 'proposal_id' not in hint
    assert objectives.call(objectives.list_goals,session)[0]['state']=='active'
    # Exact old mutation remains fenced even when a new resolution is created.
    from poda_app.brain import context
    res=context.resolve('Resume work','Resume work',session,classify=False);res.objective_id=goal;res.operation_mode='mutate';res.unresolved_references=[];res.objective_revision=version(goal)
    with execution.scope(res):
        replay=tools.execute('sandbox_write',args,approved=True,session_id=session)
    assert replay['receipt']['outcome']=='blocked' and sandbox_files.read_bytes(path)==b'intended'


def test_mismatch_manual_review_and_stale_approval(client,monkeypatch):
    path='recover-'+uuid4().hex+'.txt';args={'path':path,'content':'wanted'}
    goal,pid,_=proposal('Save exact file',[('sandbox_write',args)])
    original=lose_response(monkeypatch,'sandbox_write')
    result=orchestrator.approve(pid);assert result['status']=='failed'
    rid=result['receipts'][0]['id'];monkeypatch.setitem(tools.TOOLS['sandbox_write'],'handler',original)
    assert tools.execute_direct('sandbox_write',dict(args,content='different',expected_sha256=digest('wanted')),approved=True)['result']['ok']
    v=version(goal);url=f'/brain/objectives/{goal}/recoveries/{rid}'
    assert client.post(url+'/acknowledge',json={'expected_version':v,'confirm':True}).status_code==409
    assert client.post(url+'/inspect',json={'expected_version':v,'confirm':True}).status_code==200
    c=case(goal);assert c['state']=='uncertain' and c['observations'][-1]['matched']==0 and c['proof_receipt'] is None
    # A mismatch cannot complete a sealed criterion or unlock exact replay.
    assert not objectives.call(execution.finish_verified,goal)
    response=client.post(url+'/acknowledge',json={'expected_version':v,'confirm':True});assert response.status_code==200,response.text
    assert response.json()['version']==v+1 and case(goal)['state']=='reviewed'
    assert objectives.call(outcomes.mutation_reason,goal,'sandbox_write',args,True)
    assert not objectives.call(outcomes.recovered,rid)
    assert sandbox_files.read_bytes(path)==b'different'
    assert client.post(url+'/inspect',json={'expected_version':v,'confirm':True}).status_code==409


def test_real_calendar_recovery_pins_provider_and_event(client,monkeypatch):
    old=get_setting('calendar_provider_v1','');calendar.activate('local')
    label='Recovery '+uuid4().hex;ev=calendar.create_calendar_event(label,'2027-03-01T12:00:00Z',direct=True)['result'];page=ev['page_id']
    try:
        goal,pid,_=proposal('Rename exact event',[('notion_calendar_update',{'page_id':page,'title':label+' renamed'})])
        original=lose_response(monkeypatch,'notion_calendar_update')
        result=orchestrator.approve(pid);assert result['status']=='failed',result
        rid=result['receipts'][0]['id'];c=case(goal);assert c['readback']['args']=={'provider':'local','data_source_id':'local','page_id':page},c
        monkeypatch.setitem(tools.TOOLS['notion_calendar_update'],'handler',original)
        v=version(goal);calendar.activate('notion')
        result=outcomes.inspect(goal,rid,v,True);assert result['outcome']!='succeeded' and case(goal)['state']=='uncertain'
        calendar.activate('local')
        result=outcomes.inspect(goal,rid,v,True);assert result['outcome']=='succeeded' and case(goal)['state']=='matched'
        assert calendar.read_calendar_event('local','local',page)['result']['title']==label+' renamed'
    finally:
        calendar.activate('local');calendar.archive_calendar_event(page,direct=True);set_setting('calendar_provider_v1',old)


def test_exact_multicriterion_batch_and_evidence_deletion(client):
    session,goal,res=setup_request('Verify two exact files')
    paths=['criterion-'+uuid4().hex+'.txt' for _ in range(2)]
    for path in paths:
        assert tools.execute_direct('sandbox_write',{'path':path,'content':path},approved=True)['result']['ok']
        objectives.call(execution.add_criterion,goal,version(goal),'sandbox_read',{'path':path},'sha256',digest(path))
    v=objectives.call(execution.seal,goal,version(goal),True)
    with read_scope(session,goal):
        for path in paths:assert tools.execute('sandbox_read',{'path':path},session_id=session)['result']['ok']
    assert not objectives.call(execution.finish_verified,goal) # separate reads are not a reviewed batch
    result=execution.verify_objective(goal,v,True);assert result['completed'],result
    p=objectives.call(execution.policy,goal);assert len(p['criteria'])==2
    evidence=p['readback_evidence'];assert len(evidence)==4 and len({e['batch_id'] for e in evidence if e['batch_id']})==1
    assert objectives.call(objectives.list_goals,session)[0]['completion_basis']=='verified_readback'
    with closing(connect()) as db,db:
        db.execute('DELETE FROM action_receipts WHERE id=?',(p['criteria'][0]['receipt_id'],))
    assert objectives.call(objectives.list_goals,session)[0]['state']=='blocked'


def test_claim_clock_and_forged_criterion_link(client):
    session,goal,res=setup_request('Verify a reviewed file')
    path='clock-'+uuid4().hex+'.txt';args={'path':path,'content':'before'}
    assert tools.execute_direct('sandbox_write',args,approved=True)['result']['ok']
    cid=objectives.call(execution.add_criterion,goal,version(goal),'sandbox_read',{'path':path},'sha256',digest('before'))
    # Read before sealing: its receipt cannot be linked manually to finish the goal.
    with read_scope(session,goal):rid=tools.execute('sandbox_read',{'path':path},session_id=session)['receipt']['id']
    v=objectives.call(execution.seal,goal,version(goal),True)
    with closing(connect()) as db,db:
        db.execute('UPDATE brain_objective_criteria SET receipt_id=? WHERE id=?',(rid,cid))
        assert not execution.finish_verified(db,goal)
    # Capture fresh observation without auto-completing the criterion set.
    token=execution.VERIFY_BATCH.set(goal)
    try:
        with read_scope(session,goal):rid=tools.execute('sandbox_read',{'path':path},session_id=session)['receipt']['id']
    finally:execution.VERIFY_BATCH.reset(token)
    assert objectives.call(outcomes.criteria_ready,goal)
    later=tools.execute_direct('sandbox_write',dict(args,content='after',expected_sha256=digest('before')),approved=True)
    assert later['result']['ok']
    assert not objectives.call(outcomes.criteria_ready,goal)
    with closing(connect()) as db,db:db.execute('DELETE FROM action_receipts WHERE id=?',(later['receipt']['id'],))
    assert not objectives.call(outcomes.criteria_ready,goal) and not objectives.call(execution.finish_verified,goal)
    assert not execution.verify_objective(goal,v,True)['completed']


def test_false_success_cannot_certify_wrong_materialized_bytes(client,monkeypatch):
    path='false-success-'+uuid4().hex+'.txt';args={'path':path,'content':'actual'}
    goal,pid,_=proposal('Save exact bytes',[('sandbox_write',args)])
    original=tools.TOOLS['sandbox_write']['handler']
    def wrong_hash(**kw):
        reply=original(**kw);assert reply['ok'];reply['result']['sha256']=digest('not actual');return reply
    monkeypatch.setitem(tools.TOOLS['sandbox_write'],'handler',wrong_hash)
    result=orchestrator.approve(pid)
    assert result['status']=='failed' and result['receipts'][0]['outcome']=='unverified'
    assert sandbox_files.read_bytes(path)==b'actual' and case(goal)['state']=='uncertain'
    assert not objectives.call(execution.finish_verified,goal)


def test_workload_recovery_typed_fields_and_restart(client,monkeypatch):
    title='Task '+uuid4().hex
    created=tools.execute_direct('workload_add',{'title':title},approved=True)['result'];assert created['ok'],created
    item=created['result']['item_id'];args={'item_id':item,'progress':40}
    goal,pid,_=proposal('Update exact task progress',[('workload_update',args)])
    original=lose_response(monkeypatch,'workload_update');result=orchestrator.approve(pid);assert result['status']=='failed',result
    monkeypatch.setitem(tools.TOOLS['workload_update'],'handler',original)
    rid=result['receipts'][0]['id'];assert case(goal)['readback']['expected']=={'progress':40}
    # Simulate the crash window between receipt commit and outcome reconciliation.
    with closing(connect()) as db,db:
        db.execute("UPDATE brain_recovery_cases SET state='claimed' WHERE id=?",(rid,))
        outcomes.recover(db)
    assert case(goal)['state']=='uncertain' and objectives.call(outcomes.mutation_reason,goal,'workload_update',args,True)
    v=version(goal);result=outcomes.inspect(goal,rid,v,True);assert result['outcome']=='succeeded' and case(goal)['state']=='matched'
    objectives.call(execution.add_criterion,goal,v,'workload_details',{'item_id':item},'fields',{'progress':40})
    v=objectives.call(execution.seal,goal,version(goal),True)
    assert execution.verify_objective(goal,v,True)['completed']


def test_new_revision_rejects_old_planner_and_approval(client):
    import json
    from poda_app.runtime.db import now_iso
    session,goal,res=setup_request('Write a file');res.objective_revision=version(goal)
    path='stale-'+uuid4().hex+'.txt';args={'path':path,'content':'must not write'};pid=uuid4().hex
    payload={'message':'Write a file','steps':[{'tool':'sandbox_write','args':args,'mutating':True}]}
    with closing(connect()) as db,db,execution.scope(res):
        db.execute('INSERT INTO agent_proposals(id,session_id,status,created_at,plan_json,receipt_ids_json) VALUES(?,?,?,?,?,?)',(pid,session,'pending',now_iso(),json.dumps(payload),'[]'));execution.bind_proposal(db,pid)
    objectives.call(execution.configure,goal,res.objective_revision,1,[])
    with execution.scope(res):
        assert tools.execute('sandbox_write',args,approved=True,session_id=session)['receipt']['outcome']=='blocked'
    with pytest.raises(ValueError,match='Objective changed'):
        orchestrator.approve(pid)
    assert not (sandbox_files.root()/path).exists()
