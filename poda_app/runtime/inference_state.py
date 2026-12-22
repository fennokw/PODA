"""Process-local compatibility metadata; does not serialize native KV tensors."""
from pathlib import Path
import hashlib

def file_identity(path):
    try:
        p=Path(path).resolve(); s=p.stat()
        return (str(p),s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
    except (TypeError,OSError):
        return (str(path),)

def scope_key(session,epoch):
    if not session or epoch is None:return None
    return hashlib.sha256((str(epoch)+"\0"+str(session)).encode()).hexdigest()

def prepare(worker,payload,session,epoch):
    key=scope_key(session,epoch)
    # No cross-scope cache hits. The native runtime owns exact prefix matching.
    if not key or getattr(worker,"cache_scope",None)!=key:
        payload["cache_prompt"]=False
    worker.cache_scope=None
    return key
