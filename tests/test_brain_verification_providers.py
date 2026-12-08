import unittest
from poda_app.brain.verification import compare_typed

class VerificationProviderTests(unittest.TestCase):
    def test_calendar_binding_and_timezone(self):
        args=dict(provider="local",data_source_id="local",page_id="abc")
        expected=dict(title="Meeting",start="2026-01-02T12:00:00Z",end=None,archived=False)
        payload={**args,**expected,"start":"2026-01-02T07:00:00-05:00"}
        self.assertTrue(compare_typed("notion_calendar_read","event",expected,args,payload))
        self.assertFalse(compare_typed("notion_calendar_read","event",expected,args,{**payload,"data_source_id":"other"}))
    def test_github_revision(self):
        args=dict(repo="a/b",path="a.txt",ref="a"*40)
        self.assertTrue(compare_typed("github_read_file","blob","b"*40,args,{**args,"blob":"b"*40}))
        self.assertFalse(compare_typed("github_read_file","blob","b"*40,args,{**args,"blob":"b"*40,"ref":"c"*40}))
    def test_project_identity(self):
        expected=dict(id="task",status="done",progress=100)
        self.assertFalse(compare_typed("project_manager_detail","task",expected,{"project_id":"p"},{"project":{"id":"other"},"tasks":[expected]}))
    def test_schedule_and_message(self):
        import hashlib
        schedule=dict(id="a",enabled=True,timezone="UTC",times=["09:00"])
        self.assertTrue(compare_typed("daily_updates_list","schedule",schedule,{},{"schedules":[schedule]}))
        args=dict(provider="apple",conversation_id="a")
        msg=dict(id="m",text="hello")
        expected=dict(id="m",sha256=hashlib.sha256(b"hello").hexdigest())
        self.assertTrue(compare_typed("messages_read","message",expected,args,{**args,"untrusted_messages":[msg]}))
        self.assertFalse(compare_typed("messages_read","message",expected,args,{**args,"untrusted_messages":[msg,msg]}))

    def test_terminal_descriptors_reject_unknown_criteria(self):
        from poda_app.agent.verification_capabilities import terminal_tool
        self.assertEqual(terminal_tool("app_window_detected"),"desktop_native_windows")
        self.assertIsNone(terminal_tool("model_says_done"))
        self.assertIsNone(terminal_tool({"tool":"desktop_native_windows"}))
