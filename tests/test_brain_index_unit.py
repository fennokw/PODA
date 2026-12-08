import sqlite3,unittest,json
from poda_app.brain import vector_index

class VectorIndexTests(unittest.TestCase):
    def test_old_vector_and_deletion(self):
        db=sqlite3.connect(":memory:")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("CREATE TABLE schema_migrations(version TEXT PRIMARY KEY,applied_at TEXT)")
        db.execute("CREATE TABLE brain_events(id TEXT PRIMARY KEY,state TEXT,stream_id TEXT)")
        db.execute("CREATE TABLE brain_event_vectors(event_id TEXT PRIMARY KEY,model TEXT,vector_json TEXT)")
        vector_index.install(db)
        v=[1.,-.5,.2,.3]
        db.execute("INSERT INTO brain_events VALUES('old','live','session:s')")
        db.execute("INSERT INTO brain_event_vectors VALUES('old','m',?)",(json.dumps(v),))
        self.assertEqual(vector_index.backfill(db),1)
        self.assertIn("old",vector_index.candidates(db,"m",v,"s",False))
        self.assertNotIn("old",vector_index.candidates(db,"m",v,"other",False))
        db.execute("DELETE FROM brain_event_vectors WHERE event_id='old'")
        self.assertEqual(db.execute("SELECT COUNT(*) FROM brain_vector_buckets").fetchone()[0],0)
        db.close()
