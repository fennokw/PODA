import unittest
import json
import tempfile
from pathlib import Path
from poda_app.brain import training_worker
from poda_app.brain import training,learning,neural
import test_brain_context_unit as fixtures

class TrainingDatasetTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.ContextTests();self.f.setUp();self.db=self.f.db
        self.db.execute("PRAGMA foreign_keys=ON")
        learning.install(self.db);neural.install(self.db);training.install(self.db)
        self.f.msg("a","Remember to use SVG for posters.")
        learning.run_batch(self.db);learning.review(self.db,"a",1,"approved")
    def tearDown(self):self.f.tearDown()
    def test_consent_split_and_source(self):
        with self.assertRaises(ValueError):training.add_example(self.db,"a","prompt","answer","train","g",False)
        training.add_example(self.db,"a","prompt one","answer one","train","g",True)
        with self.assertRaises(ValueError):training.add_example(self.db,"a","prompt two","answer two","eval","g",True)
        training.add_example(self.db,"a","prompt two","answer two","train","g2",True)
        training.add_example(self.db,"a","eval prompt","eval target","eval","heldout",True)
        training.add_example(self.db,"a","control prompt","control target","control","control",True)
        self.assertEqual(len(training.dataset(self.db,"a")),4)
        self.db.execute("UPDATE messages SET content='Corrected lesson' WHERE id='a'")
        with self.assertRaises(ValueError):training.dataset(self.db,"a")
        self.assertFalse(self.db.execute("SELECT 1 FROM brain_training_examples WHERE procedure_id='a'").fetchone())
class TrainingDiagnosticsTests(unittest.TestCase):
    def test_only_safe_fixed_codes_are_reported(self):
        training_worker.stage("training_forward")
        try:
            code=training_worker.failure_code(RuntimeError("MPS out of memory; private /synthetic-private/example/prompt"))
            self.assertEqual(code,"training_forward:memory_budget")
            with tempfile.TemporaryDirectory() as directory:
                path=Path(directory)/"failure.json"
                path.write_text(json.dumps({"code":code}))
                self.assertEqual(training.worker_failure(path),"worker:training_forward:memory_budget")
                path.write_text(json.dumps({"code":"training_forward:private /synthetic-private/example"}))
                self.assertEqual(training.worker_failure(path),"worker:unreported_failure")
                path.unlink()
                self.assertEqual(training.worker_failure(path),"worker:unreported_failure")
        finally:
            training_worker.stage("startup")

if __name__=="__main__":unittest.main()
