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
    def test_quantization_requires_exact_reproduction_and_binary_identity(self):
        from poda_app.brain.checkpoint_identity import format_for_file_type
        proof={"method":"exact_local_reconversion_quantization","source_sha256":"a"*64,"base_sha256":"b"*64,
               "converter_sha256":"c"*64,"quantizer_sha256":"d"*64,"format":"Q4_K_M",
               "intermediate_format":"f16","quantizer_threads":1}
        self.assertEqual(format_for_file_type(15),"Q4_K_M")
        self.assertTrue(valid({"checkpoint_identity":proof},"a"*64,"b"*64))
        for change in ({"quantizer_sha256":""},{"quantizer_threads":2},{"format":"unknown"},{"intermediate_format":"q4"}):
            self.assertFalse(valid({"checkpoint_identity":{**proof,**change}},"a"*64,"b"*64))
        with self.assertRaises(ValueError):format_for_file_type(999)

    def test_calibrated_identity_requires_matrix_digest_and_safe_filename(self):
        proof = {"method":"exact_local_calibrated_quantization", "source_sha256":"a"*64,
                 "base_sha256":"b"*64, "converter_sha256":"c"*64, "quantizer_sha256":"d"*64,
                 "format":"Q4_K_M", "intermediate_format":"f16", "quantizer_threads":1,
                 "imatrix_file":"calibration/public.gguf", "imatrix_sha256":"e"*64}
        def accepts(**overrides):
            return valid({"checkpoint_identity":{**proof, **overrides}},"a"*64,"b"*64)
        self.assertTrue(accepts())
        self.assertFalse(accepts(imatrix_sha256="unknown"))
        self.assertFalse(accepts(imatrix_file="calibration/../public.gguf"))
