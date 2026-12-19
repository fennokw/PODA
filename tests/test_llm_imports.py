from __future__ import annotations

import io
import json
import zipfile

from poda_app.runtime.db import connect, get_setting


def _chatgpt_zip() -> bytes:
    conversations = [
        {
            "id": "conv-code",
            "title": "Coding workflow",
            "create_time": 1,
            "mapping": {
                "a": {"message": {"id": "m1", "author": {"role": "user"}, "create_time": 1, "content": {"parts": ["I prefer concise patch-style code changes and I am building a local assistant."]}}},
                "b": {"message": {"id": "m2", "author": {"role": "assistant"}, "create_time": 2, "content": {"parts": ["Understood. I will provide focused patches."]}}},
            },
        },
        {
            "id": "conv-music",
            "title": "Music organization",
            "create_time": 3,
            "mapping": {
                "a": {"message": {"id": "m3", "author": {"role": "user"}, "create_time": 3, "content": {"parts": ["My music workflow uses cue points and I like organizing tracks before performance."]}}},
                "b": {"message": {"id": "m4", "author": {"role": "assistant"}, "create_time": 4, "content": {"parts": ["We can organize that workflow."]}}},
            },
        },
    ]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("conversations.json", json.dumps(conversations))
    return buf.getvalue()


def test_chatgpt_export_import_creates_native_events_and_visible_memories(client, monkeypatch):
    # Keep the test deterministic/offline; the importer must still succeed without llama.cpp.
    from poda_app.imports import service
    monkeypatch.setattr(service, "derive_profile", lambda convs: {
        "summary": "User prefers concise patches and organized workflows.",
        "communication_preferences": ["concise"], "workflow_preferences": ["organized"],
        "recurring_topics": ["coding", "music"], "response_preferences": ["patches"], "source": "test",
    })
    from poda_app.imports import archive
    monkeypatch.setattr(archive, "MAX_ARCHIVE_BYTES", 50_000_000)

    data = _chatgpt_zip()
    r = client.post("/imports/llm-export", files={"file": ("chatgpt-export.zip", data, "application/zip")}, data={"apply_profile": "true"})
    assert r.status_code == 200, r.text
    payload = r.json()
    assert payload["status"] == "imported"
    assert payload["provider"] == "chatgpt"
    assert payload["conversations"] == 2
    assert payload["memories"] >= 3  # two exchanges + visible profile node
    conn = connect()
    try:
        events = conn.execute("""SELECT e.stream_id,e.id,e.content,e.sequence_no FROM brain_experience_view e
            JOIN brain_import_sources i ON i.event_id=e.id WHERE i.provider='chatgpt'
            ORDER BY e.stream_id,e.sequence_no""").fetchall()
        assert len(events) == 4
        assert [row["sequence_no"] for row in events] == [1,2,1,2]
        for stream, eid, content, sequence in events:
            assert conn.execute("SELECT 1 FROM memory_nodes WHERE source_message_id=?", (eid,)).fetchone()
            timeline = client.get("/brain/timeline",params={"session_id":stream.removeprefix("session:")}).json()
            assert any(e["id"] == eid and e["content"] == content for e in timeline["events"])
    finally:
        conn.close()
    assert "concise patches" in get_setting("imported_user_profile")


def test_import_is_idempotent_by_archive_fingerprint(client, monkeypatch):
    from poda_app.imports import service
    monkeypatch.setattr(service, "derive_profile", lambda convs: {"summary": "test", "source": "test"})
    data = _chatgpt_zip()
    first = client.post("/imports/llm-export", files={"file": ("same.zip", data, "application/zip")}, data={"apply_profile": "false"})
    assert first.status_code == 200
    second = client.post("/imports/llm-export", files={"file": ("same.zip", data, "application/zip")}, data={"apply_profile": "false"})
    assert second.status_code == 200
    assert second.json()["status"] == "already_imported"


def test_zip_traversal_is_rejected(client):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("../conversations.json", "[]")
    r = client.post("/imports/llm-export", files={"file": ("bad.zip", buf.getvalue(), "application/zip")}, data={"apply_profile": "false"})
    assert r.status_code == 400
    assert "Unsafe archive path" in r.text


