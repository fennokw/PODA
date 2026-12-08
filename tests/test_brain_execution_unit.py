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
            execution.observe(self.db,"r","fs_read",{"path":"/wrong"},{"ok":True,"result":{"sha256":"expected"}},False)
            self.assertEqual(self.db.execute("SELECT state FROM brain_objectives WHERE id='a'").fetchone()[0],"active")
            execution.open_dispatch(self.db,"other","fs_read","s",False,{"path":"/test"})
            self.assertIsNone(execution.before_dispatch(self.db,"other","fs_read",False,{"path":"/test"}))
            execution.observe(self.db,"other","fs_read",{"path":"/test"},{"ok":True,"result":{"sha256":"expected"}},False)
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
