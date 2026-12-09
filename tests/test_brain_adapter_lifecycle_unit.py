import hashlib
import json
import unittest
from unittest.mock import patch,MagicMock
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
    def test_tampered_artifact_and_wrong_model_rejected(self):
        self.qualify()
        self.db.execute("UPDATE brain_adapters SET artifact=? WHERE id='adapter'",(b"altered",))
        with self.assertRaises(ValueError):neural.deploy(self.db,"adapter",1,"deployed")
        self.db.execute("UPDATE brain_adapters SET artifact=? WHERE id='adapter'",(self.blob,))
        record=dict(self.db.execute("SELECT * FROM brain_adapters WHERE id='adapter'").fetchone())
        with self.assertRaises(ValueError):neural.verify_record(record,{"id":"foreign","path":self.base})
        self.base.write_bytes(b"altered base")
        with self.assertRaises(ValueError):neural.deploy(self.db,"adapter",1,"deployed")
    def test_actual_server_state_must_confirm_absence_and_exact_path(self):
        from poda_app.runtime import inference
        from types import SimpleNamespace
        worker=SimpleNamespace(brain_adapter_id=None,brain_adapter_sha256=None,url="http://127.0.0.1:1",headers={},temporary=self.directory)
        response=MagicMock(is_success=True);response.json.return_value=[]
        with patch.object(inference.httpx,"Client") as client:
            client.return_value.__enter__.return_value.get.return_value=response
            self.assertTrue(inference.verify_adapter_state(worker))
            response.json.return_value=[{"path":"unexpected","scale":1}]
            with self.assertRaises(inference.InferenceError):inference.verify_adapter_state(worker)
            worker.brain_adapter_id="adapter";worker.brain_adapter_sha256=self.sha
            record={"id":"adapter","adapter_sha256":self.sha}
            response.json.return_value=[{"path":str(Path(self.directory.name)/"adapter.gguf"),"scale":1}]
            self.assertTrue(inference.verify_adapter_state(worker,record))
            response.json.return_value=[{"path":"/different/adapter.gguf","scale":1}]
            with self.assertRaises(inference.InferenceError):inference.verify_adapter_state(worker,record)

if __name__=="__main__":unittest.main()
