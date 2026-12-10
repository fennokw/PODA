"""Workspace boundary regression: reviewed UI upload and model write only."""
import pytest
from poda_app.agent import sandbox_files,tools

def test_raw_workspace_writes_cannot_create_files(client):
    for invoke in (lambda:sandbox_files.save_content("raw.txt","unapproved"),
                   lambda:sandbox_files.save("raw.txt",b"unapproved"),
                   lambda:sandbox_files._save("raw.txt",b"unapproved"),
                   lambda:sandbox_files.upload("raw.txt",b"unapproved")):
        with pytest.raises(PermissionError):invoke()
    assert not (sandbox_files.root()/"raw.txt").exists()
    written=tools.execute_direct("sandbox_write",{"path":"reviewed.txt","content":"approved"},approved=True)
    assert written["receipt"]["outcome"]=="succeeded",written
    assert sandbox_files.read_bytes("reviewed.txt")==b"approved"
    upload=client.post("/agent/sandbox/upload",files={"file":("uploaded.txt",b"uploaded")})
    assert upload.status_code==200,upload.text
    assert sandbox_files.read_bytes("uploaded.txt")==b"uploaded"


def test_unbound_native_window_transport_does_not_launch_helper(client,monkeypatch):
    from poda_app import computer_use as native
    monkeypatch.setattr(native,"binary",lambda:pytest.fail("Unbound read reached native binary"))
    for op in ("observe","capture"):
        with pytest.raises(PermissionError):
            native.call({"op":op,"bundle":"com.apple.TextEdit","pid":1,"window":"1"},epoch=native.current_epoch())


def test_plugin_scope_rejects_other_tools_even_with_approval(client):
    from poda_app.brain import context,execution
    from types import SimpleNamespace
    from poda_app.memory import store
    session="github-plugin-scope"
    message="Review a GitHub repository."
    event=store.save_message("user",message,session_id=session,defer_memory=True)
    res=context.resolve(message,message,session,request_id=event,classify=False)
    res.route=SimpleNamespace(plugin="github")
    res.operation_mode="mutate"
    from poda_app.runtime.db import connect
    from contextlib import closing
    args={"path":"wrong-plugin.txt","content":"no"}
    with execution.scope(res):
        with closing(connect()) as db:
            assert "plugin scope" in execution.validate_scope(db,"sandbox_write",session,True,args)
        result=tools.execute("sandbox_write",args,approved=True,session_id=session)
    assert result["receipt"]["outcome"]=="blocked",result
    assert not (sandbox_files.root()/"wrong-plugin.txt").exists()
