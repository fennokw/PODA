"""Fail-closed identity proof for locally trained adapters.

An operator-installed llama.cpp converter must reproduce the exact installed
F32/F16 GGUF bytes, or exactly reproduce supported quantized bytes from the
reviewed HF source. Shape compatibility, filenames
and a user assertion are not identity proofs. No converter download, API-selected
executable or cloud fallback is permitted.
"""
from pathlib import Path
import hashlib
import os
import re
import shutil
import subprocess
import sys

# Stable llama.cpp file type IDs. Calibrated quantization also binds a reviewed matrix.
FORMATS={0:"f32",1:"f16",2:"Q4_0",3:"Q4_1",7:"Q8_0",8:"Q5_0",9:"Q5_1",
         10:"Q2_K",11:"Q3_K_S",12:"Q3_K_M",13:"Q3_K_L",14:"Q4_K_S",
         15:"Q4_K_M",16:"Q5_K_S",17:"Q5_K_M",18:"Q6_K"}
QUANTIZED=frozenset(FORMATS.values())-{"f32","f16"}

def format_for_file_type(value):
    if type(value) is not int or value not in FORMATS:
        raise ValueError("Unsupported or ambiguous GGUF quantization identity")
    return FORMATS[value]

def digest(path):
    with open(path,"rb") as stream:return hashlib.file_digest(stream,"sha256").hexdigest()

def converter():
    raw=os.environ.get("PODA_TRAINING_CONVERTER","")
    expected=os.environ.get("PODA_TRAINING_CONVERTER_SHA256","")
    if not raw or not re.fullmatch(r"[a-f0-9]{64}",expected):
        raise ValueError("Configure the local llama.cpp converter and its reviewed SHA-256")
    path=Path(raw).expanduser()
    if not path.is_absolute() or path.is_symlink() or not path.is_file() or path.name!="convert_hf_to_gguf.py":
        raise ValueError("Invalid local converter")
    if digest(path)!=expected:raise ValueError("Local converter changed")
    return path,expected

def quantizer():
    raw=os.environ.get("PODA_TRAINING_QUANTIZER","")
    expected=os.environ.get("PODA_TRAINING_QUANTIZER_SHA256","")
    if not raw or not re.fullmatch(r"[a-f0-9]{64}",expected):
        raise ValueError("Configure the local llama-quantize binary and reviewed SHA-256")
    path=Path(raw).expanduser()
    if not path.is_absolute() or path.is_symlink() or not path.is_file() or path.name!="llama-quantize" or not os.access(path,os.X_OK):
        raise ValueError("Invalid local quantizer")
    if digest(path)!=expected:raise ValueError("Local quantizer changed")
    return path,expected

def calibration_input(base, root):
    from .neural import inspect_gguf
    name = inspect_gguf(base)["metadata"].get("quantize.imatrix.file")
    if name is None:
        return None
    raw = os.environ.get("PODA_TRAINING_IMATRIX", "")
    expected = os.environ.get("PODA_TRAINING_IMATRIX_SHA256", "")
    path = Path(raw)
    # The relative filename is embedded by llama.cpp. Isolate the reviewed
    # bytes under one fixed directory. Never resolve a path supplied by a model.
    if (not re.fullmatch(r"[A-Za-z0-9_-]+[.]gguf", path.name) or
            name != "calibration/" + path.name or not path.is_absolute() or
            path.is_symlink() or not path.is_file() or not re.fullmatch(r"[0-9a-f]{64}", expected)):
        raise ValueError("Calibrated GGUF requires its reviewed local importance matrix")
    staged = Path(root) / name
    staged.parent.mkdir(mode=0o700)
    shutil.copyfile(path, staged)
    if digest(staged) != expected:
        raise ValueError("Importance matrix differs from reviewed bytes")
    return name, expected


def verify(source,source_sha,base,base_sha,root,format,env):
    from .training import source_hash
    script,script_hash=converter()
    if format not in FORMATS.values():raise ValueError("Unsupported checkpoint identity format")
    quantized=format in QUANTIZED
    binary,binary_hash=quantizer() if quantized else (None,None)
    if source_hash(source)!=source_sha or digest(base)!=base_sha:raise ValueError("Checkpoint changed before conversion")
    output=Path(root)/"identity.gguf"
    intermediate=Path(root)/"identity-f16.gguf"
    if output.exists() or intermediate.exists():raise ValueError("Identity output already exists")
    from . import offline_worker
    def run(args):
        subprocess.run(offline_worker.command(args),cwd=root,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL,check=True,timeout=600)
    calibration = calibration_input(base, root) if quantized else None
    try:
        run([sys.executable,str(script),str(source),"--outfile",str(intermediate if quantized else output),
             "--outtype","f16" if quantized else format])
        if quantized:
            if not intermediate.is_file() or intermediate.is_symlink():raise ValueError("Reconversion did not produce a regular checkpoint")
            calibration_args = ["--imatrix", calibration[0]] if calibration else []
            run([str(binary),*calibration_args,str(intermediate),str(output),format,"1"])
        if not output.is_file() or output.is_symlink() or digest(output)!=base_sha:
            raise ValueError("Reconversion does not reproduce the exact installed GGUF")
        if source_hash(source)!=source_sha or digest(base)!=base_sha or digest(script)!=script_hash or (quantized and digest(binary)!=binary_hash):
            raise ValueError("Checkpoint or conversion executable changed during proof")
        proof={"method":"exact_local_reconversion_quantization" if quantized else "exact_local_reconversion",
               "source_sha256":source_sha,"base_sha256":base_sha,"converter_sha256":script_hash,"format":format}
        if quantized:proof.update(quantizer_sha256=binary_hash,intermediate_format="f16",quantizer_threads=1)
        if calibration:
            proof.update(method="exact_local_calibrated_quantization",
                         imatrix_sha256=calibration[1], imatrix_file=calibration[0])
        return proof
    finally:
        output.unlink(missing_ok=True)
        intermediate.unlink(missing_ok=True)

def valid(metrics,source_sha,base_sha):
    proof=(metrics or {}).get("checkpoint_identity")
    if not isinstance(proof,dict) or proof.get("source_sha256")!=source_sha or proof.get("base_sha256")!=base_sha or not re.fullmatch(r"[a-f0-9]{64}",str(proof.get("converter_sha256",""))):
        return False
    if proof.get("method")=="exact_local_reconversion":
        return proof.get("format") in ("f32","f16")
    if proof.get("method") == "exact_local_calibrated_quantization":
        if not (re.fullmatch(r"[a-f0-9]{64}", str(proof.get("imatrix_sha256",""))) and
                re.fullmatch(r"calibration/[A-Za-z0-9_-]+[.]gguf", str(proof.get("imatrix_file","")))):
            return False
    elif proof.get("method") != "exact_local_reconversion_quantization":
        return False
    return bool(proof.get("format") in QUANTIZED
                and proof.get("intermediate_format")=="f16" and proof.get("quantizer_threads")==1
                and re.fullmatch(r"[a-f0-9]{64}",str(proof.get("quantizer_sha256",""))))
