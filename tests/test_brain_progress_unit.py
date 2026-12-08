import unittest
from test_brain_context_unit import ContextTests
from poda_app.brain import objectives,progress

class ProgressTests(unittest.TestCase):
    def test_dispatch_not_goal_completion(self):
        f=ContextTests();f.setUp();db=f.db
        try:
            objectives.install(db);progress.install(db)
            f.msg("g","Play a song")
            objectives.begin(db,"g","s")
            db.execute("INSERT INTO agent_proposals VALUES(?,?,?,?,?,?)",("p","s","executed","2026-12-06",'{"steps":[{"tool":"desktop_native_point"}]}','["r"]'))
            db.execute("INSERT INTO action_receipts VALUES(?,?,?,?,?,?)",("r","s","desktop_native_point","succeeded","input sent","2026-12-06"))
            objectives.link(db,"g","proposal","p")
            self.assertEqual(progress.details(db,"g")["steps"][0]["state"],"observed")
            self.assertEqual(objectives.list_goals(db)[0]["state"],"active")
            self.assertFalse(progress.verified_goal(db,"g","virtualdj_playhead","r"))
            db.execute("INSERT INTO action_receipts VALUES(?,?,?,?,?,?)",("v","s","desktop_native_virtualdj_verify","succeeded","playhead advanced","2026-12-06"))
            objectives.link(db,"g","receipt","v")
            self.assertTrue(progress.verified_goal(db,"g","virtualdj_playhead","v"))
            self.assertFalse(objectives.list_goals(db,active_only=True))
        finally:f.tearDown()
