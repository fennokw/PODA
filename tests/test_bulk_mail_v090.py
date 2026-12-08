"""Batch mailbox safety: sender specificity, exclusions, and confirmation gate."""
from __future__ import annotations

from uuid import uuid4
import pytest
from poda_app.connectors.email import bulk
from poda_app.agent import tools


def test_bulk_preview_strict_sender_and_protected_course(monkeypatch,client):
    monkeypatch.setattr(bulk.service,"search",lambda **kwargs:{
        "messages":[
            {"id":"id1","account_id":"a1","from_name":"MIT Undergraduate Admissions",
             "subject":"Admissions newsletter","snippet":"Read more","read":False,"mailbox":"INBOX"},
            {"id":"id2","account_id":"a1","from_name":"MIT Undergraduate Admissions",
             "subject":"Course 16 schedule change","snippet":"Tomorrow at 9","read":False,"mailbox":"INBOX"},
            {"id":"id3","account_id":"a1","from_name":"MIT Undergraduate Association",
             "subject":"UA festival","snippet":"RSVP","read":False,"mailbox":"INBOX"}
        ],"truncated":False,"errors":[]})
    monkeypatch.setattr(bulk.service,"mailboxes",lambda aid:{
        "mailboxes":[{"name":"INBOX"},{"name":"UA emails"}]})
    preview=bulk.preview("Undergraduate Admissions","UA emails",["course 16","schedule"])
    assert preview["count"]==1
    assert preview["complete"]
    assert preview["candidates"][0]["id"]=="id1"
    assert len(preview["excluded"])==1


def test_bulk_apply_is_only_allowed_with_approved_proposal(monkeypatch,client):
    monkeypatch.setattr(bulk.service,"search",lambda **kwargs:{
        "messages":[{"id":"fakeA","account_id":"a1","from_name":"MIT Undergraduate Admissions",
                      "subject":"General letter","snippet":"Hello","read":False,"mailbox":"INBOX"}],
        "truncated":False,"errors":[]})
    monkeypatch.setattr(bulk.service,"mailboxes",lambda aid:{"mailboxes":[{"name":"UA emails"}]})
    operations=[]
    monkeypatch.setattr(bulk.service,"act",lambda aid,mid,act,mailbox=None:
                        operations.append((mid,act,mailbox)) or {"ok":True})
    monkeypatch.setattr(bulk.service,"read_message",lambda aid,mid:{"id":mid,"account_id":aid,"mailbox":"INBOX","subject":"General letter","from_name":"MIT Undergraduate Admissions"})
    monkeypatch.setitem(tools.EXTENSION_NEEDS,"email_read",(lambda _:True,"fixture"))
    monkeypatch.setitem(tools.EXTENSION_NEEDS,"email_modify",(lambda _:True,"fixture"))
    owner="mail-bulk-fixture"
    preview=tools.execute_direct("mail_bulk_preview",{"sender":"Undergraduate Admissions","target_mailbox":"UA emails"},session_id=owner)["result"]["result"]
    pid=preview["preview_id"]
    assert operations==[]
    blocked=tools.execute_direct("mail_bulk_apply",{"preview_id":pid},approved=False,session_id=owner)
    assert blocked["receipt"]["outcome"]=="blocked"
    with pytest.raises(PermissionError):
        bulk.apply(pid)
    wrong=tools.execute_direct("mail_bulk_apply",{"preview_id":pid},approved=True,session_id="other-chat")
    assert not wrong["result"]["ok"]
    assert operations==[]
    result=tools.execute_direct("mail_bulk_apply",{"preview_id":pid},approved=True,session_id=owner)
    assert result["result"]["result"]["completed"]==1
    assert operations==[("fakeA","mark_read",None),("fakeA","move","UA emails")]
    replay=tools.execute_direct("mail_bulk_apply",{"preview_id":pid},approved=True,session_id=owner)
    assert not replay["result"]["ok"]
    assert operations==[("fakeA","mark_read",None),("fakeA","move","UA emails")]


def test_bulk_sender_ambiguity_fails_without_mutating():
    try:bulk.preview("UA","UA emails")
    except ValueError as exc:assert "sender" in str(exc)
    else:raise AssertionError("ambiguous sender accepted")
