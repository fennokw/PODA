import unittest
from types import SimpleNamespace
from poda_app.brain.classifier import classify

class SemanticSelectionTests(unittest.TestCase):
    def test_implicit_reference_without_trigger_phrase(self):
        row=dict(id="past",role="user",occurred_at="2026-01-01T00:00:00Z",content="Adjust the oscillator project")
        res=SimpleNamespace(original="The oscillator still needs tuning",evidence=[],classifier_candidates=[row])
        def local(messages,schema):
            return '{"reference":"1"}' if "reference" in schema["properties"] else '{"intent":"resume","operation":"mutate"}'
        self.assertEqual(classify(res,infer=local)["referents"],["past"])
    def test_outstanding_work_reminder_is_not_answer(self):
        row=dict(id="past",role="user",occurred_at="2026-01-01T00:00:00Z",content="Prepare the expense report")
        def local(messages,schema):
            return '{"reference":"1"}' if "reference" in schema["properties"] else '{"intent":"answer","operation":"answer"}'
        res=SimpleNamespace(original="The expense report still needs editing.",evidence=[],classifier_candidates=[row])
        result=classify(res,infer=local)
        self.assertEqual(result["referents"],["past"])
        self.assertEqual(result["intent"],"resume")
        self.assertEqual(result["operation"],"unknown")
        res.original="Does the expense report still need editing?"
        self.assertEqual(classify(res,infer=local)["intent"],"answer")

    def test_reject_invented_reference(self):
        row=dict(id="past",role="user",occurred_at="2026-01-01T00:00:00Z",content="Adjust the oscillator project")
        res=SimpleNamespace(original="The oscillator still needs tuning",evidence=[],classifier_candidates=[row])
        self.assertIsNone(classify(res,infer=lambda *args:'{"reference":"invented"}'))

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
