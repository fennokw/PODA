import unittest
from unittest.mock import patch
from poda_app.brain import routing,context
from types import SimpleNamespace

class RoutingTests(unittest.TestCase):
    def setUp(self):
        mock=patch.object(routing,"web_route",return_value=False);mock.start();self.addCleanup(mock.stop)
        mock=patch.object(routing,"recovery_web_route",return_value=False);mock.start();self.addCleanup(mock.stop)
    def resolution(self,message,**kw):
        return context.Resolution(None,"s",message,message,"current",None,[],[],[],True,"fixture",0.,**kw)
    def test_capability_and_action_share_policy(self):
        from poda_app.agent import gate
        self.assertIs(gate.requested_action_intents,routing.requested_action_intents)
        self.assertIs(gate.is_capability_query,routing.is_capability_query)
        question=self.resolution("Can you write a file?")
        route=routing.decide(question,question.original)
        self.assertTrue(route.capability);self.assertFalse(route.plan_tools)
        with self.assertRaises(ValueError):routing.decide(question,"Send an email")
        action=self.resolution("Write test.py to my Desktop")
        route=routing.decide(action,action.original)
        self.assertIn("file_create",route.actions);self.assertTrue(route.plan_tools)
        self.assertIn("folder grant",gate.unsupported_action_response(action.original,{},intents=route.actions))

    def test_local_structured_export_does_not_plan_unneeded_tools(self):
        for text in ("Create a CSV with name and count", "Generate a JSON file named items.json"):
            res=self.resolution(text)
            route=routing.decide(res,text,discussion_mode="build")
            self.assertTrue(route.direct)
            self.assertFalse(route.plan_tools)
        for text in ("Create a CSV on my Desktop", "Create a CSV of emails from my inbox"):
            res=self.resolution(text)
            route=routing.decide(res,text,discussion_mode="build")
            self.assertFalse(route.direct)
            self.assertTrue(route.plan_tools)

    def test_ambiguous_and_explicit_plugin(self):
        res=self.resolution("What about those?",unresolved_references=["two possible targets"])
        self.assertFalse(routing.decide(res,res.original,mail_history={"receipt_id":"old","args":{}}).mail_read)
        res=self.resolution("Review my emails")
        self.assertFalse(routing.decide(res,res.original,plugin="desktop",native=True).mail_read)
        res=self.resolution("Review my emails")
        self.assertTrue(routing.decide(res,res.original).mail_read)

    def test_attachment_retry_respects_selected_evidence(self):
        res=self.resolution("Try again",classification={"referents":["a"]})
        res.evidence=[dict(id="b",role="user",stream_id="session:s",sequence_no=2,content="Create a file on my Desktop"),
                      dict(id="a",role="user",stream_id="session:s",sequence_no=1,content="Give me a downloadable report.md")]
        res.referents=[dict(type="experience",id="a",evidence_ids=["a"])]
        self.assertEqual(routing.attachment_retry(res,res.original),res.evidence[1]["content"])
        res.history_allowed=False
        res.classification=None
        self.assertEqual(routing.attachment_retry(res,res.original),res.original)
        res.recent_users=[res.evidence[1]]
        self.assertEqual(routing.attachment_retry(res,res.original),res.evidence[1]["content"])

    def test_explicit_current_mode_beats_unrelated_classification(self):
        import sqlite3
        from poda_app.brain import contract
        db=sqlite3.connect(":memory:");self.addCleanup(db.close)
        res=self.resolution("Write notes.txt to my Desktop",classification={"intent":"answer","operation":"answer","referents":[],"unresolved":True})
        contract.finalize(db,res,allow_history=False)
        self.assertEqual(res.operation_mode,"mutate")
        self.assertFalse(res.unresolved_references)
        res=self.resolution("How do I delete files?",classification={"intent":"resume","operation":"mutate","referents":[],"unresolved":False})
        contract.finalize(db,res,allow_history=False)
        self.assertEqual(res.operation_mode,"answer")
        self.assertEqual(res.resolved_intent,"answer")
        self.assertFalse(routing.inspect_request(res,res.original).objective_task)

    def test_mail_history_requires_exact_selected_receipt(self):
        import sqlite3
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE action_receipts(id,session_id,tool,outcome,verification,args_json,started_at)")
        db.execute("CREATE TABLE brain_dispatch_contracts(receipt_id,session_id,request_id,state,args_hash)")
        db.execute("INSERT INTO action_receipts VALUES('r','s','mail_search','succeeded','verified','{\"account_id\":\"school\"}','2026-12-01')")
        from poda_app.brain.execution import args_hash
        db.execute("INSERT INTO brain_dispatch_contracts VALUES('r','s','a','dispatched',?)",(args_hash({"account_id":"school"}),))
        res=self.resolution("What did you find?")
        res.evidence=[dict(id="a",role="user",stream_id="session:s",sequence_no=1,content="Review my emails")]
        self.assertEqual(routing.prior_mail(db,res,res.original)["args"]["account_id"],"school")
        res.evidence.append(dict(id="b",role="user",stream_id="session:s",sequence_no=2,content="Explain a theorem"))
        self.assertEqual(routing.prior_mail(db,res,res.original),{})
        res.classification={"referents":["a"]}
        res.referents=[dict(type="experience",id="a")]
        self.assertEqual(routing.prior_mail(db,res,res.original)["receipt_id"],"r")
        res.session_id="other"
        self.assertEqual(routing.prior_mail(db,res,res.original),{})
        res.session_id="s"
        db.execute("INSERT INTO action_receipts VALUES('r2','s','mail_search','succeeded','verified','{\"account_id\":\"personal\"}','2026-12-02')")
        db.execute("INSERT INTO brain_dispatch_contracts VALUES('r2','s','a','dispatched',?)",(args_hash({"account_id":"personal"}),))
        self.assertEqual(routing.prior_mail(db,res,res.original),{})
        self.assertIn("multiple prior mail search scopes",res.unresolved_references)
        db.execute("DELETE FROM brain_dispatch_contracts WHERE receipt_id='r2'")
        db.execute("UPDATE brain_dispatch_contracts SET args_hash='tampered'")
        res.unresolved_references=[]
        self.assertEqual(routing.prior_mail(db,res,res.original),{})
        self.assertIn("prior mail scope cannot be verified against dispatch",res.unresolved_references)


    def test_artifact_selection_uses_exact_current_identity(self):
        res=self.resolution("Change the other file")
        res.recent_assistants=[dict(id="b",stream_id="session:s",sandbox_file="b.md",content="B"),
                               dict(id="a",stream_id="session:s",sandbox_file="a.md",content="A")]
        self.assertEqual(routing.workspace_target(res,res.original,["a.md","b.md"]),(False,None))
        self.assertTrue(res.unresolved_references)
        res=self.resolution("Change a.md")
        self.assertEqual(routing.workspace_target(res,res.original,["a.md","b.md"]),(True,"a.md"))
        route=routing.decide(res,res.original)
        self.assertEqual(route.artifact_name,"a.md")
        self.assertTrue(routing.validate_target(route,"sandbox_write",{"path":"a.md"})[0])
        self.assertFalse(routing.validate_target(route,"sandbox_write",{"path":"b.md"})[0])
        res=self.resolution("Change the file",classification={"referents":["a"]})
        res.recent_assistants=[dict(id="b",stream_id="session:s",sandbox_file="b.md",content="B"),
                               dict(id="a",stream_id="session:s",sandbox_file="a.md",content="A")]
        res.referents=[dict(type="experience",id="a")]
        self.assertEqual(routing.workspace_target(res,res.original,["a.md","b.md"]),(True,"a.md"))
        self.assertEqual(res.artifact_event,"a")
