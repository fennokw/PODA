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

class DeviceSelectionTests(unittest.TestCase):
    def test_working_set_budget_and_explicit_device(self):
        choose=training_worker.choose_device
        self.assertEqual(choose("auto",True,5*1024**3,6*1024**3),("cpu","mps_working_set_budget"))
        self.assertEqual(choose("auto",True,12*1024**3,6*1024**3),("mps","within_working_set_budget"))
        self.assertEqual(choose("auto",False,0,6*1024**3),("cpu","mps_unavailable"))
        self.assertEqual(choose("cpu",True,12*1024**3,6*1024**3),("cpu","explicit_cpu"))
        for args in [("mps",False,0,1),("mps",True,1,6*1024**3),("invalid",True,12*1024**3,1)]:
            with self.assertRaises(ValueError):choose(*args)

class TrainingContextTests(unittest.TestCase):
    def test_template_has_shared_system_policy_and_masks_prefix(self):
        from poda_app.runtime import response_policy
        from unittest.mock import Mock
        tokenizer=Mock(chat_template="fixture")
        tokenizer.apply_chat_template.side_effect=[[1,2,3],[1,2,3,4,5]]
        system=response_policy.review_messages("")[0]["content"]
        prefix,full=training_worker.training_tokens(tokenizer,"qwen3",system,"question","answer")
        self.assertEqual(full[:len(prefix)],prefix)
        calls=tokenizer.apply_chat_template.call_args_list
        self.assertEqual(calls[0].args[0],response_policy.review_messages("question"))
        self.assertEqual(calls[1].args[0][-1],{"role":"assistant","content":"answer"})
        self.assertFalse(calls[0].kwargs["enable_thinking"])
        self.assertTrue(calls[0].kwargs["add_generation_prompt"])
        tokenizer.apply_chat_template.side_effect=[[1,2],[1,3,4]]
        with self.assertRaises(ValueError):training_worker.training_tokens(tokenizer,"qwen3",system,"question","answer")

    def test_prediction_positions_preserve_all_supervised_targets(self):
        prompt,target=training_worker.prediction_positions(100,105)
        self.assertEqual(len(prompt),12)
        self.assertEqual((prompt[0],prompt[-1]),(0,98))
        self.assertEqual(target,[99,100,101,102,103])
        self.assertEqual(len(set(prompt+target)),len(prompt+target))
        self.assertEqual(training_worker.prediction_positions(3,5),([0,1],[2,3]))

class SequentialInitializationTests(unittest.TestCase):
    def test_source_replay_includes_each_example_and_is_deterministic(self):
        examples = [{"source_index": i} for i in (0, 0, 0, 1, 1, 2)]
        order = training_worker.replay_order(examples, 42)
        self.assertEqual(sorted(order), list(range(len(examples))))
        self.assertEqual([examples[i]["source_index"] for i in order[:3]], [0, 1, 2])
        self.assertEqual(order, training_worker.replay_order(examples, 42))

    def test_exported_factors_restore_exactly_and_reject_tampering(self):
        try:
            import torch
        except ImportError:
            self.skipTest("Optional numerical training dependency not installed")
        from types import SimpleNamespace
        import hashlib
        adapter = SimpleNamespace(a=torch.randn(2, 3), b=torch.randn(4, 2))
        name = "blk.1.attn_output.weight"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "candidate.gguf"
            training_worker.export_gguf(output, [(name, adapter)], 2)
            raw = output.read_bytes()
            parent = training.prepare_parent(
                {"artifact": raw, "adapter_sha256": hashlib.sha256(raw).hexdigest()}, root,
                [{"tensor": name, "dimensions": [3, 4]}], 2)
            restored = SimpleNamespace(a=torch.zeros_like(adapter.a), b=torch.zeros_like(adapter.b))
            training_worker.restore_parent(parent, [(name, restored)])
            self.assertTrue(torch.equal(adapter.a, restored.a))
            self.assertTrue(torch.equal(adapter.b, restored.b))
            Path(parent["path"]).write_bytes(raw[:-1])
            with self.assertRaises(ValueError):
                training_worker.restore_parent(parent, [(name, restored)])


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
        # Projection of selected positions matches exact full logits and the
        # complete supervised loss/gradient; sampling changes only prompt KL.
        model.zero_grad()
        prompt,target=training_worker.prediction_positions(3,5)
        index=torch.tensor(prompt+target)
        compact=cache.logits(x,prepared,index)
        torch.testing.assert_close(compact,model(input_ids=x).logits.index_select(1,index))
        compact_loss=training_worker.selected_loss(compact[:,len(prompt):],labels,3)+.15*training_worker.selected_preservation(compact[:,:len(prompt)],teacher)
        compact_loss.backward()
        torch.testing.assert_close(complete,compact_loss)
        torch.testing.assert_close(expected,model.model.layers[1].linear.weight.grad)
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
        self.assertEqual(mismatch.release_frozen({1:(None,None)}),0)

    def test_release_preserves_tied_head_and_gradients(self):
        try:
            import torch
        except ImportError:
            self.skipTest("Optional numerical training dependency not installed")
        from types import SimpleNamespace
        import weakref
        class Layer(torch.nn.Module):
            def __init__(self):
                super().__init__();self.linear=torch.nn.Linear(4,4)
            def forward(self,hidden_states,**kwargs):return hidden_states+self.linear(hidden_states)
        class Model(torch.nn.Module):
            def __init__(self):
                super().__init__();self.model=torch.nn.Module()
                self.model.layers=torch.nn.ModuleList([Layer(),Layer(),Layer()])
                self.model.norm=torch.nn.LayerNorm(4)
                self.model.embed_tokens=torch.nn.Embedding(12,4)
                self.lm_head=torch.nn.Linear(4,12,bias=False)
                self.lm_head.weight=self.model.embed_tokens.weight
            def forward(self,input_ids,use_cache=False):
                h=self.model.embed_tokens(input_ids)
                for layer in self.model.layers:h=layer(h,use_cache=use_cache)
                return SimpleNamespace(logits=self.lm_head(self.model.norm(h)))
        model=Model().eval().requires_grad_(False)
        x=torch.tensor([[1,2,3,4]]);y=x.clone();y[:,:2]=-100
        suffix=training_worker.FrozenPrefix(model,2,"cpu")
        cached,_=suffix.prepare(x)
        self.assertEqual(suffix.release_frozen({1:(cached,None),2:(None,None)}),0)
        old=weakref.ref(model.model.layers[0].linear.weight)
        head=model.lm_head.weight
        factor=model.model.layers[2].linear.weight;factor.requires_grad_(True)
        before=training_worker.shifted_loss(suffix.logits(x,cached),y,2)
        before.backward();grad=factor.grad.clone();factor.grad=None
        self.assertGreater(suffix.release_frozen({1:(cached,None)}),0)
        self.assertIsNone(old());self.assertIs(model.lm_head.weight,head)
        after=training_worker.shifted_loss(suffix.logits(x,cached),y,2)
        after.backward()
        torch.testing.assert_close(before,after);torch.testing.assert_close(grad,factor.grad)
        with self.assertRaises(RuntimeError):suffix.logits(x,None)

if __name__=="__main__":unittest.main()
