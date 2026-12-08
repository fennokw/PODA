import unittest
from tools.brain_execution_audit import audit

class ExecutionInventoryTests(unittest.TestCase):
    def test_no_new_direct_or_raw_dispatch_entry(self):
        result=audit()
        self.assertFalse(result["violations"],result["violations"])
        self.assertTrue(any(e["entry"]=="tools.execute" for e in result["entries"]))
