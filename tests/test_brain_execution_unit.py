import unittest
from test_brain_context_unit import ContextTests
from poda_app.brain import objectives,progress,execution

class ExecutionTests(unittest.TestCase):
    def setUp(self):
        self.f=ContextTests();self.f.setUp()
        self.addCleanup(self.f.tearDown)
        self.db=self.f.db
        self.db.commit();self.db.execute("PRAGMA foreign_keys=ON")
        objectives.install(self.db);progress.install(self.db);execution.install(self.db)
        for k in "abc":
            self.f.msg(k,"Independent objective "+k)
            objectives.begin(self.db,k,"s")
    def test_dependencies_and_priority(self):
        execution.configure(self.db,"b",1,5,["a"])
        execution.configure(self.db,"c",1,3,[])
        self.assertEqual([g["id"] for g in execution.ready(self.db)][:2],["c","a"])
        with self.assertRaises(ValueError):execution.configure(self.db,"a",1,0,["b"])
        objectives.transition(self.db,"a",1,"completed")
        self.assertEqual(execution.ready(self.db)[0]["id"],"b")
    def test_receipt_linked_before_dispatch_and_exact_readback(self):
        self.db.execute("INSERT INTO brain_objective_criteria VALUES(?,?,?,?,?,?,NULL)",("k","a","fs_read",'{"path":"/test"}',"sha256",'"expected"'))
        execution.seal(self.db,"a",1,True)
        for rid,tool in (("w","fs_write"),("r","fs_read"),("other","fs_read")):
            self.db.execute("INSERT INTO action_receipts VALUES(?,?,?,?,?,?)",(rid,"s",tool,"succeeded","observed","2026-12-06"))
        from poda_app.brain.context import resolve_db
        resolution=resolve_db(self.db,"Write and verify","Write and verify","s")
        resolution.objective_id="a";resolution.operation_mode="mutate"
        with execution.scope(resolution):
            execution.open_dispatch(self.db,"w","fs_write","s",True)
            self.assertIsNone(execution.before_dispatch(self.db,"w","fs_write",True))
            execution.observe(self.db,"w","fs_write",{},{"ok":True},True)
            self.assertEqual(self.db.execute("SELECT state FROM brain_objectives WHERE id='a'").fetchone()[0],"active")
            execution.open_dispatch(self.db,"r","fs_read","s",False,{"path":"/wrong"})
            self.assertIsNone(execution.before_dispatch(self.db,"r","fs_read",False,{"path":"/wrong"}))
            execution.observe(self.db,"r","fs_read",{"path":"/wrong"},{"ok":True,"result":{"path":"/test","sha256":"expected"}},False)
            self.assertEqual(self.db.execute("SELECT state FROM brain_objectives WHERE id='a'").fetchone()[0],"active")
            execution.open_dispatch(self.db,"other","fs_read","s",False,{"path":"/test"})
            self.assertIsNone(execution.before_dispatch(self.db,"other","fs_read",False,{"path":"/test"}))
            execution.observe(self.db,"other","fs_read",{"path":"/test"},{"ok":True,"result":{"path":"/test","sha256":"expected"}},False)
            self.assertEqual(self.db.execute("SELECT state FROM brain_objectives WHERE id='a'").fetchone()[0],"completed")
        self.db.execute("DELETE FROM action_receipts WHERE id='other'")
        self.assertEqual(self.db.execute("SELECT state FROM brain_objectives WHERE id='a'").fetchone()[0],"blocked")

    def test_generic_element_and_email_identity(self):
        expected={"bundle":"org.example.host","window":"Mixer","role":"AXCheckBox","title":"Active","value":"1"}
        payload={"identity":{"bundle":"org.example.host","window_title":"Mixer"},"elements":[{"role":"AXCheckBox","title":"Active","value":"1"}]}
        self.assertTrue(execution.check_value("desktop_native_observe","element",expected,{},payload))
        self.assertFalse(execution.check_value("desktop_native_observe","element",expected,{},dict(payload,identity={"bundle":"other","window_title":"Mixer"})))
        self.assertFalse(execution.check_value("desktop_native_observe","element",expected,{},dict(payload,elements=payload["elements"]*2)))
        self.assertFalse(execution.check_value("mail_read","read",True,{"message_id":"m","account_id":"a"},{"id":"m","account_id":"b","read":True}))

    def test_missing_mismatched_and_reused_contract_fail_closed(self):
        from poda_app.brain.context import resolve_db
        self.db.execute("INSERT INTO action_receipts VALUES(?,?,?,?,?,?)",("x","s","fs_read","running",None,"2026"))
        self.assertIn("Missing",execution.open_dispatch(self.db,"x","fs_read","s",False,{}))
        self.assertIn("Missing",execution.before_dispatch(self.db,"x","fs_read",False,{}))
        res=resolve_db(self.db,"Read file","Read file","s");res.operation_mode="read"
        with execution.scope(res):
            self.assertIsNotNone(execution.open_dispatch(self.db,"x","fs_read","other",False,{}))
            self.assertIsNone(execution.open_dispatch(self.db,"x","fs_read","s",False,{"path":"a"}))
            self.assertIsNotNone(execution.before_dispatch(self.db,"x","fs_read",False,{"path":"b"}))
            self.assertIsNone(execution.before_dispatch(self.db,"x","fs_read",False,{"path":"a"}))
            self.assertIsNotNone(execution.before_dispatch(self.db,"x","fs_read",False,{"path":"a"}))
        self.assertIsNotNone(execution.before_dispatch(self.db,"x","fs_read",False,{"path":"a"}))

    def test_scheduler_lease_and_dependency(self):
        from poda_app.brain import scheduler
        from datetime import datetime,timezone,timedelta
        scheduler.install(self.db)
        self.db.execute("INSERT INTO brain_objective_criteria VALUES(?,?,?,?,?,?,NULL)",("k","a","fs_read",'{"path":"/test"}',"sha256",'"expected"'))
        execution.configure(self.db,"a",1,5,["b"])
        version=execution.seal(self.db,"a",2,True)
        clock=datetime(2026,12,8,tzinfo=timezone.utc)
        scheduler.configure(self.db,"a",version,clock.isoformat(),None,60,2,True)
        self.assertIsNone(scheduler.claim(self.db,clock))
        objectives.transition(self.db,"b",1,"completed")
        job=scheduler.claim(self.db,clock)
        self.assertEqual(job["objective_id"],"a")
        self.assertIsNone(scheduler.claim(self.db,clock))
        later=scheduler.claim(self.db,clock+timedelta(minutes=11))
        self.assertEqual(later["attempts"],2)
        scheduler.finish(self.db,job,True,"stale lease",clock)
        self.assertEqual(scheduler.status(self.db,"a")["state"],"running")
        scheduler.finish(self.db,later,False,"unverified",clock)
        self.assertEqual(scheduler.status(self.db,"a")["state"],"blocked")

    def test_scheduler_lease_fencing(self):
        from poda_app.brain import scheduler
        from datetime import datetime,timezone,timedelta
        scheduler.install(self.db)
        self.db.execute("INSERT INTO brain_objective_criteria VALUES(?,?,?,?,?,?,NULL)",("k","a","fs_read",'{"path":"/test"}',"sha256",'"expected"'))
        version=execution.seal(self.db,"a",1,True)
        clock=datetime(2026,12,8,tzinfo=timezone.utc)
        scheduler.configure(self.db,"a",version,clock.isoformat(),None,60,3,True)
        job=scheduler.claim(self.db,clock)
        scheduler.assert_lease(self.db,"a",version,job["lease_token"],clock)
        with self.assertRaises(ValueError):
            scheduler.assert_lease(self.db,"a",version+1,job["lease_token"],clock)
        with self.assertRaises(ValueError):
            scheduler.assert_lease(self.db,"a",version,job["lease_token"],clock+timedelta(minutes=10))
        later=scheduler.claim(self.db,clock+timedelta(minutes=11))
        with self.assertRaises(ValueError):
            scheduler.assert_lease(self.db,"a",version,job["lease_token"],clock+timedelta(minutes=11))
        scheduler.assert_lease(self.db,"a",version,later["lease_token"],clock+timedelta(minutes=11))
        scheduler.cancel(self.db,"a")
        with self.assertRaises(ValueError):
            scheduler.assert_lease(self.db,"a",version,later["lease_token"],clock+timedelta(minutes=11))

    def test_reviewed_plan_scheduler_no_replay_or_stale_dispatch(self):
        import json
        from datetime import datetime,timezone,timedelta
        from unittest.mock import patch
        from poda_app.brain import plan_jobs
        from poda_app.brain.context import resolve_db
        plan_jobs.install(self.db)
        args={"path":"example.txt","content":"example"}
        plan={"steps":[{"tool":"sandbox_write","args":args,"mutating":True}],"message":"Write a file"}
        self.db.execute("INSERT INTO agent_proposals VALUES(?,?,?,?,?,?)",("p","s","pending","2026",json.dumps(plan),"[]"))
        res=resolve_db(self.db,"Write file","Write file","s")
        res.objective_id="a";res.operation_mode="mutate";res.unresolved_references=[]
        with execution.scope(res):
            execution.bind_proposal(self.db,"p")
        version=self.db.execute("SELECT version FROM brain_objectives WHERE id='a'").fetchone()[0]
        clock=datetime(2026,12,8,tzinfo=timezone.utc)
        with patch("poda_app.brain.plan_jobs.now",return_value=clock):
            with self.assertRaises(ValueError):
                plan_jobs.configure(self.db,"a",version,"p",clock.isoformat(),(clock+timedelta(hours=1)).isoformat(),False)
            plan_jobs.configure(self.db,"a",version,"p",clock.isoformat(),(clock+timedelta(hours=1)).isoformat(),True)
            job=plan_jobs.claim(self.db,clock)
            self.assertEqual(job["proposal_id"],"p")
            self.assertIsNone(plan_jobs.claim(self.db,clock))
            self.db.execute("UPDATE agent_proposals SET status='running' WHERE id='p'")
            progress.reconcile(self.db,"p")
            self.assertEqual(self.db.execute("SELECT state FROM brain_objectives WHERE id='a'").fetchone()[0],"active")
            plan_jobs.assert_lease(self.db,job,clock)
            self.db.execute("INSERT INTO action_receipts VALUES(?,?,?,?,?,?)",("scheduled","s","sandbox_write","running",None,"2026"))
            contract=execution.ExecutionContract(job["contract_id"],"s","a","mutate","approved",exact=(execution.call_key("sandbox_write",args),))
            with execution._activate(contract):
                token=plan_jobs.ACTIVE_PLAN.set(job)
                try:
                    self.assertIsNone(execution.open_dispatch(self.db,"scheduled","sandbox_write","s",True,args))
                    plan_jobs.cancel(self.db,"a","p")
                    self.assertIn("no longer valid",execution.before_dispatch(self.db,"scheduled","sandbox_write",True,args))
                finally:plan_jobs.ACTIVE_PLAN.reset(token)
            plan_jobs.finish(self.db,job,True,"stale completion")
            self.assertEqual(plan_jobs.status(self.db,"a")[0]["state"],"cancelled")
            self.assertIsNone(plan_jobs.claim(self.db,clock+timedelta(minutes=20)))

    def test_reviewed_plan_scheduler_expired_write_never_requeued(self):
        from datetime import datetime,timezone,timedelta
        from unittest.mock import patch
        from poda_app.brain import plan_jobs
        from poda_app.brain.context import resolve_db
        import json
        plan_jobs.install(self.db)
        self.db.execute("INSERT INTO agent_proposals VALUES(?,?,?,?,?,?)",("p","s","pending","2026",json.dumps({"steps":[{"tool":"sandbox_write","args":{"path":"x","content":"x"}}]}),"[]"))
        res=resolve_db(self.db,"Write file","Write file","s");res.objective_id="a";res.operation_mode="mutate";res.unresolved_references=[]
        with execution.scope(res):execution.bind_proposal(self.db,"p")
        clock=datetime(2026,12,8,tzinfo=timezone.utc)
        with patch("poda_app.brain.plan_jobs.now",return_value=clock):
            plan_jobs.configure(self.db,"a",1,"p",clock.isoformat(),(clock+timedelta(hours=1)).isoformat(),True)
            job=plan_jobs.claim(self.db,clock)
            self.assertIsNotNone(job)
            with patch("poda_app.brain.plan_jobs.now",return_value=clock+timedelta(minutes=16)):
                plan_jobs.finish(self.db,job,True,"late success")
            self.assertIsNone(plan_jobs.claim(self.db,clock+timedelta(minutes=16)))
            self.assertEqual(plan_jobs.status(self.db,"a")[0]["state"],"blocked")
            with self.assertRaises(ValueError):plan_jobs.assert_lease(self.db,job,clock+timedelta(minutes=16))

    def test_structured_connector_contract_exact_and_no_model_bypass(self):
        from poda_app.brain.context import resolve_db
        args={"page_id":"p","data_source_id":"source","confirm":True}
        self.db.execute("INSERT INTO action_receipts VALUES(?,?,?,?,?,?)",("notion","s","notion.archive_event","running",None,"2026"))
        with execution.connector_ui_scope("notion.archive_event",args,"s"):
            self.assertIsNone(execution.open_dispatch(self.db,"notion","notion.archive_event","s",True,args))
            self.assertIsNotNone(execution.before_dispatch(self.db,"notion","notion.archive_event",True,{**args,"page_id":"other"}))
            self.assertIsNone(execution.before_dispatch(self.db,"notion","notion.archive_event",True,args))
        res=resolve_db(self.db,"Read calendar","Read calendar","s")
        with execution.scope(res):
            with self.assertRaises(ValueError):
                with execution.connector_ui_scope("notion.archive_event",args,"s"):pass

    def test_hierarchy_enforced_by_both_schedulers_and_manual_completion(self):
        from poda_app.brain import scheduler,plan_jobs
        from poda_app.brain.context import resolve_db
        from datetime import datetime,timezone,timedelta
        from unittest.mock import patch
        import json
        scheduler.install(self.db);plan_jobs.install(self.db)
        self.assertEqual(execution.configure_parent(self.db,"b",1,"a",1),2)
        self.assertEqual(execution.blockers(self.db,"a"),["b"])
        self.assertEqual(execution.policy(self.db,"a")["children"],["b"])
        with self.assertRaises(ValueError):execution.configure_parent(self.db,"a",2,"b",2)
        with self.assertRaises(ValueError):execution.configure(self.db,"b",2,0,["a"])
        with self.assertRaises(ValueError):objectives.transition(self.db,"a",2,"completed")
        self.db.execute("INSERT INTO brain_objective_criteria VALUES(?,?,?,?,?,?,NULL)",("k","a","fs_read",'{"path":"/test"}',"sha256",'"expected"'))
        version=execution.seal(self.db,"a",2,True)
        args={"path":"x","content":"x"}
        self.db.execute("INSERT INTO agent_proposals VALUES(?,?,?,?,?,?)",("p","s","pending","2026",json.dumps({"steps":[{"tool":"sandbox_write","args":args}]}),"[]"))
        res=resolve_db(self.db,"Write file","Write file","s")
        res.objective_id="a";res.operation_mode="mutate";res.unresolved_references=[]
        with execution.scope(res):execution.bind_proposal(self.db,"p")
        clock=datetime(2026,12,8,tzinfo=timezone.utc)
        with patch("poda_app.brain.plan_jobs.now",return_value=clock):
            plan_jobs.configure(self.db,"a",version,"p",clock.isoformat(),(clock+timedelta(hours=1)).isoformat(),True)
            scheduler.configure(self.db,"a",version,clock.isoformat(),None,60,2,True)
            self.assertIsNone(plan_jobs.claim(self.db,clock))
            self.assertIsNone(scheduler.claim(self.db,clock))
            objectives.transition(self.db,"b",2,"completed")
            self.assertEqual(plan_jobs.claim(self.db,clock)["objective_id"],"a")
            self.assertEqual(scheduler.claim(self.db,clock)["objective_id"],"a")

    def test_proposal_cannot_resume_paused_objective(self):
        import json
        from poda_app.brain.context import resolve_db
        self.db.execute("INSERT INTO agent_proposals VALUES(?,?,?,?,?,?)",("p","s","pending","2026",json.dumps({"steps":[{"tool":"sandbox_write","args":{"path":"paused.txt","content":"example"}}]}),"[]"))
        res=resolve_db(self.db,"Write file","Write file","s")
        res.objective_id="a";res.operation_mode="mutate";res.unresolved_references=[]
        with execution.scope(res):execution.bind_proposal(self.db,"p")
        objectives.transition(self.db,"a",1,"paused")
        self.db.execute("UPDATE agent_proposals SET status='running' WHERE id='p'")
        progress.reconcile(self.db,"p")
        self.assertEqual(self.db.execute("SELECT state FROM brain_objectives WHERE id='a'").fetchone()[0],"paused")

    def test_reviewed_proposal_revision_is_invalidated_by_goal_changes(self):
        import json
        from poda_app.brain.context import resolve_db
        args={"path":"example.txt","content":"example"}
        self.db.execute("INSERT INTO agent_proposals VALUES(?,?,?,?,?,?)",("p","s","pending","2026",json.dumps({"steps":[{"tool":"sandbox_write","args":args}]}),"[]"))
        res=resolve_db(self.db,"Write file","Write file","s")
        res.objective_id="a";res.operation_mode="mutate";res.unresolved_references=[]
        with execution.scope(res):execution.bind_proposal(self.db,"p")
        version=execution.proposal_revision(self.db,"p","a")
        contract=execution.ExecutionContract("id","s","a","mutate","approved",exact=(execution.call_key("sandbox_write",args),),objective_version=version)
        with execution._activate(contract):
            self.assertIsNone(execution.validate_scope(self.db,"sandbox_write","s",True,args))
            objectives.transition(self.db,"a",version,"paused")
            objectives.transition(self.db,"a",version+1,"active")
            self.assertIn("revision changed",execution.validate_scope(self.db,"sandbox_write","s",True,args))
        with self.assertRaises(ValueError):execution.proposal_revision(self.db,"p","a")

    def test_stale_observation_cannot_complete_after_pause_or_new_write(self):
        from poda_app.brain.context import resolve_db
        self.db.execute("INSERT INTO brain_objective_criteria VALUES(?,?,?,?,?,?,NULL)",("k","a","fs_read",'{"path":"/test"}',"sha256",'"expected"'))
        execution.seal(self.db,"a",1,True)
        for rid,tool in (("read","fs_read"),("write","fs_write"),("fresh","fs_read")):
            self.db.execute("INSERT INTO action_receipts VALUES(?,?,?,?,?,?)",(rid,"s",tool,"succeeded","observed","2026-12-06"))
        res=resolve_db(self.db,"Verify the file","Verify the file","s")
        res.objective_id="a";res.operation_mode="mutate";res.unresolved_references=[]
        args={"path":"/test"};result={"ok":True,"result":{"path":"/test","sha256":"expected"}}
        with execution.scope(res):
            self.assertIsNone(execution.open_dispatch(self.db,"read","fs_read","s",False,args))
            self.assertIsNone(execution.before_dispatch(self.db,"read","fs_read",False,args))
            self.assertIsNone(execution.open_dispatch(self.db,"write","fs_write","s",True,args))
            self.assertIsNone(execution.before_dispatch(self.db,"write","fs_write",True,args))
            execution.observe(self.db,"read","fs_read",args,result,False)
            self.assertFalse(execution.finish_verified(self.db,"a"))
            self.assertIsNone(execution.open_dispatch(self.db,"fresh","fs_read","s",False,args))
            self.assertIsNone(execution.before_dispatch(self.db,"fresh","fs_read",False,args))
            objectives.transition(self.db,"a",2,"paused")
            execution.observe(self.db,"fresh","fs_read",args,result,False)
            self.assertFalse(execution.finish_verified(self.db,"a"))
            self.assertEqual(self.db.execute("SELECT state FROM brain_objectives WHERE id='a'").fetchone()[0],"paused")
        self.assertFalse(execution.check_value("fs_read","sha256","expected",args,{"path":"/other","sha256":"expected"}))
