import hashlib
import json
import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
from test_brain_context_unit import ContextTests
from poda_app.brain import learning, neural, adapter_quality
from poda_app.runtime.response_policy import VERSION

class AdapterLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.fixture=ContextTests();self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown);self.db=self.fixture.db
        self.db.commit();self.db.execute("PRAGMA foreign_keys=ON")
        learning.install(self.db);neural.install(self.db);adapter_quality.install(self.db)
        self.fixture.msg("lesson","Remember that the synthetic label is approved.")
        learning.run_batch(self.db);learning.review(self.db,"lesson",1,"approved")
        self.directory=TemporaryDirectory();self.addCleanup(self.directory.cleanup)
        self.base=Path(self.directory.name)/"base.gguf";self.base.write_bytes(b"fixture base")
        self.base_sha=neural.fingerprint(self.base);self.blob=b"fixture adapter";self.sha=hashlib.sha256(self.blob).hexdigest()
        self.db.execute("""INSERT INTO brain_adapters(id,model_id,base_sha256,adapter_sha256,architecture,procedure_id,artifact,state,created_at)
            VALUES(?,?,?,?,?,?,?,'candidate',?)""",("adapter","model",self.base_sha,self.sha,"fixture","lesson",self.blob,neural.now()))
        m=patch.object(neural,"model_item",return_value={"id":"model","path":self.base})
        m.start();self.addCleanup(m.stop)
    def qualify(self,policy=VERSION):
        self.db.execute("UPDATE brain_adapters SET state='evaluated' WHERE id='adapter'")
        self.db.execute("INSERT OR REPLACE INTO brain_adapter_quality VALUES(?,?,?,?,?,?,?,?)",
            ("adapter","communication",self.base_sha,self.sha,"suite",json.dumps({"response_policy":policy}),1,neural.now()))
    def test_approval_policy_integrity_and_reversible_deactivation(self):
        with self.assertRaises(ValueError):neural.deploy(self.db,"adapter",1,"deployed")
        self.qualify("obsolete-policy")
        with self.assertRaises(ValueError):neural.deploy(self.db,"adapter",1,"deployed")
        self.qualify()
        self.assertEqual(neural.deploy(self.db,"adapter",1,"deployed"),2)
        self.assertEqual(neural.selected(self.db,"model",[{"id":"lesson"}]),"adapter")
        self.assertIsNone(neural.selected(self.db,"model",[{"id":"lesson"}],"coding"))
        with self.assertRaises(ValueError):neural.deploy(self.db,"adapter",1,"evaluated")
        self.assertEqual(neural.deploy(self.db,"adapter",2,"evaluated"),3)
        self.assertIsNone(neural.selected(self.db,"model",[{"id":"lesson"}]))
        self.assertTrue(adapter_quality.passed(self.db,"adapter","communication"))
        self.assertEqual(neural.deploy(self.db,"adapter",3,"deployed"),4)
        self.assertEqual(neural.deploy(self.db,"adapter",4,"retired"),5)
        self.assertIsNone(neural.selected(self.db,"model",[{"id":"lesson"}]))
        with self.assertRaises(ValueError):neural.deploy(self.db,"adapter",5,"deployed")
    def test_output_policy_upgrade_quarantines_prior_deployment_once(self):
        self.qualify("obsolete-policy")
        self.db.execute("UPDATE brain_adapters SET state='deployed' WHERE id='adapter'")
        self.db.execute("DELETE FROM schema_migrations WHERE version=?",(adapter_quality.POLICY_MIGRATION,))
        adapter_quality.install(self.db)
        current=self.db.execute("SELECT state,version FROM brain_adapters WHERE id='adapter'").fetchone()
        self.assertEqual(tuple(current),("evaluated",2))
        self.assertFalse(adapter_quality.passed(self.db,"adapter","communication"))
        self.assertIsNone(neural.selected(self.db,"model",[{"id":"lesson"}]))
        adapter_quality.install(self.db)
        self.assertEqual(tuple(self.db.execute("SELECT state,version FROM brain_adapters WHERE id='adapter'").fetchone()),("evaluated",2))

    def test_tampered_artifact_and_wrong_model_rejected(self):
        self.qualify()
        self.db.execute("UPDATE brain_adapters SET artifact=? WHERE id='adapter'",(b"altered",))
        with self.assertRaises(ValueError):neural.deploy(self.db,"adapter",1,"deployed")
        self.db.execute("UPDATE brain_adapters SET artifact=? WHERE id='adapter'",(self.blob,))
        record=dict(self.db.execute("SELECT * FROM brain_adapters WHERE id='adapter'").fetchone())
        with self.assertRaises(ValueError):neural.verify_record(record,{"id":"foreign","path":self.base})
        self.base.write_bytes(b"altered base")
        with self.assertRaises(ValueError):neural.deploy(self.db,"adapter",1,"deployed")

if __name__=="__main__":unittest.main()
