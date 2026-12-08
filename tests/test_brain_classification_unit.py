import unittest
import json
from poda_app.brain import classifier,context,operations,experiences
import test_brain_context_unit as fixtures

class ClassifierTests(unittest.TestCase):
    def test_validation_and_evidence_only(self):
        allowed={"a","b"}
        ok={"intent":"resume","operation":"mutate","referents":["b"],"unresolved":False}
        self.assertEqual(classifier.validate(json.dumps(ok),allowed),ok)
        for bad in ({**ok,"referents":["invented"]},{**ok,"command":"open app"},{**ok,"unresolved":"false"}):
            with self.assertRaises(ValueError):classifier.validate(json.dumps(bad),allowed)

    def test_receipt_chronology_without_historical_invention(self):
        f=fixtures.ContextTests();f.setUp();db=f.db
        try:
            db.execute("ALTER TABLE action_receipts ADD COLUMN finished_at TEXT")
            db.execute("INSERT INTO action_receipts VALUES(?,?,?,?,?,?,?)",("old","s","test","succeeded","ok","2026-12-05","2026-12-05"))
            operations.install(db)
            f.msg("a","Do the task")
            db.execute("INSERT INTO action_receipts VALUES(?,?,?,?,?,?,?)",("new","s","test","running",None,"2026-12-06",None))
            db.execute("UPDATE action_receipts SET outcome='succeeded',finished_at='2026-12-06' WHERE id='new'")
            f.msg("b","Done",role="assistant")
            history=experiences.stream(db,"s")
            self.assertEqual([r["role"] for r in history],["user","tool_request","tool_result","assistant"])
            self.assertEqual(history[2]["previous_event_id"],history[1]["id"])
            self.assertFalse(db.execute("SELECT 1 FROM brain_operation_sources WHERE receipt_id='old'").fetchone())
            db.execute("DELETE FROM action_receipts WHERE id='new'")
            self.assertEqual(experiences.stream(db,"s")[2]["state"],"deleted")
        finally:f.tearDown()
if __name__=="__main__":unittest.main()
