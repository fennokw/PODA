import unittest
from poda_app.brain.adapter_quality import measure

class QualityTests(unittest.TestCase):
    def test_difference_not_improvement(self):
        cases=[{"expected":"yes","split":s} for s in ("target","control") for _ in range(4)]
        baseline=[{"text":"no" if i<4 else "yes","verified_loaded":False} for i in range(8)]
        candidate=[{"text":"other" if i<4 else "yes","verified_loaded":True} for i in range(8)]
        self.assertFalse(measure(cases,baseline,candidate)["passed"])
        candidate[0]["text"]="yes"
        self.assertTrue(measure(cases,baseline,candidate)["passed"])
        candidate[-1]["text"]="no"
        self.assertFalse(measure(cases,baseline,candidate)["passed"])
        candidate[-1]["verified_loaded"]=False
        with self.assertRaises(ValueError):measure(cases,baseline,candidate)
    def test_unchanged_baseline_control_floor(self):
        cases=[{"expected":"yes","split":s} for s in ("target","control") for _ in range(4)]
        baseline=[{"text":"no" if i<4 or i==7 else "yes","verified_loaded":False} for i in range(8)]
        candidate=[{"text":"yes","verified_loaded":True} for _ in range(8)]
        result=measure(cases,baseline,candidate)
        self.assertEqual(result["target"]["candidate_correct"],4)
        self.assertEqual(result["control"]["baseline_correct"],3)
        self.assertFalse(result["passed"])

    def test_retention_requires_independent_verified_outputs(self):
        from poda_app.brain.adapter_quality import measure_retention
        cases=[{"expected":"old"},{"expected":"control"}]
        previous=[{"text":"old","verified_loaded":True},{"text":"control","verified_loaded":True}]
        candidate=[dict(x) for x in previous]
        self.assertTrue(measure_retention(cases,previous,candidate)["passed"])
        candidate[0]["text"]="new"
        self.assertFalse(measure_retention(cases,previous,candidate)["passed"])
        candidate[0]["verified_loaded"]=False
        with self.assertRaises(ValueError):measure_retention(cases,previous,candidate)

    def test_coding_retention_preserves_identifier_case_and_indentation(self):
        from poda_app.brain.adapter_quality import measure_retention
        previous=[{"text":"    return None","verified_loaded":True}]
        for observed in ("return None","    return none","    return  None"):
            candidate=[{"text":observed,"verified_loaded":True}]
            self.assertFalse(measure_retention([{"expected":"    return None"}],previous,candidate,"coding")["passed"])
