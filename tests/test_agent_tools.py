import hashlib
import os
import stat
import sys
from pathlib import Path

import pytest

from poda_app.agent import grants, tools, fs_tools, exec_tools, receipts
from poda_app.runtime.db import init_database


@pytest.fixture(autouse=True)
def _schema():
    init_database()


@pytest.fixture()
def granted(tmp_folder):
    g = grants.add_grant(str(tmp_folder), "edit", "test", allow_execute=True)
    yield tmp_folder, g
    grants.revoke_grant(g["id"])


@pytest.fixture()
def read_only(tmp_path):
    folder = tmp_path / "ro"
    folder.mkdir()
    g = grants.add_grant(str(folder), "read", "ro")
    yield folder, g
    grants.revoke_grant(g["id"])


def test_no_grant_blocks_with_receipt(tmp_path):
    out = tools.execute_direct("fs_read", {"path": str(tmp_path / "x.txt")})
    assert out["receipt"]["outcome"] == "blocked" and out["result"]["ok"] is False
    assert "grant" in out["result"]["error"].lower()
    with pytest.raises(PermissionError):
        grants.resolve(str(tmp_path / "x.txt"), "read")


def test_path_traversal_and_symlink_escape_refused(granted, tmp_path):
    folder, _ = granted
    outside = tmp_path / "outside.txt"
    outside.write_text("secret")
    assert fs_tools.fs_read(str(folder / ".." / "outside.txt"))["ok"] is False
    link = folder / "link.txt"
    link.symlink_to(outside)
    res = fs_tools.fs_read(str(link))
    assert res["ok"] is False and "No active grant" in res["error"]
    assert tools.execute_direct("fs_write", {"path":str(folder / ".." / "escape.txt"),"content":"x"}, approved=True)["result"]["ok"] is False
    assert not (tmp_path / "escape.txt").exists()


def test_write_readback_sha_and_overwrite_rules(granted):
    folder, _ = granted
    target = folder / "hello.txt"
    out = tools.execute_direct("fs_write", {"path": str(target), "content": "hello world\n"}, approved=True)
    assert out["receipt"]["outcome"] == "succeeded"
    assert out["result"]["result"]["sha256"] == hashlib.sha256(b"hello world\n").hexdigest()
    assert target.read_text() == "hello world\n"
    again = tools.execute_direct("fs_write", {"path": str(target), "content": "new"}, approved=True)
    assert again["receipt"]["outcome"] == "failed" and "overwrite=false" in again["result"]["error"]
    assert target.read_text() == "hello world\n"
    ow = tools.execute_direct("fs_write", {"path": str(target), "content": "new\n", "overwrite": True}, approved=True)
    assert ow["receipt"]["outcome"] == "succeeded" and ow["result"]["result"]["backup"] and Path(ow["result"]["result"]["backup"]).read_text() == "hello world\n"


def test_mutating_requires_approval(granted):
    folder, _ = granted
    out = tools.execute_direct("fs_write", {"path": str(folder / "a.txt"), "content": "x"}, approved=False)
    assert out["receipt"]["outcome"] == "blocked" and not (folder / "a.txt").exists()


def test_edit_hash_validation(granted):
    folder, _ = granted
    f = folder / "code.py"
    f.write_text("def f():\n    return 1\n")
    sha = fs_tools.fs_read(str(f))["result"]["sha256"]
    def edit(sha, old, new):
        return tools.execute_direct("fs_edit", {"path":str(f),"expected_sha256":sha,"old_text":old,"new_text":new}, approved=True)["result"]
    stale = edit("deadbeef", "return 1", "return 2")
    assert stale["ok"] is False and "Stale hash" in stale["error"] and f.read_text() == "def f():\n    return 1\n"
    good = edit(sha, "return 1", "return 2")
    assert good["ok"] and f.read_text() == "def f():\n    return 2\n"
    ambiguous = edit(good["result"]["sha256"], "\n", "\n\n")
    assert ambiguous["ok"] is False and "matches" in ambiguous["error"]


def test_run_python_real_exit_code_and_bounded_output(granted, monkeypatch):
    monkeypatch.setenv("PODA_UNSAFE_EXECUTE", "I_UNDERSTAND_THIS_RUNS_AS_ME")
    # Runner-output test; isolate platform-specific macOS seatbelt behavior.
    monkeypatch.setattr(exec_tools.sandbox, "wrap", lambda command, root, scratch: command)
    folder, _ = granted
    script = folder / "exit3.py"
    script.write_text("import sys\nprint('x' * 100000)\nsys.exit(3)\n")
    out = tools.execute_direct("run_python", {"cwd": str(folder), "path": str(script)}, approved=True)
    res = out["result"]["result"]
    assert res["exit_code"] == 3 and out["receipt"]["outcome"] == "failed"
    assert len(res["stdout"]) <= exec_tools.MAX_OUTPUT and res["stdout_truncated"] is True
    ok = tools.execute_direct("run_python", {"cwd":str(folder),"code":"print('hi')"}, approved=True)["result"]
    assert ok["ok"] and ok["result"]["exit_code"] == 0 and "hi" in ok["result"]["stdout"]
    assert "PODA_DATA_DIR" not in exec_tools._scrubbed_env(folder)


