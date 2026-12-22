from types import SimpleNamespace
from poda_app.runtime.inference_state import scope_key,prepare,file_identity

def test_scope_and_epoch_isolation(tmp_path):
    worker=SimpleNamespace(cache_scope=scope_key("a",0))
    payload={"cache_prompt":True}
    key=prepare(worker,payload,"a",0)
    assert payload["cache_prompt"] and worker.cache_scope is None
    worker.cache_scope=key
    assert prepare(worker,{"cache_prompt":True},"b",0)!=key
    worker.cache_scope=key
    payload={"cache_prompt":True};prepare(worker,payload,"a",1)
    assert not payload["cache_prompt"]
    path=tmp_path/"model";path.write_bytes(b"a");before=file_identity(path)
    path.write_bytes(b"bb");assert before!=file_identity(path)
