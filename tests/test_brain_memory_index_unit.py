import sqlite3,unittest,json
from poda_app.brain import memory_index

class MemoryIndexTests(unittest.TestCase):
    def test_derived_index_invalidated_on_change_or_delete(self):
        db=sqlite3.connect(":memory:")
        db.execute("CREATE TABLE schema_migrations(version PRIMARY KEY,applied_at)")
        db.execute("CREATE TABLE memory_nodes(id PRIMARY KEY,node_type,source_message_id,response_message_id,updated_at,superseded_by,valid_until)")
        db.execute("CREATE TABLE memory_embeddings(node_id PRIMARY KEY,model,vector_json)")
        memory_index.install(db)
        db.execute("INSERT INTO memory_nodes VALUES('n','memory',NULL,NULL,'2026',NULL,NULL)")
        v=[1.,0.,0.]
        db.execute("INSERT INTO memory_embeddings VALUES('n','m',?)",(json.dumps(v),))
        self.assertEqual(memory_index.backfill(db),1)
        self.assertIn("n",memory_index.candidates(db,"m",v))
        db.execute("UPDATE memory_embeddings SET vector_json='[0,1,0]' WHERE node_id='n'")
        self.assertNotIn("n",memory_index.candidates(db,"m",v))
        memory_index.backfill(db)
        db.execute("DELETE FROM memory_nodes WHERE id='n'")
        self.assertEqual(db.execute("SELECT count(*) FROM brain_memory_buckets").fetchone()[0],0)