def test_imported_profile_is_injected_as_fallible_personalization_context(client):
    from poda_app.chat.prompt import imported_profile_block
    block = imported_profile_block()
    assert "IMPORTED PERSONALIZATION PROFILE" in block
    assert "never overrides" in block


def test_current_brain_retrieves_imported_experience(client):
    from poda_app.brain import graph
    with connect() as conn:
        found = graph.lexical(conn, "concise patch-style code changes", "fresh", None, global_history=True)
    assert any("concise patch-style" in row["content"] for row in found)

def test_claude_raw_overlap_and_forgotten_memory(client):
    from poda_app.imports.service import identity
    text = "A" * 26_000 + " retained ending"
    chat = {"uuid":"claude-test","chat_messages":[
        {"uuid":"m1","sender":"human","text":"","content":[{"type":"text","text":text}],"created_at":"2020-01-01"},
        {"uuid":"m2","sender":"assistant","text":"Synthetic reply","parent_message_uuid":"m1","created_at":"2020-01-02"}]}
    def send():
        return client.post("/imports/llm-export?filename=conversations.json&apply_profile=false",
                           content=json.dumps([chat]),headers={"content-type":"application/json"})
    assert send().json()["messages"] == 2
    eid = identity("claude","claude-test","m1")
    with connect() as db:
        assert db.execute("SELECT content FROM brain_experience_view WHERE id=?",(eid,)).fetchone()[0] == text
        assert db.execute("SELECT parent_id FROM brain_event_relations WHERE child_id=? AND kind='REPLY_TO'",
                          (identity("claude","claude-test","m2"),)).fetchone()[0] == eid
    assert client.post("/brain/events/"+eid+"/forget",json={"confirm":True}).status_code == 200
    chat["chat_messages"].append({"uuid":"m3","sender":"human","text":"a new turn"})
    out = send().json()
    assert out["messages"] == 1 and out["details"]["duplicates"] == 2
    with connect() as db:
        assert db.execute("SELECT state,content FROM brain_experience_view WHERE id=?",(eid,)).fetchone()[0] == "deleted"

def test_forgotten_import_clears_fts_shadow_segments(client):
    """MATCH exclusion is insufficient: obsolete token segments are logical residue."""
    from poda_app.imports.service import identity
    marker = "syntheticftsforgetcanary908171"
    record = {"uuid":"fts-privacy","chat_messages":[
        {"uuid":"remove","sender":"human","text":marker,"created_at":"2020-01-01"},
        {"uuid":"keep","sender":"human","text":"A separate retained turn","created_at":"2020-01-02"}]}
    path="/imports/llm-export?filename=conversations.json&apply_profile=false"
    assert client.post(path,json=[record]).json()["messages"] == 2
    eid=identity("claude","fts-privacy","remove")
    tables=("memory_fts_data","brain_experience_fts_data","brain_event_version_fts_data","brain_procedure_fts_data")
    def residue(conn):
        return [table for table in tables if any(marker.encode() in row[0]
                for row in conn.execute(f"SELECT block FROM {table}") if isinstance(row[0],bytes))]
    with connect() as conn:
        assert residue(conn)
    assert client.post("/brain/events/"+eid+"/forget",json={"confirm":True}).status_code==200
    record["chat_messages"].append({"uuid":"new","sender":"human","text":"New turn","created_at":"2020-01-03"})
    result=client.post(path,json=[record]).json()
    assert result["messages"]==1 and result["details"]["duplicates"]==2
    with connect() as conn:
        assert not residue(conn)
        assert tuple(conn.execute("SELECT state,content FROM brain_experience_view WHERE id=?",(eid,)).fetchone())==("deleted",None)

def test_saved_memory_and_atomic_failure(client):
    records=[{"id":"saved-one","memory":"The saved preference is amber."}]
    r=client.post("/imports/llm-export?filename=memories.json&apply_profile=false",json=records)
    assert r.status_code==200 and r.json()["memories"]==1
    with connect() as db:
        before=db.execute("SELECT count(*) FROM brain_events").fetchone()[0]
    broken=json.dumps([{"id":"incomplete","messages":[{"role":"user","text":"this rolls back"}]}])[:-1]+",!"
    assert client.post("/imports/llm-export?filename=broken.json",content=broken).status_code==400
    with connect() as db:
        assert db.execute("SELECT count(*) FROM brain_events").fetchone()[0]==before


