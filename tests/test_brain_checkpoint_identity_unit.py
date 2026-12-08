import unittest
from poda_app.brain.checkpoint_identity import valid

class IdentityTests(unittest.TestCase):
    def test_no_shape_only_identity(self):
        self.assertFalse(valid({"gate_passed":True},"a"*64,"b"*64))
        proof={"method":"exact_local_reconversion","source_sha256":"a"*64,"base_sha256":"b"*64,
               "converter_sha256":"c"*64,"format":"f16"}
        self.assertTrue(valid({"checkpoint_identity":proof},"a"*64,"b"*64))
        self.assertFalse(valid({"checkpoint_identity":proof},"a"*64,"d"*64))
        self.assertFalse(valid({"checkpoint_identity":{**proof,"format":"q4"}},"a"*64,"b"*64))