def test_execute_requires_execute_grant(read_only):
    folder, _ = read_only
    out = tools.execute_direct("run_python", {"cwd":str(folder),"code":"print(1)"}, approved=True)
    assert out["receipt"]["outcome"] == "blocked" and out["result"]["ok"] is False
    with pytest.raises(PermissionError):
        grants.resolve(str(folder), "execute")
    assert tools.availability()["run_python"]["available"] is False


def test_revocation_blocks_immediately(tmp_folder):
    g = grants.add_grant(str(tmp_folder), "edit", "temp")
    assert tools.execute_direct("fs_write", {"path":str(tmp_folder / "one.txt"),"content":"1"}, approved=True)["result"]["ok"]
    grants.revoke_grant(g["id"])
    out = tools.execute_direct("fs_write", {"path":str(tmp_folder / "two.txt"),"content":"2"}, approved=True)["result"]
    assert out["ok"] is False and not (tmp_folder / "two.txt").exists()
    assert grants.filesystem_capability()["general_user_file_read"] is False


def test_validate_args():
    with pytest.raises(tools.ToolValidationError):
        tools.validate_args("fs_read", {"path": "/x", "bogus": 1})
    with pytest.raises(tools.ToolValidationError):
        tools.validate_args("fs_read", {"path": 123})
    with pytest.raises(tools.ToolValidationError):
        tools.validate_args("fs_write", {"path": "/x"})
    with pytest.raises(tools.ToolValidationError):
        tools.validate_args("nope", {})
    assert tools.validate_args("fs_list", '{"path": "/tmp", "depth": "2"}') == {"path": "/tmp", "depth": 2}


def test_hallucinated_tool_in_plan_is_dropped(monkeypatch, granted):
    from poda_app.agent import orchestrator
    folder, _ = granted
    (folder / "readme.md").write_text("hello")
    responses = iter([
        {"message": {"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": "delete_everything", "arguments": {}}},
            {"function": {"name": "fs_read", "arguments": {"path": str(folder / "readme.md")}}},
            {"function": {"name": "fs_write", "arguments": {"path": str(folder / "out.txt"), "content": "x"}}}]}},
        {"message": {"role": "assistant", "content": "done planning"}},
    ])
    monkeypatch.setattr(orchestrator.inference, "chat", lambda *a, **k: next(responses))
    monkeypatch.setattr(orchestrator.inference, "status", lambda: {"reachable": True, "models": ["llama3.2:3b"]})
    snapshot = {"filesystem": grants.filesystem_capability(), "notion": {}}
    plan = orchestrator.plan("read readme then write out.txt", snapshot, "", "s1", "llama3.2:3b")
    assert plan["needs_tools"] and plan["flagged"][0]["name"] == "delete_everything"
    assert plan["executed"][0]["step"]["tool"] == "fs_read" and plan["executed"][0]["receipt"]["outcome"] == "succeeded"
    assert plan["steps"][0]["tool"] == "fs_write" and plan["proposal_id"]
    assert not (folder / "out.txt").exists()
    result = orchestrator.approve(plan["proposal_id"])
    assert result["status"] == "executed" and (folder / "out.txt").read_text() == "x"
    assert orchestrator.get_proposal(plan["proposal_id"])["status"] == "executed"


def test_acceptance_create_poda_test_on_desktop_standin(tmp_path):
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    target = desktop / "PODA Test 1.py"
    blocked = tools.execute_direct("fs_write", {"path": str(target), "content": "print('hello from PODA')\n"}, approved=True)
    assert blocked["receipt"]["outcome"] == "blocked" and not target.exists()
    g = grants.add_grant(str(desktop), "edit", "desktop")
    try:
        done = tools.execute_direct("fs_write", {"path": str(target), "content": "print('hello from PODA')\n"}, approved=True)
        assert done["receipt"]["outcome"] == "succeeded" and done["receipt"]["verification"].startswith("wrote")
        assert target.read_text() == "print('hello from PODA')\n"
        back = tools.execute_direct("fs_read", {"path": str(target)})
        assert back["result"]["result"]["sha256"] == done["result"]["result"]["sha256"]
        # root bypasses chmod; this assertion tests normal-user DAC only.
        if os.geteuid() == 0:
            pytest.skip("root bypasses directory permission bits")
        # forced failure: read-only directory → failed receipt, no success claim
        ro = desktop / "locked"
        ro.mkdir()
        os.chmod(ro, stat.S_IRUSR | stat.S_IXUSR)
        try:
            fail = tools.execute_direct("fs_write", {"path": str(ro / "x.py"), "content": "x"}, approved=True)
            assert fail["receipt"]["outcome"] == "failed" and fail["result"]["ok"] is False
            assert fail["receipt"]["error"]
        finally:
            os.chmod(ro, stat.S_IRWXU)
    finally:
        grants.revoke_grant(g["id"])
    assert receipts.get_receipt(done["receipt"]["id"])["outcome"] == "succeeded"