def test_reexport_revision_invalidates_derived_profile(client, monkeypatch):
    from poda_app.imports import service
    monkeypatch.setattr(service, "derive_profile", lambda _: {"summary":"obsolete preference"})
    record={"uuid":"edit-provider-source","chat_messages":[
        {"uuid":"editable","sender":"human","text":"I prefer silver.","created_at":"2020-01-01","updated_at":"2020-01-01"}]}
    def send():
        return client.post("/imports/llm-export?filename=conversations.json",json=[record])
    assert send().status_code == 200
    eid=service.identity("claude","edit-provider-source","editable")
    profile_id=get_setting("brain_import_profile_id")
    assert profile_id
    record["chat_messages"][0].update(text="I prefer gold.",updated_at="2020-01-02")
    result=send()
    assert result.status_code==200,result.text
    assert result.json()["details"]["updated"]==1
    with connect() as db:
        assert db.execute("SELECT content FROM brain_experience_view WHERE id=?",(eid,)).fetchone()[0]=="I prefer gold."
        assert db.execute("SELECT state FROM brain_events WHERE id=?",(profile_id,)).fetchone()[0]=="deleted"
        assert db.execute("SELECT content FROM brain_event_versions WHERE event_id=?",(eid,)).fetchone()[0]=="I prefer silver."
    assert not get_setting("imported_user_profile","")


def test_import_cancel_before_commit_is_atomic(client, monkeypatch):
    from threading import Event
    from poda_app.imports import service
    import pytest
    stop=Event()
    original=service.records
    def interrupted(*args):
        for index, record in enumerate(original(*args)):
            if index==2:
                stop.set()
            yield record
    monkeypatch.setattr(service,"records",interrupted)
    with connect() as db:
        before=db.execute("SELECT count(*) FROM brain_events").fetchone()[0]
    with pytest.raises(service.ImportArchiveError,match="cancelled"):
        service.import_file(io.BytesIO(_chatgpt_zip()),"cancelled.zip",False,"cancel-fixture",stop)
    with connect() as db:
        assert db.execute("SELECT count(*) FROM brain_events").fetchone()[0]==before
        assert not db.execute("SELECT 1 FROM llm_imports WHERE fingerprint='cancel-fixture'").fetchone()


def test_import_rejects_oversized_body(client, monkeypatch):
    from poda_app.imports import archive
    monkeypatch.setattr(archive,"MAX_ARCHIVE_BYTES",64)
    r=client.post("/imports/llm-export?filename=conversations.json",content=b" "*65)
    assert r.status_code==413


def test_import_database_full_returns_507_and_rolls_back(client, monkeypatch):
    from contextlib import closing
    from poda_app.imports import service
    # Constrain the actual test database connection, rather than filling the
    # host filesystem or replacing the importer with a mock exception.
    with closing(connect()) as db:
        previous = db.execute("SELECT count(*) FROM brain_events").fetchone()[0]
        imports = db.execute("SELECT count(*) FROM llm_imports").fetchone()[0]
    def constrained():
        db = connect()
        pages = db.execute("PRAGMA page_count").fetchone()[0]
        db.execute(f"PRAGMA max_page_count={pages + 4}")
        return db
    monkeypatch.setattr(service, "connect", constrained)
    record = [{"uuid": "disk-full-fixture", "chat_messages": [
        {"uuid": "huge", "sender": "human", "text": "Local fixture " * 500000,
         "created_at": "2020-01-01"}
    ]}]
    response = client.post("/imports/llm-export?filename=conversations.json&apply_profile=false", json=record)
    assert response.status_code == 507, response.text
    with closing(connect()) as db:
        assert db.execute("SELECT count(*) FROM brain_events").fetchone()[0] == previous
        assert db.execute("SELECT count(*) FROM llm_imports").fetchone()[0] == imports
        assert db.execute("SELECT count(*) FROM sqlite_master WHERE name='import_pending'").fetchone()[0] == 0
