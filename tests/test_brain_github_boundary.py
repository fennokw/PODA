"""Milestone 6: GitHub raw transport and exact reviewed publication."""
from types import SimpleNamespace

import pytest

from poda_app.agent import tools
from poda_app.brain import provider_dispatch
from poda_app.connectors.github import service
from poda_app.runtime.db import connect, init_database

REPO = "example/project"
BASE = "a" * 40
OLD_TREE = "b" * 40
TREE = "c" * 40
HEAD = "d" * 40
ARGS = {"repo": REPO, "base": "main", "expected_base": BASE,
        "branch": "poda/test", "title": "Test change",
        "changes": [{"path": "hello.py", "content": "print(1)\n"}]}


@pytest.fixture
def fake_github(monkeypatch):
    init_database()
    monkeypatch.setattr(service, "status", lambda: {"repo": REPO, "write": True})
    monkeypatch.setattr(service.keychain, "keychain_get", lambda *a: "test-token")
    monkeypatch.setattr(service.egress, "offline_mode", lambda: False)
    calls = []
    def request(provider, method, url, **kwargs):
        path = url.removeprefix(service.BASE + REPO)
        calls.append((method, path))
        pr = {"number": 1, "state": "open", "draft": True, "title": ARGS["title"],
              "head": {"sha": HEAD, "ref": ARGS["branch"], "repo": {"full_name": REPO}},
              "base": {"ref": "main", "sha": BASE, "repo": {"full_name": REPO}}, "html_url": "https://github.com/example/project/pull/1"}
        responses = {
            ("GET", "/commits/main"): {"sha": BASE, "commit": {"tree": {"sha": OLD_TREE}}},
            ("GET", "/git/trees/" + OLD_TREE + "?recursive=1"): {"tree": []},
            ("POST", "/git/trees"): {"sha": TREE},
            ("GET", "/git/trees/" + TREE + "?recursive=1"): {"sha": TREE, "tree": [{"path": "hello.py", "sha": service._blob_sha(ARGS["changes"][0]["content"]), "mode": "100644"}]},
            ("POST", "/git/commits"): {"sha": HEAD},
            ("GET", "/git/commits/" + HEAD): {"sha": HEAD, "tree": {"sha": TREE}, "parents": [{"sha": BASE}], "message": ARGS["title"]},
            ("POST", "/git/refs"): {"ref": "refs/heads/poda/test"},
            ("GET", "/git/ref/heads/poda/test"): {"ref": "refs/heads/poda/test", "object": {"sha": HEAD}},
            ("GET", "/pulls?state=open&head=example%3Apoda%2Ftest&base=main"): [],
            ("POST", "/pulls"): pr,
            ("GET", "/pulls/1"): pr,
        }
        return SimpleNamespace(ok=True, json=lambda: responses[(method, path)])
    monkeypatch.setattr(service.egress, "guarded_request", request)
    return calls


def test_unbound_github_mutations_never_reach_transport(fake_github):
    with pytest.raises(PermissionError):
        service._request(REPO, "/git/refs", "POST", {"ref": "refs/heads/poda/test", "sha": HEAD}, token="explicit")
    with pytest.raises(PermissionError):
        service.publish(**ARGS)
    assert fake_github == []


def test_reviewed_publish_has_four_independent_claims(fake_github):
    result = tools.execute_direct("github_publish_patch", ARGS, approved=True)
    assert result["receipt"]["outcome"] == "succeeded", result
    assert [p for m,p in fake_github if m=="POST"] == ["/git/trees","/git/commits","/git/refs","/pulls"]
    db = connect()
    try:
        rows = db.execute("""SELECT r.outcome,w.provider FROM brain_provider_dispatches p
          JOIN action_receipts r ON r.id=p.receipt_id JOIN brain_provider_wire_claims w ON w.receipt_id=p.receipt_id
          WHERE p.parent_receipt_id=?""", (result["receipt"]["id"],)).fetchall()
        assert [tuple(r) for r in rows] == [("succeeded","github")]*4
    finally:
        db.close()


def test_parent_cannot_change_reviewed_arguments():
    parent={"tool":"github_publish_patch","args":ARGS}
    assert provider_dispatch._expected(None,parent,"github.publish",{"args":ARGS,"stage":"tree"})
    assert not provider_dispatch._expected(None,parent,"github.publish",{"args":{**ARGS,"repo":"other/project"},"stage":"tree"})
    assert not provider_dispatch._expected(None,parent,"github.publish",{"args":ARGS,"stage":"merge"})


def test_unbound_github_http_transport_cannot_send(client,monkeypatch):
    from poda_app.security import egress
    monkeypatch.setattr(egress,"offline_mode",lambda:False)
    monkeypatch.setattr(egress.requests,"Session",lambda:pytest.fail("Unbound request reached network"))
    with pytest.raises(PermissionError):
        egress.guarded_request("github","POST",service.BASE+REPO+"/git/refs",json_body={"ref":"refs/heads/poda/test","sha":HEAD})