def test_exact_file_grant_accepts_quoted_url_and_excludes_neighbors(client, tmp_folder):
    target = tmp_folder / "Desktop notes.txt"
    target.write_text("before")
    neighbor = tmp_folder / "other.txt"
    neighbor.write_text("private")
    result = client.post("/agent/grants", json={"root_path": f' "{target.as_uri()}" ', "mode": "edit"})
    assert result.status_code == 200
    grant = result.json()["grant"]
    try:
        assert grant["target_kind"] == "file"
        read = fs_tools.fs_read(str(target))
        assert read["result"]["content"] == "before"
        assert not fs_tools.fs_read(str(neighbor))["ok"]
        assert not fs_tools.fs_list(str(tmp_folder))["ok"]
        assert not tools.execute_direct("fs_write", {"path":str(tmp_folder / "new.txt"),"content":"new"}, approved=True)["result"]["ok"]
        edited = tools.execute_direct("fs_edit", {"path":str(target),"expected_sha256":read["result"]["sha256"],"old_text":"before","new_text":"after"}, approved=True)["result"]
        assert edited["ok"] and target.read_text() == "after"
        assert Path(edited["result"]["backup"]).parent != tmp_folder
        assert set(tmp_folder.iterdir()) == {target, neighbor}
    finally:
        grants.revoke_grant(grant["id"])


def test_grant_reports_missing_path_separately_from_permission_denied(client, tmp_folder, monkeypatch):
    missing = client.post("/agent/grants", json={"root_path": str(tmp_folder / "missing")})
    assert missing.status_code == 400 and "Path not found" in missing.json()["detail"]
    # Simulate the access check a protected Desktop folder can fail after stat succeeds.
    def deny_scandir(path):
        raise PermissionError("test denied")
    with monkeypatch.context() as patch:
        patch.setattr(grants.os, "scandir", deny_scandir)
        with pytest.raises(ValueError, match="PODA cannot read"):
            grants.add_grant(str(tmp_folder), "read")


def test_raw_mutations_refused_even_with_independent_grant(granted):
    folder, _ = granted
    target = folder / "unbound.txt"
    with pytest.raises(PermissionError):
        fs_tools.fs_write(str(target), "unreviewed")
    with pytest.raises(PermissionError):
        exec_tools.run_python(str(folder), code="print(1)")
    assert not target.exists()


def test_low_level_process_and_atomic_write_require_live_claim(granted):
    folder,_=granted
    target=folder/"raw.txt"
    with pytest.raises(PermissionError):
        fs_tools._atomic_write(target,b"unreviewed")
    with pytest.raises(PermissionError):
        exec_tools._run([sys.executable,"-c","print(1)"],folder,10)
    assert not target.exists()


def test_grant_api_uses_one_transaction_for_grant_and_ledger(client,tmp_folder,monkeypatch):
    import json
    from poda_app.agent import router as grant_router
    from poda_app.runtime import capability
    from poda_app.runtime.db import connect
    from contextlib import closing
    calls=[]
    def only_connection():
        calls.append(1)
        return connect()
    def unexpected(*a,**k):
        raise AssertionError("Grant refresh opened an additional database connection")
    monkeypatch.setattr(grant_router,"connect",only_connection)
    monkeypatch.setattr(grants,"connect",unexpected)
    monkeypatch.setattr(capability,"connect",unexpected)
    # Direct endpoint call avoids unrelated middleware/background connection probes.
    result=grant_router.add_grant(grant_router.GrantRequest(root_path=str(tmp_folder),mode="read"))
    assert calls==[1]
    gid=result["grant"]["id"]
    with closing(connect()) as db,db:
        assert db.execute("SELECT id FROM fs_grants WHERE id=?",(gid,)).fetchone()
        state=json.loads(db.execute("SELECT state_json FROM capability_ledger WHERE capability_key='filesystem'").fetchone()[0])
        assert gid in {r["id"] for r in state["granted_roots"]}
        db.execute("DELETE FROM fs_grants WHERE id=?",(gid,))
    original=capability.sync_filesystem_ledger
    def fail(*,conn):
        original(conn=conn)
        raise RuntimeError("synthetic ledger failure")
    monkeypatch.setattr(capability,"sync_filesystem_ledger",fail)
    with pytest.raises(RuntimeError,match="synthetic ledger failure"):
        grant_router.add_grant(grant_router.GrantRequest(root_path=str(tmp_folder),mode="read"))
    assert calls==[1,1]
    with closing(connect()) as db:
        assert not db.execute("SELECT 1 FROM fs_grants WHERE root_path=? AND revoked_at IS NULL",(str(tmp_folder.resolve()),)).fetchone()
        assert db.execute("SELECT 1 FROM capability_ledger WHERE capability_key='filesystem'").fetchone()
