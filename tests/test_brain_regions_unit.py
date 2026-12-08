import unittest
import test_brain_context_unit as fixtures
from poda_app.brain import regions,cognition,experiences

class RegionTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.ContextTests()
        self.fixture.setUp()
        self.db=self.fixture.db
        self.db.execute("PRAGMA foreign_keys=ON")
        regions.install(self.db)
    def tearDown(self):self.fixture.tearDown()
    def test_cross_stream_overlap_and_forget(self):
        self.fixture.msg("a","music production",session="x")
        self.fixture.msg("b","audio mixing",session="y")
        a=regions.assign(self.db,"event:a","test",[1,0,0],"music production","a")
        b=regions.assign(self.db,"event:b","test",[.99,.01,0],"audio mixing","b")
        self.assertEqual(a,b)
        self.assertTrue(any(r["dst"]=="event:b" for r in regions.neighbors(self.db,["event:a"])))
        experiences.forget(self.db,"a")
        self.assertFalse(self.db.execute("SELECT 1 FROM brain_region_members WHERE node_id='event:a'").fetchone())
    def test_source_link_seeds_graph(self):
        self.fixture.msg("a","original experience")
        self.db.execute("INSERT INTO memory_nodes VALUES(?,?,?,?,?,?)",("m","memory","Music","2026-12-06","a",None))
        self.db.execute("INSERT INTO memory_nodes VALUES(?,?,?,?,?,?)",("n","memory","Production","2026-12-06",None,None))
        self.db.execute("INSERT INTO memory_links VALUES(?,?,?,?)",("m","n","related",.9))
        scores=cognition.rank(self.db,{},{"m","n"},{"a":1})
        self.assertGreater(scores["m"],0)
        self.assertGreater(scores["n"],0)
        self.assertNotIn("n",cognition.rank(self.db,{},{"m"},{"a":1}))
if __name__=="__main__":unittest.main()
