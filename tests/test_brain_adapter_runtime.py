"""Runtime dependency tests; run in the installed integration suite."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import MagicMock,patch

class AdapterRuntimeTests(unittest.TestCase):
    def test_actual_server_state_must_confirm_absence_and_exact_path(self):
        from poda_app.runtime import inference
        import hashlib
        with TemporaryDirectory() as directory:
            artifact_sha=hashlib.sha256(b"fixture adapter").hexdigest()
            worker=SimpleNamespace(brain_adapter_id=None,brain_adapter_sha256=None,url="http://127.0.0.1:1",headers={},temporary=SimpleNamespace(name=directory))
            response=MagicMock(is_success=True);response.json.return_value=[]
            with patch.object(inference.httpx,"Client") as client:
                client.return_value.__enter__.return_value.get.return_value=response
                self.assertTrue(inference.verify_adapter_state(worker))
                response.json.return_value=[{"path":"unexpected","scale":1}]
                with self.assertRaises(inference.InferenceError):inference.verify_adapter_state(worker)
                worker.brain_adapter_id="adapter";worker.brain_adapter_sha256=artifact_sha
                record={"id":"adapter","adapter_sha256":artifact_sha}
                response.json.return_value=[{"path":str(Path(directory)/"adapter.gguf"),"scale":1}]
                self.assertTrue(inference.verify_adapter_state(worker,record))
                response.json.return_value=[{"path":"/different/adapter.gguf","scale":1}]
                with self.assertRaises(inference.InferenceError):inference.verify_adapter_state(worker,record)

    def test_worker_reuse_is_bound_to_exact_adapter_and_stale_state_is_closed(self):
        from poda_app.runtime import inference
        from poda_app.brain import neural
        slot=inference.Slot()
        model={"id":"model","role":"general","path":Path("/fixture/model.gguf")}
        first={"id":"first","base_sha256":"base-a","adapter_sha256":"adapter-a"}
        second={"id":"second","base_sha256":"base-a","adapter_sha256":"adapter-b"}
        workers=[]
        def spawn(binary,item,context,signature,spec,prefs,stop):
            record=item.get("_brain_adapter") or {}
            worker=MagicMock(context=context,signature=signature,brain_adapter_id=record.get("id"),brain_adapter_sha256=record.get("adapter_sha256"))
            worker.process.poll.return_value=None
            workers.append(worker)
            return worker
        with patch.object(inference.model_catalog,"installed",return_value=model),patch.object(inference,"settings",return_value=dict(inference._DEFAULTS)),patch.object(inference.llama_install,"executable",return_value=Path("/fixture/llama-server")),patch.object(slot,"_spawn",side_effect=spawn),patch.object(neural,"load",side_effect=[first,first,second,ValueError("Adapter no longer deployed")]):
            a=slot._ready("model",4096,None,adapter="first")
            self.assertIs(slot._ready("model",4096,None,adapter="first"),a)
            self.assertEqual(len(workers),1)
            b=slot._ready("model",4096,None,adapter="second")
            a.close.assert_called_once()
            self.assertIsNot(a,b)
            with self.assertRaises(inference.InferenceError):slot._ready("model",4096,None,adapter="second")
            b.close.assert_called_once()
            self.assertIsNone(slot.worker)
            plain=slot._ready("model",4096,None)
            self.assertIsNone(plain.brain_adapter_id)
            self.assertEqual(len(workers),3)

    def test_shared_review_rule_and_decoding_configuration(self):
        from poda_app.runtime import inference,response_policy
        from poda_app.chat import prompt
        self.assertEqual(prompt.OUTPUT_FORMAT_RULE,response_policy.RULE)
        original="Return the fictional station's label."
        messages=response_policy.review_messages(original)
        self.assertEqual(messages[1],{"role":"user","content":original})
        self.assertIn(response_policy.RULE,messages[0]["content"])
        opts={"temperature":0,"num_predict":256,"seed":42,"cache_prompt":False}
        baseline=inference._payload(messages,"fixture",opts,None,False,None,False)
        stream=inference._payload(messages,"fixture",opts,None,False,None,True)
        self.assertEqual(baseline["messages"],stream["messages"])
        self.assertEqual(baseline["seed"],stream["seed"])
        self.assertFalse(baseline["cache_prompt"])
        self.assertNotIn("tools",baseline)

if __name__=="__main__":unittest.main()
