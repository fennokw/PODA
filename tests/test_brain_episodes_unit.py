import unittest
from test_brain_context_unit import ContextTests
from poda_app.brain import objectives,lineage

class EpisodeTests(unittest.TestCase):
    def test_objective_boundary_preserves_order(self):
        f=ContextTests();f.setUp();self.addCleanup(f.tearDown)
        objectives.install(f.db)
        f.msg("a","Open the music application")
        objectives.begin(f.db,"a","s")
        f.msg("b","Music application opened",role="assistant")
        objectives.attach(f.db,"a","b")
        f.msg("c","Work on the physics problem")
        objectives.begin(f.db,"c","s")
        ep=lineage.episodes(f.db,"s")
        self.assertEqual(ep[0]["boundary_reason"],"objective_transition")
        self.assertEqual(ep[0]["event_ids"],["c"])
        self.assertEqual(ep[1]["event_ids"],["a","b"])
        self.assertEqual(f.db.execute("SELECT previous_event_id FROM brain_events WHERE id='c'").fetchone()[0],"b")
