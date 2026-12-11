"""Persistent admission, priorities, deadlines and restart safety without runtime dependencies."""
import json
import unittest
from datetime import datetime,timezone,timedelta
from unittest.mock import patch
from test_brain_context_unit import ContextTests
from poda_app.brain import context,execution,objectives,progress,progression,plan_jobs,scheduler

class ProgressionTests(unittest.TestCase):
    def setUp(self):
        self.f=ContextTests();self.f.setUp();self.db=self.f.db;self.addCleanup(self.f.tearDown)
        self.db.commit();self.db.execute('PRAGMA foreign_keys=ON')
        objectives.install(self.db);progress.install(self.db);execution.install(self.db)
        scheduler.install(self.db);plan_jobs.install(self.db)
        for k in 'abcd':
            self.f.msg(k,'Independent request '+k,session=k);objectives.begin(self.db,k,k)
        self.clock=datetime(2026,12,10,12,tzinfo=timezone.utc)
        for module in (progression,plan_jobs,scheduler):
            patcher=patch.object(module,'now',return_value=self.clock);patcher.start();self.addCleanup(patcher.stop)
    def plan(self,goal,tool='sandbox_write',priority=0,delay=0,end=3600):
        version=execution.configure(self.db,goal,1,priority,[])
        args={'path':goal+'.txt','content':goal} if tool=='sandbox_write' else {'title':goal,'start':'2027-01-01T12:00:00Z'}
        plan={'steps':[{'tool':tool,'args':args,'mutating':True}], 'calendar_binding':{'provider':'local','data_source_id':'local'}}
        pid='proposal-'+goal
        self.db.execute('INSERT INTO agent_proposals VALUES(?,?,?,?,?,?)',(pid,goal,'pending','2026',json.dumps(plan),'[]'))
        res=context.resolve_db(self.db,'Independent request '+goal,'Independent request '+goal,goal,request_id=goal)
        res.objective_id=goal;res.operation_mode='mutate';res.unresolved_references=[]
        with execution.scope(res):execution.bind_proposal(self.db,pid)
        plan_jobs.configure(self.db,goal,version,pid,(self.clock+timedelta(seconds=delay)).isoformat(),(self.clock+timedelta(seconds=end)).isoformat(),True)
        return pid,version
    def verification(self,goal,priority=0):
        v=execution.configure(self.db,goal,1,priority,[])
        self.db.execute('INSERT INTO brain_objective_criteria VALUES(?,?,?,?,?,?,NULL)',('criterion-'+goal,goal,'fs_read','{"path":"/test"}','sha256','"expected"'))
        v=execution.seal(self.db,goal,v,True)
        scheduler.configure(self.db,goal,v,self.clock.isoformat(),None,60,2,True)
        return v
    def replan(self,goal,attempts=2):
        progression.configure(self.db,goal,1,self.clock.isoformat(),(self.clock+timedelta(hours=1)).isoformat(),60,attempts,True)
    def test_cross_queue_priority_and_disjoint_resources(self):
        self.plan('a',priority=7);self.verification('b',priority=10)
        self.plan('c','notion_calendar_create',priority=1);self.replan('d')
        first=progression.claim_next(self.db,self.clock)
        self.assertEqual((first['kind'],first['objective_id']),('verify','b'))
        second=progression.claim_next(self.db,self.clock)
        self.assertEqual((second['kind'],second['objective_id']),('plan','c'))
        self.assertIsNone(progression.claim_next(self.db,self.clock))
        self.assertEqual(plan_jobs.status(self.db,'a')[0]['state'],'queued')
        self.assertEqual(progression.status(self.db,'d')['attempts'],0)
        with self.assertRaisesRegex(ValueError,'reserves'):
            progression.assert_proposal_admission(self.db,'proposal-a')
        progression.recover(self.db)
        self.assertEqual(plan_jobs.status(self.db,'c')[0]['state'],'blocked')
        self.assertEqual(scheduler.status(self.db,'b')['attempts'],1)
        self.assertEqual(scheduler.status(self.db,'b')['state'],'queued')
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM brain_progression_leases').fetchone()[0],0)
        self.assertEqual(progression.claim_next(self.db,self.clock)['objective_id'],'b')
        self.assertEqual(progression.claim_next(self.db,self.clock)['objective_id'],'d')
    def test_aging_and_urgent_deadline(self):
        self.plan('a',priority=-10,delay=-1800);self.plan('b',priority=10)
        self.plan('c','notion_calendar_create',priority=-10,end=120)
        first=progression.claim_next(self.db,self.clock)
        self.assertEqual(first['objective_id'],'c')
        second=progression.claim_next(self.db,self.clock)
        self.assertEqual(second['objective_id'],'a')
    def test_interactive_running_plan_does_not_consume_scheduled_attempt(self):
        pid,_=self.plan('a',priority=5);self.plan('b',priority=10)
        self.db.execute("UPDATE agent_proposals SET status='running' WHERE id=?",(pid,))
        self.assertIsNone(progression.claim_next(self.db,self.clock))
        self.assertEqual(plan_jobs.status(self.db,'b')[0]['state'],'queued')
        self.db.execute("UPDATE agent_proposals SET status='executed' WHERE id=?",(pid,))
        self.assertEqual(progression.claim_next(self.db,self.clock)['objective_id'],'b')
    def test_draft_consent_recovery_and_source_change(self):
        with self.assertRaises(ValueError):progression.configure(self.db,'a',1,self.clock.isoformat(),(self.clock+timedelta(hours=1)).isoformat(),60,2,False)
        self.replan('a',2)
        first=progression.claim_next(self.db,self.clock)
        self.assertEqual(first['kind'],'replan')
        token=progression.ACTIVE.set(first)
        try:
            self.assertIsNotNone(progression.assert_draft(self.db))
            self.assertIn('draft-only',progression.scope_reason(self.db,None,'sandbox_write'))
            progression.recover(self.db)
            with self.assertRaises(ValueError):progression.assert_draft(self.db)
        finally:progression.ACTIVE.reset(token)
        second=progression.claim_next(self.db,self.clock)
        self.assertEqual(second['job']['attempts'],2)
        progression.recover(self.db)
        self.assertIsNone(progression.claim_next(self.db,self.clock))
        self.assertEqual(progression.status(self.db,'a')['state'],'blocked')
        self.replan('b')
        self.f.msg('new','New instruction',session='b',at='2026-12-10T12:01:00+00:00')
        objectives.attach(self.db,'b','new')
        self.assertIsNone(progression.claim_next(self.db,self.clock))
        self.assertEqual(progression.status(self.db,'b')['state'],'blocked')
    def test_internal_block_preserves_drafts_but_user_revision_does_not(self):
        self.replan('a')
        progress.update_state(self.db,'a','blocked')
        self.assertEqual(progression.status(self.db,'a')['objective_version'],2)
        objectives.transition(self.db,'a',2,'active')
        self.assertIsNone(progression.claim_next(self.db,self.clock))
        self.assertEqual(progression.status(self.db,'a')['state'],'blocked')
