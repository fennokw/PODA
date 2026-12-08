import unittest
from datetime import datetime,timezone
from test_brain_context_unit import ContextTests
from poda_app.brain import context,graph

class ContextBudgetTests(unittest.TestCase):
    def test_source_dedup_and_budget(self):
        f=ContextTests();f.setUp();self.addCleanup(f.tearDown)
        f.msg("source","Distinct source history")
        r=context.resolve_db(f.db,"source","source","s")
        recalled={"results":[{"id":"m","source_message_id":"source","summary":"DUPLICATE","factors":{}}]}
        prompt=r.prompt(max_chars=600,recalled=recalled)
        self.assertIn("Distinct source history",prompt)
        self.assertNotIn("DUPLICATE",prompt)
        self.assertLessEqual(len(prompt),600)
        self.assertGreater(r.trace()["prompt_budget"]["entries_included"],0)
    def test_temporal_range_and_relative_week(self):
        now=datetime(2026,12,8,12,tzinfo=timezone.utc)
        self.assertEqual(graph.temporal_scope("from 2026-11-01 to 2026-11-03",now),["2026-11-01T00:00:00+00:00","2026-11-04T00:00:00+00:00"])
        self.assertEqual(graph.temporal_scope("two weeks ago",now),["2026-11-23T00:00:00+00:00","2026-11-30T00:00:00+00:00"])
    def test_relative_event(self):
        f=ContextTests();f.setUp();self.addCleanup(f.tearDown)
        f.msg("a","We were editing music",at="2026-12-06T14:00:00+00:00")
        f.msg("b","Explain physics",at="2026-12-06T15:00:00+00:00")
        r=context.resolve_db(f.db,"What did we do before I asked about physics?","What did we do before I asked about physics?","s")
        self.assertIn("a",r.trace()["event_ids"])
        self.assertNotIn("b",r.trace()["event_ids"])
