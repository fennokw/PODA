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
