import struct
import tempfile
import unittest
from pathlib import Path
from poda_app.brain import neural

def string(s):
    raw=s.encode()
    return struct.pack("<Q",len(raw))+raw

class NeuralInspectionTests(unittest.TestCase):
    def test_real_float_samples(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"fixture.gguf"
            header=b"GGUF"+struct.pack("<IQQ",3,1,1)+string("general.architecture")+struct.pack("<I",8)+string("fixture")
            header+=string("weight")+struct.pack("<IQIQ",1,3,0,0)
            path.write_bytes(header+b"\0"*((-len(header))%32)+struct.pack("<fff",1.5,-2.25,.125))
            out=neural.inspect_gguf(path)
            self.assertEqual(out["tensor_count"],1)
            self.assertEqual(out["tensors"][0]["sample"],[1.5,-2.25,.125])
            before=neural.fingerprint(path)
            path.write_bytes(path.read_bytes()[:-4]+struct.pack("<f",.25))
            self.assertNotEqual(neural.fingerprint(path),before)
    def test_actual_parameter_edit_preserves_original(self):
        with tempfile.TemporaryDirectory() as d:
            source=Path(d)/"source.gguf"
            target=Path(d)/"copy.gguf"
            header=b"GGUF"+struct.pack("<IQQ",3,1,1)+string("general.architecture")+struct.pack("<I",8)+string("fixture")
            header+=string("weight")+struct.pack("<IQIQ",1,3,0,0)
            source.write_bytes(header+b"\0"*((-len(header))%32)+struct.pack("<fff",1.5,-2.25,.125))
            base=neural.fingerprint(source)
            result=neural.perturb_copy(source,target,"weight",1,.5,base)
            self.assertEqual(result["before"],-2.25)
            self.assertEqual(result["after"],-1.75)
            self.assertEqual(neural.inspect_gguf(target)["tensors"][0]["sample"],[1.5,-1.75,.125])
            self.assertEqual(neural.fingerprint(source),base)
            self.assertNotEqual(neural.fingerprint(target),base)
            self.assertFalse(result["automatically_deployed"])
            with self.assertRaises(ValueError):
                neural.perturb_copy(source,target,"weight",1,.5,base)
            with self.assertRaises(ValueError):
                neural.perturb_copy(source,Path(d)/"bad.gguf","weight",1,.5,"00"*32)

    def test_truncated_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"bad.gguf"
            path.write_bytes(b"GGUF"+struct.pack("<IQQ",3,999999999,1))
            with self.assertRaises(ValueError):neural.inspect_gguf(path)

if __name__=="__main__":
    unittest.main()
