"""Real SQLCipher test on the packaged runtime; no user database is accessed."""
import pytest
from poda_app.runtime import db

@pytest.mark.skipif(not db.sqlcipher_available(),reason="SQLCipher unavailable")
def test_encrypted_snapshot_preserves_existing_data(tmp_path):
    key="ab"*32
    source=tmp_path/"source.db"
    target=tmp_path/"snapshot.sqlcipher"
    conn=db._raw_connect(source,key)
    try:
        conn.execute("CREATE TABLE preserved(id INTEGER PRIMARY KEY,body TEXT)")
        conn.execute("INSERT INTO preserved(body) VALUES ('fixture memory')")
        conn.commit()
        assert db.encrypted_migration_snapshot(conn,target,key)==target
        assert db.file_is_plaintext(target) is False
        assert b"fixture memory" not in target.read_bytes()
        copy=db._raw_connect(target,key)
        try:
            assert copy.execute("SELECT body FROM preserved").fetchone()[0]=="fixture memory"
        finally:
            copy.close()
        with pytest.raises(FileExistsError):
            db.encrypted_migration_snapshot(conn,target,key)
    finally:
        conn.close()


@pytest.mark.skipif(not db.sqlcipher_available(),reason="SQLCipher unavailable")
def test_existing_encrypted_profile_migrates_transactionally_and_restores(tmp_path,monkeypatch):
    from poda_app.brain import experiences,objectives,topology,execution
    from contextlib import closing
    key="cd"*32
    source=tmp_path/"old-profile.db"
    backup=tmp_path/"old-profile.sqlcipher"
    # Deliberately create the actual pre-Brain storage tables and column
    # migrations, with no Single Brain tables or migration markers.
    with closing(db._raw_connect(source,key)) as conn,conn:
        for stmt in db.SCHEMA_STATEMENTS:conn.execute(stmt)
        for table,column,decl in db.COLUMN_MIGRATIONS:db.add_column(conn,table,column,decl)
        for mid,role,body in (("old1","user","Preserved fixture request"),("old2","assistant","Preserved fixture reply")):
            conn.execute("INSERT INTO messages(id,role,content,created_at,session_id,provenance) VALUES(?,?,?,?,?,?)",
                (mid,role,body,"2026-01-01T00:00:00+00:00","legacy","ordinary-chat"))
    with closing(db._raw_connect(source,key)) as conn:
        assert db.encrypted_migration_snapshot(conn,backup,key)==backup
        # Force an interruption after the migration has written its new graph
        # projections; transaction rollback must restore the original state.
        extend=topology.extend
        def interrupted(c):
            extend(c)
            raise RuntimeError("simulated migration interruption")
        monkeypatch.setattr(topology,"extend",interrupted)
        with pytest.raises(RuntimeError):
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                db.init_schema(conn)
        assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name='brain_events'").fetchone()
        assert conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]==2
        monkeypatch.setattr(topology,"extend",extend)
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            db.init_schema(conn)
        timeline=experiences.stream(conn,"legacy")
        assert [row["id"] for row in timeline]==["old1","old2"]
        assert timeline[1]["previous_event_id"]=="old1"
        assert timeline[0]["content"]=="Preserved fixture request"
        assert conn.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            db.init_schema(conn)
        assert len(experiences.stream(conn,"legacy"))==2
        assert conn.execute("SELECT COUNT(*) FROM brain_node_view WHERE node_id IN ('event:old1','event:old2')").fetchone()[0]==2
        assert conn.execute("SELECT COUNT(*) FROM brain_edge_view WHERE src='event:old1' AND dst='event:old2' AND kind='NEXT'").fetchone()[0]==1
    assert db.file_is_plaintext(source) is False
    assert db.file_is_plaintext(backup) is False
    with closing(db._raw_connect(backup,key)) as restored:
        assert restored.execute("SELECT content FROM messages WHERE id='old1'").fetchone()[0]=="Preserved fixture request"
        assert not restored.execute("SELECT 1 FROM sqlite_master WHERE name='brain_events'").fetchone()
        assert restored.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
