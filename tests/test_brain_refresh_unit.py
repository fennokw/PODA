import json,unittest
from test_brain_context_unit import ContextTests
from poda_app.brain import objectives

class RefreshTests(unittest.TestCase):
    def test_cross_chat_returns_identity_not_action(self):
        f=ContextTests();f.setUp();self.addCleanup(f.tearDown)
        db=f.db;db.execute("PRAGMA foreign_keys=ON")
        objectives.install(db)
        f.msg("g","Open Music and mix a song")
        objectives.begin(db,"g","s")
        plan={"native":True,"steps":[{"tool":"desktop_native_connect","args":{"label":"Music — Tracks","bundle":"com.example.music","ticket":"OLD-TICKET","pid":42,"window":12,"mode":"edit"}}]}
        db.execute("INSERT INTO agent_proposals VALUES(?,?,?,?,?,?)",("p","s","interrupted","2026-12-06",json.dumps(plan),"[]"))
        objectives.link(db,"g","proposal","p")
        hint=objectives.resume_candidate(db,"other","Finish what we were working on earlier in the other chat.")
        self.assertTrue(hint["refresh_only"])
        self.assertEqual(hint["target_bundle"],"com.example.music")
        self.assertNotIn("OLD-TICKET",json.dumps(hint))
        self.assertNotIn("proposal_id",hint)
        self.assertEqual(objectives.list_goals(db,"other")[0]["id"],"g")
