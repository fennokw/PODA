"""Recover committed WAL records across independent keys and validate before publication."""
import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("mode", ["required", "off"])
def test_portable_snapshot_and_failed_restore(tmp_path, mode):
    code = r"""
from contextlib import closing
from pathlib import Path
import os
from unittest.mock import patch
from poda_app.runtime import db
from poda_app.security import crypto

db.init_database()
with closing(db.connect()) as reader:
    db.set_setting("fixture-snapshot-value", "at-backup")
    first = crypto.create_encrypted_backup()
    second = crypto.create_encrypted_backup()
    assert first["path"] != second["path"]
    header, image, _ = crypto._read_backup(Path(first["path"]))
    encrypted = os.environ["PODA_DB_ENCRYPTION"] == "required"
    assert (header["snapshot_format"] == "sqlcipher") == encrypted
    assert image.startswith(b"SQLite format 3") != encrypted
    db.set_setting("fixture-snapshot-value", "after-backup")
    with patch.object(crypto, "init_schema", side_effect=ValueError("migration failed")):
        try:
            crypto.restore_encrypted_backup(Path(first["path"]).name)
        except ValueError as exc:
            assert str(exc) == "migration failed"
        else:
            raise AssertionError("failed migration unexpectedly published")
    assert db.get_setting("fixture-snapshot-value") == "after-backup"
    create = crypto.create_encrypted_backup
    def competing_write():
        safety = create()
        db.set_setting("fixture-snapshot-value", "concurrent")
        return safety
    with patch.object(crypto, "create_encrypted_backup", side_effect=competing_write):
        try:
            crypto.restore_encrypted_backup(Path(first["path"]).name)
        except RuntimeError as exc:
            assert "Profile changed during restore" in str(exc)
        else:
            raise AssertionError("unprotected concurrent write")
    assert db.get_setting("fixture-snapshot-value") == "concurrent"
    db.set_setting("fixture-snapshot-value", "after-backup")
    result = crypto.restore_encrypted_backup(Path(first["path"]).name)
    assert result["encrypted"] == encrypted
    assert db.get_setting("fixture-snapshot-value") == "at-backup"
    assert reader.execute("SELECT value FROM settings WHERE key='fixture-snapshot-value'").fetchone()[0] == "at-backup"
    crypto.restore_encrypted_backup(Path(result["previous_database_saved_as"]).name)
    assert db.get_setting("fixture-snapshot-value") == "after-backup"
"""
    env = {**os.environ, "PODA_DATA_DIR": str(tmp_path / "profile"),
           "PODA_BACKUP_DIR": str(tmp_path / "backups"), "PODA_DB_ENCRYPTION": mode,
           "PODA_BACKUP_KEY_HEX": "22" * 32, "PODA_DB_KEY_HEX": "11" * 32 if mode == "required" else ""}
    subprocess.run([sys.executable, "-c", code], env=env, check=True, timeout=90,
                   cwd=Path(__file__).resolve().parents[1])


@pytest.mark.parametrize(("source_mode", "destination_mode", "legacy"), [
    ("required", "required", False),
    ("required", "off", False),
    ("off", "required", False),
    ("off", "required", True),
])
def test_restore_into_fresh_profile(tmp_path, source_mode, destination_mode, legacy):
    backups = tmp_path / "backups"
    common = {**os.environ, "PODA_BACKUP_DIR": str(backups),
              "PODA_BACKUP_KEY_HEX": "33" * 32, "LEGACY_FIXTURE": str(int(legacy))}
    source = """
import json, os, sqlite3
from contextlib import closing
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from poda_app.runtime import db
from poda_app.security import crypto

db.init_database()
db.set_setting("snapshot-marker", "portable")
if os.environ["LEGACY_FIXTURE"] == "1":
    with closing(db.connect()) as live, closing(sqlite3.connect(":memory:")) as dest:
        live.backup(dest)
        image = dest.serialize()
    header = json.dumps({"app": "PODA", "bytes": len(image)}).encode()
    nonce = os.urandom(12)
    path = Path(os.environ["PODA_BACKUP_DIR"]) / "legacy.podabkp"
    path.write_bytes(crypto.MAGIC + len(header).to_bytes(4, "big") + header + nonce
                     + AESGCM(crypto.backup_key()).encrypt(nonce, image, header))
else:
    crypto.create_encrypted_backup()
"""
    destination = """
import os
from pathlib import Path
from cryptography.exceptions import InvalidTag
from poda_app.runtime import db
from poda_app.security import crypto

db.init_database()
directory = Path(os.environ["PODA_BACKUP_DIR"])
archive, = directory.glob("*.podabkp")
data = bytearray(archive.read_bytes())
data[-1] ^= 1
damaged = directory / "damaged.podabkp"
damaged.write_bytes(data)
db.set_setting("snapshot-marker", "before")
try:
    crypto.restore_encrypted_backup(damaged.name)
except InvalidTag:
    pass
else:
    raise AssertionError("tampered archive restored")
assert db.get_setting("snapshot-marker") == "before"
result = crypto.restore_encrypted_backup(archive.name)
assert result["encrypted"] == (os.environ["PODA_DB_ENCRYPTION"] == "required")
assert db.get_setting("snapshot-marker") == "portable"
"""
    for name, mode, key, program in [
        ("source", source_mode, "55" * 32, source),
        ("destination", destination_mode, "66" * 32, destination),
    ]:
        subprocess.run([sys.executable, "-c", program], check=True, timeout=90,
                       cwd=Path(__file__).resolve().parents[1],
                       env={**common, "PODA_DATA_DIR": str(tmp_path / name),
                            "PODA_DB_ENCRYPTION": mode, "PODA_DB_KEY_HEX": key})
