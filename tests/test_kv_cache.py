"""Policy and worker lifecycle tests; no model binary or personal data needed."""
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import MagicMock, patch

from poda_app.runtime import inference, kv_cache


class CachePolicyTests(unittest.TestCase):
    def setUp(self):
        self.settings = {**inference._DEFAULTS, "backend": "vulkan"}
        self.item = {"id": "qwen3-8b-q4_k_m", "role": "general",
                     "repository": "Qwen/Qwen3-8B-GGUF", "path": Path("/fixture/model.gguf")}

    def test_known_model_q8_and_fp16_fallback(self):
        primary, fallback = kv_cache.candidates(self.settings, self.item)
        self.assertEqual((primary["cache_k"], primary["cache_v"], primary["flash_attention"]),
                         ("q8_0", "q8_0", "on"))
        self.assertEqual((fallback["cache_k"], fallback["cache_v"], fallback["flash_attention"]),
                         ("f16", "f16", "auto"))
        self.assertEqual(self.settings["cache_k"], "auto")

    def test_unknown_vision_embedding_and_flash_off(self):
        for item, settings, embedding in [
            ({**self.item, "repository": "unknown"}, self.settings, False),
            ({**self.item, "vision": True}, self.settings, False),
            (self.item, self.settings, True),
            (self.item, {**self.settings, "flash_attention": "off"}, False),
            (self.item, {**self.settings, "backend": "cpu"}, False),
            (self.item, {**self.settings, "gpu_layers": 0}, False),
        ]:
            with self.subTest(item=item, settings=settings, embedding=embedding):
                [policy] = kv_cache.candidates(settings, item, embedding=embedding)
                self.assertEqual((policy["cache_k"], policy["cache_v"]), ("f16", "f16"))

    def test_platform_acceleration_policy(self):
        self.assertTrue(kv_cache._accelerated(self.settings))
        auto = {**self.settings, "backend": "auto"}
        with patch.object(kv_cache.sys, "platform", "darwin"), patch.object(kv_cache.platform, "machine", return_value="arm64"):
            self.assertTrue(kv_cache._accelerated(auto))
        with patch.object(kv_cache.sys, "platform", "linux"):
            self.assertFalse(kv_cache._accelerated(auto))

    def test_manual_precision_never_changed(self):
        manual = {**self.settings, "cache_k": "q4_0", "cache_v": "q5_1"}
        self.assertEqual(kv_cache.candidates(manual, self.item), [manual])
        mixed = {**self.settings, "cache_v": "q5_1"}
        p, f = kv_cache.candidates(mixed, self.item)
        self.assertEqual(p["cache_v"], f["cache_v"])
        self.assertEqual(f["cache_k"], "f16")
        self.assertEqual(f["flash_attention"], "on")

    def test_fallback_is_resident_and_reused(self):
        slot = inference.Slot()
        attempts = []
        def spawn(binary, item, context, signature, spec, prefs, stop):
            attempts.append((prefs["cache_k"], prefs["cache_v"], spec))
            if prefs["cache_k"] == "q8_0":
                raise inference.InferenceError("unsupported kernel")
            worker = MagicMock(context=context, signature=signature)
            worker.process.poll.return_value = None
            return worker
        with patch.object(inference, "settings", return_value=self.settings), \
             patch.object(inference.model_catalog, "installed", return_value=self.item), \
             patch.object(inference.llama_install, "executable", return_value=Path("/fixture/server")), \
             patch.object(slot, "_spawn", side_effect=spawn):
            worker = slot._ready(self.item["id"], 8192, None)
            self.assertEqual(worker.cache["cache_k"], "f16")
            self.assertTrue(worker.cache["fallback"])
            self.assertIs(slot._ready(self.item["id"], 4096, None), worker)
            self.assertEqual(attempts, [("q8_0", "q8_0", "ngram-simple"),
                                       ("q8_0", "q8_0", "none"),
                                       ("f16", "f16", "ngram-simple")])

    def test_cancel_does_not_retry_and_manual_failure_is_not_downgraded(self):
        for cancel in (True, False):
            slot, stop = inference.Slot(), Event()
            settings = {**self.settings, "cache_k": "q4_0", "cache_v": "q4_0", "speculation": "none"}
            def fail(*args):
                if cancel:
                    stop.set()
                raise inference.InferenceError("unsupported")
            with patch.object(inference, "settings", return_value=settings), \
                 patch.object(inference.model_catalog, "installed", return_value=self.item), \
                 patch.object(inference.llama_install, "executable", return_value=Path("/fixture/server")), \
                 patch.object(slot, "_spawn", side_effect=fail) as attempt:
                with self.assertRaises(inference.InferenceError):
                    slot._ready(self.item["id"], 8192, stop)
                attempt.assert_called_once()
                self.assertIsNone(slot.worker)

    def test_prefix_cache_default_and_opt_out(self):
        args = ([{"role": "user", "content": "fixture"}], "fixture")
        self.assertTrue(inference._payload(*args, {}, None, False, None, False)["cache_prompt"])
        self.assertFalse(inference._payload(*args, {"cache_prompt": False}, None, False, None, True)["cache_prompt"])

    def test_legacy_settings_preserved(self):
        with patch.object(inference, "get_setting", return_value='{"cache_k":"f16","cache_v":"f16"}'):
            self.assertEqual(inference.settings()["cache_k"], "f16")
            self.assertEqual(inference.settings()["cache_v"], "f16")


if __name__ == "__main__":
    unittest.main()
