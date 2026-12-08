import unittest
import json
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
if __name__=="__main__":unittest.main()
