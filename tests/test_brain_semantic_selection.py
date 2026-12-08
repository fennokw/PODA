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
