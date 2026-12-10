"""Milestone 7: exercise real dispatcher claims, not simulated tool results."""
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from uuid import uuid4
import io
import json
import wave
from types import SimpleNamespace

import pytest

from poda_app.agent import tools
from poda_app.brain import context, execution, unattended
from poda_app.daily_updates import service as daily, checkpoints
from poda_app.runtime.db import connect, get_setting, set_setting
from poda_app.workload import service as workload
from poda_app.connectors.calendar import service as calendar
from poda_app.connectors.messaging import remote, chat_commands, service as messaging


def resolution(message, session):
    res=context.resolve(message,message,session,use_memory=False,ephemeral=True,classify=False)
    res.unattended=True
    return res


def queued(task):
    run=str(uuid4())
    with closing(connect()) as db,db:
        db.execute("INSERT INTO daily_prompt_runs(id,prompt_id,slot_key,scheduled_for,status,schedule_revision) VALUES(?,?,?,?,?,?)",
                   (run,task['id'],run,datetime.now(timezone.utc).isoformat(),'queued',task['updated_at']))
    return run


def test_daily_exact_scope_grants_replay_and_revocation(client):
    label='Milestone 7 '+str(uuid4())
    task=daily.save('Test unattended','Create tracked work items in the selected project.', ['08:00'],'UTC',
                    permissions=[{'tool':'workload_add','scope':{'project':label}}],direct=True)
    run=queued(task)
    sid='daily-'+run
    args={'title':'Approved synthetic task','project':label}
    try:
        assert daily.start_run(run,task)
        assert not daily.start_run(run,task)
        res=resolution(task['prompt'],sid)
        with execution.scope(res):
            denied=tools.execute('workload_add',args,approved=True,session_id=sid)
        assert denied['receipt']['outcome']=='blocked'
        with unattended.daily(run,task) as occ:
            with pytest.raises(PermissionError):
                with execution.scope(resolution('Different instruction',sid)): pass
            with pytest.raises(ValueError):tools.execute_direct('workload_add',args,approved=True)
            with execution.scope(res):
                wrong=tools.execute('workload_add',{**args,'project':'other'},approved=True,session_id=sid)
                assert wrong['receipt']['outcome']=='blocked',wrong
                result=tools.execute('workload_add',args,approved=True,session_id=sid)
                assert result['receipt']['outcome']=='succeeded',result
                replay=tools.execute('workload_add',args,approved=True,session_id=sid)
                assert replay['receipt']['outcome']=='blocked',replay
                # Independent UI revocation while this occurrence is live.
                with ThreadPoolExecutor(1) as pool:
                    changed=pool.submit(lambda:client.put('/daily-updates/'+task['id'],json={'title':task['title'],'prompt':task['prompt'],
                        'times':['08:00'],'timezone':'UTC','enabled':False})).result()
                assert changed.status_code==200,changed.text
                denied=tools.execute('workload_add',{**args,'title':'Revoked'},approved=True,session_id=sid)
                assert denied['receipt']['outcome']=='blocked',denied
            with closing(connect()) as db:
                assert db.execute('SELECT COUNT(*) FROM brain_unattended_claims WHERE identity=? AND mutating=1',(occ.identity,)).fetchone()[0]==1
                assert db.execute('SELECT COUNT(*) FROM workload_items WHERE project=?',(label,)).fetchone()[0]==1
                assert db.execute('SELECT COUNT(*) FROM messages WHERE session_id=?',(sid,)).fetchone()[0]==0
        assert unattended.ACTIVE.get() is None
    finally:
        daily.remove(task['id'],direct=True)
        for item in workload.all_items(True):
            if item['project']==label:workload.delete_item(item['id'],direct=True)


