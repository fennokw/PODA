"""Regression tests for the exact context failure reported by the local runtime."""
from types import SimpleNamespace
import httpx
import pytest
from poda_app.runtime import inference

def test_parse_reported_context_overflow():
    response=httpx.Response(400,json={"error":{"message":"request (8481 tokens) exceeds the available context size (8192 tokens), try increasing it"}})
    with pytest.raises(inference.ContextOverflow) as exc:
        inference._raise(response)
    assert (exc.value.required,exc.value.available)==(8481,8192)

def test_reserve_output_and_expand_using_actual_count(monkeypatch):
    monkeypatch.setattr(inference,"settings",lambda:{"context_limit":32768})
    monkeypatch.setattr(inference,"_count_prompt",lambda w,p:8018)
    worker=SimpleNamespace(context=8192)
    resized=[]
    def ready(model,target,stop):
        resized.append(target)
        return SimpleNamespace(context=target)
    monkeypatch.setattr(inference._chat,"_ready",ready)
    payload={"max_tokens":1200,"messages":[{"role":"user","content":"Keep my original request"}]}
    result=inference._fit_worker(worker,payload,"local")
    assert result.context==12288 and resized==[12288]
    assert payload["max_tokens"]==1200
    assert payload["messages"][0]["content"]=="Keep my original request"

def test_initial_http_rejection_expands_with_no_tool_replay(monkeypatch):
    monkeypatch.setattr(inference,"settings",lambda:{"context_limit":32768})
    monkeypatch.setattr(inference._chat,"_ready",lambda model,target,stop:SimpleNamespace(context=target))
    payload={"max_tokens":1200}
    result=inference._retry_worker(SimpleNamespace(context=8192),payload,"local",inference.ContextOverflow(8481,8192))
    assert result.context==12288 and payload["max_tokens"]==1200

def test_hard_context_ceiling_is_respected(monkeypatch):
    monkeypatch.setattr(inference,"settings",lambda:{"context_limit":8192})
    monkeypatch.setattr(inference._chat,"_ready",lambda *a:pytest.fail("Must not exceed configured limit"))
    with pytest.raises(inference.ContextOverflow):
        inference._retry_worker(SimpleNamespace(context=8192),{"max_tokens":1200},"local",inference.ContextOverflow(8481,8192))

def test_output_budget_at_hard_limit(monkeypatch):
    monkeypatch.setattr(inference,"settings",lambda:{"context_limit":8192})
    monkeypatch.setattr(inference,"_count_prompt",lambda w,p:7000)
    payload={"max_tokens":3200}
    inference._fit_worker(SimpleNamespace(context=8192),payload,"local")
    assert payload["max_tokens"]==1064
