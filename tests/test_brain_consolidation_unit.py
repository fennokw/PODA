import unittest
from test_brain_context_unit import ContextTests
from poda_app.brain import objectives,progress,learning,consolidation

class ConsolidationTests(unittest.TestCase):
    def test_verified_workflow_requires_review_and_source_retirement(self):
        fixture=ContextTests();fixture.setUp()
        self.addCleanup(fixture.tearDown)
        db=fixture.db
        db.commit()
        db.execute("PRAGMA foreign_keys=ON")
        objectives.install(db);progress.install(db);learning.install(db);consolidation.install(db)
        fixture.msg("g","Play a selected song")
        objectives.begin(db,"g","s")
        db.execute("INSERT INTO action_receipts VALUES(?,?,?,?,?,?)",("r","s","desktop_native_virtualdj_verify","succeeded","playhead advanced","2026-12-06"))
        objectives.link(db,"g","receipt","r")
        self.assertEqual(consolidation.collect(db),0)
        self.assertTrue(progress.verified_goal(db,"g","virtualdj_playhead","r"))
        self.assertEqual(consolidation.collect(db),1)
        self.assertEqual(consolidation.collect(db),0)
        self.assertEqual(learning.relevant(db,"song"),[])
        learning.review(db,"g",1,"approved")
        self.assertEqual(learning.relevant(db,"song")[0]["workflow_evidence"]["verification_receipt_id"],"r")
        db.execute("DELETE FROM action_receipts WHERE id='r'")
        self.assertEqual(db.execute("SELECT state FROM brain_procedures WHERE id='g'").fetchone()[0],"retired")