def test_remote_real_calendar_claim_and_forged_config(client,monkeypatch):
    original=get_setting('calendar_provider_v1','')
    old=get_setting(remote._SETTING,'')
    monkeypatch.setattr(messaging,'allowed',lambda *args:True)
    monkeypatch.setattr(messaging.egress,'offline_mode',lambda:False)
    calendar.activate('local')
    cfg={'enabled':True,'provider':'apple','chat_id':'test','revision':uuid4().hex,
         'cursor':'91','calendar_create':True,'calendar_provider':'local','data_source_id':'local'}
    set_setting(remote._SETTING,json.dumps(cfg))
    command='Add a calendar event on 2027-01-19 at 5pm.'
    args={'title':'Unattended test '+uuid4().hex,'start':'2027-01-19T17:00:00Z'}
    try:
        with pytest.raises(PermissionError):
            with unattended.message('remote',{**cfg,'calendar_create':False},'91',command):pass
        with pytest.raises(PermissionError):
            with unattended.message('remote',cfg,'90',command):pass
        with unattended.message('remote',cfg,'91',command) as occ:
            res=resolution(command,occ.session)
            with calendar.bound(calendar.binding()), execution.scope(res):
                result=tools.execute('notion_calendar_create',args,approved=True,session_id=occ.session)
                assert result['receipt']['outcome']=='succeeded',result
                assert result['result']['result']['verified'],result
                denied=tools.execute('notion_calendar_create',{**args,'title':'Another event'},approved=True,session_id=occ.session)
                assert denied['receipt']['outcome']=='blocked',denied
                denied=tools.execute('workload_add',{'title':'Outside remote'},approved=True,session_id=occ.session)
                assert denied['receipt']['outcome']=='blocked',denied
            with closing(connect()) as db:
                assert db.execute('SELECT COUNT(*) FROM brain_unattended_claims WHERE identity=? AND mutating=1',(occ.identity,)).fetchone()[0]==1
        with pytest.raises(PermissionError):
            with unattended.message('remote',cfg,'91',command):pass
        assert len([e for e in calendar.events_between('2027-01-19','2027-01-19')['events'] if e['title']==args['title']])==1
    finally:
        set_setting(remote._SETTING,old)
        set_setting('calendar_provider_v1',original)


def test_raw_record_helpers_and_direct_ui_escalation_denied(client):
    with pytest.raises(PermissionError):daily._save('raw','raw',['08:00'],'UTC',True,None,None,None,None)
    with pytest.raises(PermissionError):daily._remove('raw')
    with pytest.raises(PermissionError):workload._save_item({'title':'raw'})
    with pytest.raises(PermissionError):workload._delete_item('raw')
    assert not any(x['title']=='raw' for x in workload.all_items(True))


def test_voice_exact_local_recording_and_readback(client,monkeypatch,tmp_path):
    from poda_app.connectors import voice
    model=tmp_path/'local.bin';model.write_bytes(b'fixture')
    old=get_setting(voice.MODEL_KEY,'')
    set_setting(voice.MODEL_KEY,str(model))
    monkeypatch.setattr(voice,'whisper_binary',lambda:'/synthetic/whisper-cli')
    audio=io.BytesIO()
    with wave.open(audio,'wb') as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(b'\0\0'*160)
    data=audio.getvalue();calls=[]
    def run(argv,**kw):
        assert argv[0]=='/synthetic/whisper-cli' and argv[2]==str(model)
        from pathlib import Path
        assert Path(argv[4]).read_bytes()==data
        Path(argv[argv.index('-of')+1]+'.txt').write_text('Reviewed voice fixture')
        calls.append(argv)
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(voice.subprocess,'run',run)
    try:
        with pytest.raises(PermissionError):voice._transcribe(data,'/synthetic/whisper-cli',str(model))
        with pytest.raises(PermissionError):voice.transcribe_wav(data)
        assert not calls
        result=client.post('/connections/voice/transcribe',files={'file':('fixture.wav',data,'audio/wav')})
        assert result.status_code==200,result.text
        assert result.json()=={'text':'Reviewed voice fixture'}
        assert len(calls)==1
        with closing(connect()) as db:
            assert db.execute("SELECT COUNT(*) FROM brain_provider_dispatches p JOIN action_receipts r ON r.id=p.receipt_id WHERE p.operation='voice.transcribe' AND r.outcome='succeeded'").fetchone()[0]>=1
            assert db.execute("SELECT COUNT(*) FROM messages WHERE content LIKE '%Reviewed voice fixture%'").fetchone()[0]==0
    finally:set_setting(voice.MODEL_KEY,old)


