import sqlite3
import unittest
from poda_app.brain import experiences,graph,objectives
import test_brain_context_unit as fixtures
from datetime import datetime, timezone

class GoalTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.ContextTests()
        self.fixture.setUp()
        self.db=self.fixture.db
        self.db.execute("PRAGMA foreign_keys=ON")
        objectives.install(self.db)

    def tearDown(self):
        self.fixture.tearDown()

    def goal(self,identifier="g",session="s"):
        self.fixture.msg(identifier,"Mix a track in the local app",session=session)
        return objectives.begin(self.db,identifier,session)

    def test_interruption_and_resume(self):
        self.goal()
        self.fixture.msg("q","What is the capital of France?")
        self.fixture.msg("a","Paris",role="assistant")
        hint=objectives.resume_candidate(self.db,"s","Finish what you were doing before I asked that question.")
        self.assertEqual(hint["objective_id"],"g")
        self.assertEqual(hint["goal"],"Mix a track in the local app")
        self.assertEqual(len(objectives.list_goals(self.db,"s")),1)
        self.assertIsNone(objectives.resume_candidate(self.db,"s","What is our objective?"))

    def test_multiple_and_cancellation(self):
        self.goal()
        self.goal("g2")
        query="Finish what we were working on yesterday."
        self.assertIn("block",objectives.resume_candidate(self.db,"s",query,datetime(2026,12,7,12,tzinfo=timezone.utc)))
        self.assertEqual(objectives.transition(self.db,"g2",1,"cancelled"),2)
        self.assertEqual(objectives.resume_candidate(self.db,"s",query,datetime(2026,12,7,12,tzinfo=timezone.utc))["objective_id"],"g")
        with self.assertRaises(ValueError):objectives.transition(self.db,"g2",1,"active")
        with self.assertRaises(ValueError):objectives.transition(self.db,"g2",2,"active")

    def test_unknown_execution_prevents_replay(self):
        self.goal()
        self.db.execute("INSERT INTO action_receipts VALUES(?,?,?,?,?,?)",("r","s","native","running",None,"2026-12-06T16:00:00+00:00"))
        objectives.link(self.db,"g","receipt","r")
        self.assertIn("block",objectives.resume_candidate(self.db,"s","Finish what we were working on earlier."))
        self.assertEqual(objectives.list_goals(self.db,"s")[0]["state"],"active")

    def test_explicit_resume_reactivates_paused_goal_only_when_safe(self):
        self.goal()
        objectives.transition(self.db,"g",1,"paused")
        self.assertEqual(objectives.resume_candidate(self.db,"s","Resume objective g")["objective_id"],"g")
        self.assertEqual(objectives.list_goals(self.db,"s")[0]["state"],"active")
        objectives.transition(self.db,"g",3,"paused")
        self.db.execute("INSERT INTO action_receipts VALUES(?,?,?,?,?,?)",("r","s","native","running",None,"2026-12-06T16:00:00+00:00"))
        self.assertIn("block",objectives.resume_candidate(self.db,"s","Resume objective g"))
        self.assertEqual(objectives.list_goals(self.db,"s")[0]["state"],"paused")

    def test_scope_and_forgetting(self):
        self.goal()
        self.fixture.msg("other","not relevant",session="other")
        objectives.attach(self.db,"g","other")
        self.assertEqual(self.db.execute("SELECT count(*) FROM brain_objective_events").fetchone()[0],1)
        experiences.forget(self.db,"g")
        self.assertEqual(objectives.list_goals(self.db,"s"),[])

if __name__=="__main__":
    unittest.main()
