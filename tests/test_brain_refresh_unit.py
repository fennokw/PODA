import json,unittest
from test_brain_context_unit import ContextTests
from poda_app.brain import objectives,execution,progress,context

class RefreshTests(unittest.TestCase):
    def test_cross_chat_returns_identity_not_action(self):
        f=ContextTests();f.setUp();self.addCleanup(f.tearDown)
        db=f.db;db.execute("PRAGMA foreign_keys=ON")
        objectives.install(db);progress.install(db);execution.install(db)
        f.msg("g","Open Music and mix a song")
        objectives.begin(db,"g","s")
        args={"label":"Music — Tracks","bundle":"com.example.music","ticket":"OLD-TICKET","pid":42,"window":12,"mode":"edit"}
        plan={"native":True,"steps":[{"tool":"desktop_native_connect","args":args,"mutating":True}]}
        db.execute("INSERT INTO agent_proposals VALUES(?,?,?,?,?,?)",("p","s","pending","2026-12-06",json.dumps(plan),"[]"))
        res=context.resolve_db(db,"Open Music and mix a song","Open Music and mix a song","s",request_id="g")
        res.objective_id="g";res.operation_mode="mutate"
        with execution.scope(res):execution.bind_proposal(db,"p")
        # The earlier pending proposal alone cannot establish an OS identity.
        self.assertIsNone(objectives.refresh_native(db,objectives.list_goals(db,"s")[0],"other"))
        contract=db.execute("SELECT contract_id FROM brain_proposal_contracts WHERE proposal_id='p'").fetchone()[0]
        approved=execution.ExecutionContract(contract,"s","g","mutate","approved","g",False,(execution.call_key("desktop_native_connect",args),),1,proposal_id="p")
        db.execute("INSERT INTO action_receipts VALUES(?,?,?,?,?,?)",("r","s","desktop_native_connect","running",None,"2026"))
        with execution._activate(approved):
            self.assertIsNone(execution.open_dispatch(db,"r","desktop_native_connect","s",True,args))
            self.assertIsNone(execution.before_dispatch(db,"r","desktop_native_connect",True,args))
            db.execute("UPDATE action_receipts SET outcome='succeeded',verification='Exact window connected' WHERE id='r'")
            execution.observe(db,"r","desktop_native_connect",args,{"ok":True,"result":{}},True)
        db.execute("UPDATE agent_proposals SET status='executed',receipt_ids_json='[\"r\"]' WHERE id='p'")
        hint=objectives.resume_candidate(db,"other","Finish what we were working on earlier in the other chat.")
        self.assertTrue(hint["refresh_only"])
        self.assertEqual(hint["target_bundle"],"com.example.music")
        self.assertNotIn("OLD-TICKET",json.dumps(hint))
        self.assertNotIn("proposal_id",hint)
        self.assertEqual(objectives.list_goals(db,"other")[0]["id"],"g")
        # Tampered proposal or missing supporting receipt cannot seed a new grant.
        db.execute("UPDATE agent_proposals SET plan_json=? WHERE id='p'",(json.dumps({"native":True,"steps":[{"tool":"desktop_native_connect","args":dict(args,bundle="wrong") }]}),))
        self.assertIsNone(objectives.refresh_native(db,objectives.list_goals(db,"s")[0],"third"))