def test_monitor_actual_dispatch_and_checkpoint_reuse(client,monkeypatch):
    original=get_setting('calendar_provider_v1','')
    old=get_setting(chat_commands._KEY,'')
    monkeypatch.setattr(messaging,'allowed',lambda *args:True)
    monkeypatch.setattr(messaging.egress,'offline_mode',lambda:False)
    calendar.activate('local')
    cfg={'provider':'apple','chat_id':'monitor-fixture','revision':uuid4().hex,
         'cursor':'92','calendar':True,'calendar_edit':False,'agenda':True,
         'calendar_provider':'local','data_source':'local','coding_root':''}
    key='apple|monitor-fixture'
    set_setting(chat_commands._KEY,json.dumps({key:cfg}))
    command='Add two calendar events on 2027-01-20.'
    try:
        with unattended.message('monitor',cfg,'92',command) as occ:
            with calendar.bound(calendar.binding()), execution.scope(resolution(command,occ.session)):
                for hour in (13,14):
                    result=tools.execute('notion_calendar_create',{'title':'Monitor '+uuid4().hex,'start':f'2027-01-20T{hour}:00:00Z'},approved=True,session_id=occ.session)
                    assert result['receipt']['outcome']=='succeeded',result
                blocked=tools.execute('workload_add',{'title':'Outside monitor'},approved=True,session_id=occ.session)
                assert blocked['receipt']['outcome']=='blocked',blocked
                set_setting(chat_commands._KEY,'{}')
                blocked=tools.execute('notion_calendar_create',{'title':'Revoked','start':'2027-01-20T15:00:00Z'},approved=True,session_id=occ.session)
                assert blocked['receipt']['outcome']=='blocked',blocked
    finally:
        set_setting(chat_commands._KEY,old)
        set_setting('calendar_provider_v1',original)
    label='Checkpoint '+uuid4().hex
    task=daily.save('Checkpoint','Create a tracked item.',['08:00'],'UTC',permissions=[{'tool':'workload_add','scope':{'project':label}}],direct=True)
    run=queued(task);sid='daily-'+run;args={'title':'Checkpoint item','project':label}
    try:
        assert daily.start_run(run,task)
        with unattended.daily(run,task), execution.scope(resolution(task['prompt'],sid)):
            token=checkpoints.ACTIVE.set((run,False))
            try:first=tools.execute('workload_add',args,approved=True,session_id=sid)
            finally:checkpoints.ACTIVE.reset(token)
            assert first['receipt']['outcome']=='succeeded',first
        with unattended.daily(run,task), execution.scope(resolution(task['prompt'],sid)):
            token=checkpoints.ACTIVE.set((run,True))
            try:
                again=tools.execute('workload_add',args,approved=True,session_id=sid)
                assert again['receipt']['id']==first['receipt']['id']
                blocked=tools.execute('workload_add',{**args,'title':'New recovered write'},approved=True,session_id=sid)
                assert blocked['receipt']['outcome']=='blocked'
            finally:checkpoints.ACTIVE.reset(token)
        assert sum(i['project']==label for i in workload.all_items(True))==1
    finally:
        checkpoints.prune(run)
        daily.remove(task['id'],direct=True)
        for item in workload.all_items(True):
            if item['project']==label:workload.delete_item(item['id'],direct=True)


def test_completion_notification_bound_once(client,monkeypatch):
    task=daily.save('Notice fixture','Synthetic prompt',['08:00'],'UTC',direct=True)
    run=queued(task);calls=[]
    try:
        assert daily.start_run(run,task)
        with pytest.raises(PermissionError):daily._notify('Fake','Fake')
        monkeypatch.setattr(daily,'_notify',lambda title,body:(calls.append((title,body)) or True))
        assert not daily.notify_run(run,task,'not generated')
        daily.save_generation(run,'real completed output')
        assert not daily.notify_run(run,task,'wrong output')
        assert daily.notify_run(run,task,'real completed output')
        assert not daily.notify_run(run,task,'real completed output')
        assert calls==[(task['title'],'real completed output')]
        with closing(connect()) as db:
            assert db.execute("SELECT COUNT(*) FROM brain_provider_dispatches p JOIN action_receipts r ON r.id=p.receipt_id WHERE p.operation='automation.notify' AND r.outcome='unverified'").fetchone()[0]>=1
    finally:daily.remove(task['id'],direct=True)
