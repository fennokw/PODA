import unittest
from types import SimpleNamespace
from poda_app.brain.classifier import classify

class SemanticSelectionTests(unittest.TestCase):
    def test_implicit_reference_without_trigger_phrase(self):
        row=dict(id="past",role="user",occurred_at="2026-01-01T00:00:00Z",content="Adjust the oscillator project")
        res=SimpleNamespace(original="The oscillator still needs tuning",evidence=[],classifier_candidates=[row])
        def local(messages,schema):
            return '{"intent":"resume","operation":"mutate","referents":["past"],"unresolved":false}'
        self.assertEqual(classify(res,infer=local)["referents"],["past"])
    def test_reject_invented_reference(self):
        row=dict(id="past",role="user",occurred_at="2026-01-01T00:00:00Z",content="Adjust the oscillator project")
        res=SimpleNamespace(original="The oscillator still needs tuning",evidence=[],classifier_candidates=[row])
        self.assertIsNone(classify(res,infer=lambda *args:'{"intent":"resume","operation":"mutate","referents":["invented"],"unresolved":false}'))

    def test_native_route_consumes_resolution(self):
        from poda_app.brain.contract import native_requested, native_read_only, apply_native_target
        res=SimpleNamespace(unresolved_references=[],refresh_only=False,operation_mode="answer",routing_hint="native_lookup",target_label="Example",target_bundle="",referents=[])
        probe=lambda *_: True
        self.assertFalse(native_requested(res,"Explain Example","s",intent=probe))
        res.operation_mode="mutate"
        self.assertFalse(native_read_only(res,"inspect and change"))
        self.assertFalse(native_requested(res,"Open repository","s",intent=lambda *_:False))
        res.referents=[{"id":"old"}]
        self.assertTrue(native_requested(res,"Open that program","s",intent=lambda *_:False))
        res.unresolved_references=["competing targets"]
        self.assertFalse(native_requested(res,"Open that program","s",plugin="desktop",intent=probe))
        self.assertEqual(apply_native_target(res,"Open Example",[{"name":"Example","bundle":"example.app"}]),[])
