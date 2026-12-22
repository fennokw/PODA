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

def test_retention_epoch_trigger_preserves_settings_schema():
    import sqlite3
    from poda_app.brain import privacy
    db=sqlite3.connect(":memory:")
    db.executescript("""
      CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT,updated_at TEXT NOT NULL);
      CREATE TABLE messages(id TEXT PRIMARY KEY);
      CREATE TABLE memory_nodes(id TEXT PRIMARY KEY);
      CREATE TABLE brain_events(id TEXT PRIMARY KEY,state TEXT);
      CREATE TABLE schema_migrations(version TEXT PRIMARY KEY,applied_at TEXT);
    """)
    privacy.install(db)
    db.execute("INSERT INTO messages VALUES ('one')")
    db.execute("DELETE FROM messages")
    assert db.execute("SELECT value FROM settings WHERE key='inference_privacy_epoch'").fetchone()[0]=="1"
    db.execute("INSERT INTO messages VALUES ('two')")
    db.execute("DELETE FROM messages")
    assert db.execute("SELECT value FROM settings WHERE key='inference_privacy_epoch'").fetchone()[0]=="2"
    db.close()

def test_native_reported_slot_capacity():
    from poda_app.runtime.inference import reported_slot_context
    assert reported_slot_context([{"n_ctx":128}])==128
    for invalid in (None,{},[],[{"n_ctx":True}],[{"n_ctx":-1}],[{"n_ctx":100},{"n_ctx":200}]):
        assert reported_slot_context(invalid) is None
