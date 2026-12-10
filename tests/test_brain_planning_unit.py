"""Dependency-free graph checks; runtime integration is tested separately."""
import json
import unittest
from test_brain_context_unit import ContextTests
from poda_app.brain import context, execution, objectives, progress, planning, experiences

class PersistentPlanTests(unittest.TestCase):
    def setUp(self):
        self.f=ContextTests();self.f.setUp();self.db=self.f.db
        self.addCleanup(self.f.tearDown)
        self.db.commit();self.db.execute("PRAGMA foreign_keys=ON")
        objectives.install(self.db);progress.install(self.db);execution.install(self.db)
        self.f.msg("root","Read a source, then create the output and check it.")
        objectives.begin(self.db,"root","s")
        self.res=context.resolve_db(self.db,"Read a source, then create the output and check it.","Read a source, then create the output and check it.","s",request_id="root")
        self.res.objective_id="root";self.res.operation_mode="mutate";self.res.unresolved_references=[]
        self.nodes=[{"id":"read","goal":"Inspect source","done_when":"Source read","tool":"sandbox_read","depends_on":[]},
                    {"id":"write","goal":"Create output","done_when":"Output written","tool":"sandbox_write","depends_on":["read"]},
                    {"id":"check","goal":"Check output","done_when":"Expected bytes observed","tool":"sandbox_read","depends_on":["write"]}]
        self.available={"sandbox_read","sandbox_write"}
    def outline(self):
        with execution.scope(self.res):return planning.record_outline(self.db,"root","root",self.nodes,self.available)
    def test_cycles_and_mismatched_sources(self):
        bad=[dict(n) for n in self.nodes];bad[0]["depends_on"]=["check"]
        with self.assertRaises(ValueError):planning.normalize(bad,self.available)
        with self.assertRaises(PermissionError):planning.record_outline(self.db,"root","root",self.nodes,self.available)
        self.assertIsNone(planning.active_plan(self.db,"root"))
        with execution.scope(self.res):
            with self.assertRaises(PermissionError):planning.record_outline(self.db,"root","different",self.nodes,self.available)
        self.assertIsNotNone(self.outline())
    def test_exact_order_and_durable_claims(self):
        pid=self.outline()
        read={"path":"source.txt"};write={"path":"output.txt","content":"ok"}
        steps=[{"tool":"sandbox_read","args":read,"mutating":False,"brain_subgoal":[pid,"read"]},
               {"tool":"sandbox_write","args":write,"mutating":True,"brain_subgoal":[pid,"write"]},
               {"tool":"sandbox_read","args":{"path":"output.txt"},"mutating":False,"brain_subgoal":[pid,"check"]}]
        self.db.execute("INSERT INTO agent_proposals VALUES(?,?,?,?,?,?)",("p","s","pending","2026",json.dumps({"steps":steps}),"[]"))
        with execution.scope(self.res):execution.bind_proposal(self.db,"p")
        c=execution.ExecutionContract("c","s","root","mutate","approved",exact=tuple(execution.call_key(s["tool"],s["args"]) for s in steps),objective_version=1,proposal_id="p")
        with execution._activate(c):
            for rid,tool,args,mutating in (("r2","sandbox_write",write,True),("r1","sandbox_read",read,False)):
                self.db.execute("INSERT INTO action_receipts VALUES(?,?,?,?,?,?)",(rid,"s",tool,"running",None,"2026"))
                self.assertIsNone(execution.open_dispatch(self.db,rid,tool,"s",mutating,args))
            self.assertIn("next exact",execution.before_dispatch(self.db,"r2","sandbox_write",True,write))
            self.assertIsNone(execution.before_dispatch(self.db,"r1","sandbox_read",False,read))
            self.assertIn("observation",execution.before_dispatch(self.db,"r2","sandbox_write",True,write))
            self.db.execute("UPDATE action_receipts SET outcome='succeeded',verification='read bytes' WHERE id='r1'")
            self.assertIsNone(execution.before_dispatch(self.db,"r2","sandbox_write",True,write))
            self.assertIsNotNone(execution.before_dispatch(self.db,"r2","sandbox_write",True,write))
        # Schema is idempotent and outstanding actions remain after reinstall.
        self.db.commit();planning.install(self.db)
        data=planning.details(self.db,"root")
        self.assertEqual([s["state"] for s in data["subgoals"]],["observed","dispatched","pending"])
        self.assertFalse(data["subgoals"][2]["ready"])
        self.assertEqual(self.db.execute("SELECT state FROM brain_objectives WHERE id='root'").fetchone()[0],"active")
        self.db.execute("DELETE FROM action_receipts WHERE id='r2'")
        self.assertEqual(planning.details(self.db,"root")["subgoals"][1]["state"],"uncertain")
    def test_revision_and_source_forgetting(self):
        first=self.outline()
        self.f.msg("correction","Change destination")
        objectives.attach(self.db,"root","correction")
        planning.revise(self.db,"root","correction","s")
        self.assertIsNone(planning.active_plan(self.db,"root"))
        self.assertEqual(self.db.execute("SELECT state FROM brain_goal_plans WHERE id=?",(first,)).fetchone()[0],"superseded")
        self.res.request_id="correction"
        with execution.scope(self.res):second=planning.record_outline(self.db,"root","correction",self.nodes,self.available)
        experiences.forget(self.db,"correction")
        self.assertIsNone(planning.active_plan(self.db,"root"))
        self.assertIsNone(self.db.execute("SELECT 1 FROM brain_goal_plans WHERE id=?",(second,)).fetchone())
        self.assertEqual(self.db.execute("SELECT version FROM brain_objectives WHERE id='root'").fetchone()[0],3)
