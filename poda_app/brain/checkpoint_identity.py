"""Fail-closed identity proof for locally trained adapters.

An operator-installed llama.cpp converter must reproduce the exact installed
F32/F16 GGUF bytes from the reviewed HF source. Shape compatibility, filenames
and a user assertion are not identity proofs. No converter download, API-selected
executable or cloud fallback is permitted.
"""
from pathlib import Path
import hashlib
import os
import re
import subprocess
import sys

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

def verify(source,source_sha,base,base_sha,root,format,env):
    from .training import source_hash
    script,script_hash=converter()
    if format not in ("f32","f16"):raise ValueError("Training identity proof currently supports F32/F16 only")
    if source_hash(source)!=source_sha or digest(base)!=base_sha:raise ValueError("Checkpoint changed before conversion")
    output=Path(root)/"identity.gguf"
    if output.exists():raise ValueError("Identity output already exists")
    try:
        subprocess.run(["/usr/bin/sandbox-exec","-p","(version 1) (allow default) (deny network*)",
                        sys.executable,str(script),str(source),"--outfile",str(output),"--outtype",format],
                       cwd=root,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL,check=True,timeout=600)
        if not output.is_file() or output.is_symlink() or digest(output)!=base_sha:
            raise ValueError("Reconversion does not reproduce the exact installed GGUF")
        if source_hash(source)!=source_sha or digest(base)!=base_sha or digest(script)!=script_hash:
            raise ValueError("Checkpoint or converter changed during proof")
        return {"method":"exact_local_reconversion","source_sha256":source_sha,
                "base_sha256":base_sha,"converter_sha256":script_hash,"format":format}
    finally:
        output.unlink(missing_ok=True)

def valid(metrics,source_sha,base_sha):
    proof=(metrics or {}).get("checkpoint_identity")
    return bool(isinstance(proof,dict) and proof.get("method")=="exact_local_reconversion"
                and proof.get("source_sha256")==source_sha and proof.get("base_sha256")==base_sha
                and proof.get("format") in ("f32","f16")
                and re.fullmatch(r"[a-f0-9]{64}",str(proof.get("converter_sha256",""))))
