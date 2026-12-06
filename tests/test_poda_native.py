"""Synthetic native session and network-boundary regressions (no real desktop writes)."""
import pytest
from fastapi import HTTPException
from poda_app import computer_use as native
from poda_app.security import public_research, egress
from poda_app.connectors import research
from poda_app.runtime.db import get_setting, set_setting

def test_provenance_rejects_recalled_context_and_unknown_source():
    scope=public_research.ResearchScope("Find llama.cpp optimization documentation")
    assert scope.validate("web_search",{"query":"llama.cpp performance optimization"})["query"]
    with pytest.raises(PermissionError):
        scope.validate("web_search",{"query":"llama.cpp confidential syntheticcustomer"})
    with pytest.raises(PermissionError):
        scope.validate("web_read",{"url":"https://example.org/private-identifier"})
    scope.record("web_search",{"results":[{"url":"https://example.org/docs"}]})
    assert scope.validate("web_read",{"url":"https://example.org/docs"})["url"]
    with pytest.raises(PermissionError):
        scope.validate("web_search",{"query":"private@example.org"})
    with pytest.raises(PermissionError):
        public_research.public_url("https://example.org/download?token=synthetic")
    with pytest.raises(PermissionError):
        public_research.public_url("https://name:secret@example.org/")
    assert public_research.ResearchScope("Read https://example.org/docs").validate("web_read",{"url":"https://example.org/docs"})


def test_global_internet_switch_preserves_original_offline_setting(client):
    keys=["offline_mode","public_web","automatic_public_web"]
    previous={k:get_setting(k,"") for k in keys}
    try:
        response=client.put("/privacy/internet",json={"enabled":True})
        assert response.status_code==200
        assert response.json()["online"] and response.json()["research"]["automatic"]
        response=client.put("/privacy/internet",json={"enabled":False})
        assert response.status_code==200 and not response.json()["online"]
        assert egress.offline_mode()
        assert not research.should_plan("Find latest release")
        with pytest.raises(PermissionError):
            research.search("latest release")
    finally:
        for key,value in previous.items():
            set_setting(key,value)


def test_free_discovery_uses_public_endpoint_and_no_key(monkeypatch):
    monkeypatch.setattr(research,"status",lambda:{"enabled":True,"provider":"free","search":False})
    monkeypatch.setattr(egress,"offline_mode",lambda:False)
    monkeypatch.setattr(research.keychain,"keychain_get",lambda *a:pytest.fail("No key needed"))
    class Response:
        def raise_for_status(self): pass
        def json(self): return {"query":{"search":[{"title":"Test topic","snippet":"<b>Public</b> information"}]}}
    def request(service,method,url,**kwargs):
        assert service=="public_wikipedia"
        assert method=="GET" and "srsearch=Test+topic" in url
        assert "Authorization" not in kwargs.get("headers",{})
        return Response()
    monkeypatch.setattr(egress,"guarded_request",request)
    result=research.search("Test topic")
    assert result["result"]["results"][0]["snippet"]=="Public information"


def test_native_session_grants_stale_actions_pause_and_stop(client,monkeypatch):
    calls=[]
    node={"id":"0.1","title":"Text","description":"","role":"AXTextArea","enabled":True,"writable":True,"actions":[],"value":"initial"}
    def guarded(payload,**kwargs):
        calls.append(payload)
        if payload["op"]=="observe":
            return {"snapshot":"fresh","elements":[node],"frontmost":False}
        if payload["op"]=="action":
            return {"submitted":True,"verified":True,"detail":"Exact field value verified."}
        raise AssertionError(payload)
    monkeypatch.setattr(native,"guarded",guarded)
    native.stop_all()
    try:
        with pytest.raises(HTTPException) as exc:
            native.start(native.SessionRequest(bundle="com.example.browser",pid=123,window="Test",mode="edit"))
        assert exc.value.status_code==403 and not calls
        reply=native.start(native.SessionRequest(bundle="com.apple.TextEdit",pid=123,window="Test",mode="edit"))
        key=reply["session"]["id"]
        with pytest.raises(HTTPException):
            native.action(key,native.Action(snapshot="wrong",element="0.1",action="set_text",text="edited"))
        assert len(calls)==1
        result=native.action(key,native.Action(snapshot="fresh",element="0.1",action="set_text",text="edited"))
        assert result["verified"] and len(calls)==2
        with pytest.raises(HTTPException):
            native.action(key,native.Action(snapshot="fresh",element="0.1",action="set_text",text="duplicate"))
        native.pause(key)
        assert native.sessions()[0]["state"]=="paused"
        native.resume(key)
        with pytest.raises(HTTPException):
            native.action(key,native.Action(snapshot="",element="0.1",action="set_text",text="invalid"))
        native.stop_all()
        assert not native.sessions()
        with pytest.raises(HTTPException):
            native.observe(key)
    finally:
        native.stop_all()
