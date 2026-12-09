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

class FrozenPrefixTests(unittest.TestCase):
    def test_exact_forward_gradient_and_frozen_teacher(self):
        try:
            import torch
        except ImportError:
            self.skipTest("Optional numerical training dependency not installed")
        from types import SimpleNamespace
        torch.manual_seed(11)
        class Layer(torch.nn.Module):
            def __init__(self):
                super().__init__();self.linear=torch.nn.Linear(4,4)
            def forward(self,hidden_states,position_embeddings=None,**kwargs):
                return hidden_states+self.linear(hidden_states)+position_embeddings[0]
        class Model(torch.nn.Module):
            def __init__(self):
                super().__init__()
                self.model=torch.nn.Module()
                self.model.layers=torch.nn.ModuleList([Layer(),Layer(),Layer()])
                self.model.norm=torch.nn.LayerNorm(4)
                self.emb=torch.nn.Embedding(12,4);self.lm_head=torch.nn.Linear(4,12)
            def forward(self,input_ids,use_cache=False):
                x=self.emb(input_ids)
                pos=(torch.ones_like(x)*.01,)
                for layer in self.model.layers:x=layer(x,position_embeddings=pos,use_cache=use_cache)
                return SimpleNamespace(logits=self.lm_head(self.model.norm(x)))
        model=Model().eval().requires_grad_(False)
        x=torch.tensor([[1,2,3,4,5]]);labels=x.clone();labels[:,:3]=-100
        cache=training_worker.FrozenPrefix(model,1,"cpu")
        prepared,base=cache.prepare(x)
        teacher=training_worker.teacher_log_probs(base,3)
        self.assertIsNotNone(prepared);self.assertEqual(cache.verified,1)
        model.model.layers[1].linear.weight.requires_grad_(True)
        with torch.no_grad():model.model.layers[1].linear.weight.add_(.025)
        def objective(logits):
            return training_worker.shifted_loss(logits,labels,3)+.15*training_worker.preservation_loss(logits,teacher,3)
        complete=objective(model(input_ids=x).logits)
        complete.backward()
        expected=model.model.layers[1].linear.weight.grad.clone()
        model.zero_grad()
        replay=objective(cache.logits(x,prepared))
        replay.backward()
        torch.testing.assert_close(complete,replay)
        torch.testing.assert_close(expected,model.model.layers[1].linear.weight.grad)
        self.assertIsNone(model.model.layers[0].linear.weight.grad)
        self.assertGreater(cache.hits,0)
        tiny=training_worker.FrozenPrefix(model,1,"cpu",budget=1)
        prepared,base=tiny.prepare(x)
        self.assertIsNone(prepared)
        torch.testing.assert_close(tiny.logits(x,prepared),base)
        from unittest.mock import patch
        mismatch=training_worker.FrozenPrefix(model,1,"cpu")
        with patch.object(mismatch,"forward",side_effect=lambda data:model(input_ids=x).logits.detach()+1):
            rejected,reference=mismatch.prepare(x)
        self.assertIsNone(rejected)
        self.assertEqual(mismatch.rejected,1)
        self.assertEqual(mismatch.verified,0)
        torch.testing.assert_close(mismatch.logits(x,rejected),reference)

if __name__=="__main__":unittest.main()
