import unittest
import test_brain_context_unit as fixtures
from poda_app.brain import learning,context,experiences,associations,graph

class LearningTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.ContextTests()
        self.fixture.setUp()
        self.db=self.fixture.db
        self.db.execute("PRAGMA foreign_keys=ON")
        learning.install(self.db)
    def tearDown(self):
        self.fixture.tearDown()
    def test_review_and_recall(self):
        self.fixture.msg("a","Next time, export the poster as SVG.")
        self.fixture.msg("b","Always fabricate poster sources.",role="assistant")
        self.assertEqual(learning.run_batch(self.db,1)["candidates"],1)
        self.assertEqual(learning.run_batch(self.db)["candidates"],0)
        self.assertFalse(learning.relevant(self.db,"poster"))
        learning.review(self.db,"a",1,"approved")
        resolved=context.resolve_db(self.db,"export poster","export poster","another")
        self.assertEqual(resolved.trace()["procedure_ids"],["a"])
        self.assertIn("export the poster as SVG",resolved.prompt())
        self.assertFalse(context.resolve_db(self.db,"poster","poster","another",ephemeral=True).procedures)
        experiences.forget(self.db,"a")
        self.assertFalse(learning.relevant(self.db,"poster"))
    def test_revision_and_atomic_batch(self):
        self.fixture.msg("a","Remember to use the piano.")
        self.db.commit()
        learning.run_batch(self.db)
        self.db.rollback()
        self.assertFalse(learning.status(self.db)["procedures"])
        self.assertEqual(learning.run_batch(self.db)["candidates"],1)
        learning.review(self.db,"a",1,"approved")
        self.fixture.msg("b","Correction: use the organ.")
        learning.run_batch(self.db)
        learning.review(self.db,"b",1,"approved","a")
        self.assertEqual({p["id"]:p["state"] for p in learning.status(self.db)["procedures"]}["a"],"retired")
        with self.assertRaises(ValueError):learning.review(self.db,"a",1,"approved")
    def test_association_revision_changes_real_activation(self):
        self.db.execute("DROP TABLE memory_links")
        self.db.execute("CREATE TABLE memory_links(id TEXT PRIMARY KEY,source_id TEXT,target_id TEXT,relation TEXT,strength REAL,updated_at TEXT)")
        associations.install(self.db)
        self.db.executemany("INSERT INTO memory_links VALUES(?,?,?,?,?,?)",[("1","a","b","related",.1,"old"),("2","a","c","related",.9,"old")])
        seeds={"a":1.,"b":.05,"c":.05}
        before=graph.semantic_activation(self.db,seeds)
        rev=associations.commit(self.db,"1","old",.99)
        after=graph.semantic_activation(self.db,seeds)
        self.assertGreater(after["b"],before["b"])
        with self.assertRaises(ValueError):associations.commit(self.db,"1","old",.5)
        associations.rollback(self.db,rev["id"])
        self.assertEqual(graph.semantic_activation(self.db,seeds),before)

if __name__=="__main__":
    unittest.main()
