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
