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
