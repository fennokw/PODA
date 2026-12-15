"""Encrypted backup/restore of the PODA database using AES-256-GCM with a Keychain-protected backup key.

Backups are independent of the live SQLCipher key so that a backup can be restored onto a fresh install
whose database key differs (the backup key is exported alongside instructions, never inside the archive).
"""
from __future__ import annotations

from contextlib import closing, ExitStack
import hashlib
import hmac
import json
import os
import sqlite3
import tempfile
import time
import threading
import uuid
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ..runtime import config
from ..runtime.db import connect, db_key, encryption_enabled, _raw_connect, file_is_plaintext, init_schema
from .keychain import STORE_NAME, keychain_get, keychain_set

BACKUP_KEYCHAIN_SERVICE = "PODA.Public.BackupKey"
BACKUP_KEYCHAIN_ACCOUNT = "primary"
MAGIC = b"PODABKP1"
_KEY_LOCK = threading.Lock()


def backup_key() -> bytes:
    env = os.getenv("PODA_BACKUP_KEY_HEX")
    if env:
        return bytes.fromhex(env)
    with _KEY_LOCK:
        existing = keychain_get(BACKUP_KEYCHAIN_SERVICE, BACKUP_KEYCHAIN_ACCOUNT)
        if existing:
            return bytes.fromhex(existing)
        if any(config.BACKUP_DIR.glob("*.podabkp")):
            raise RuntimeError("Restore the original backup key before opening existing archives")
        fresh = os.urandom(32)
        keychain_set(BACKUP_KEYCHAIN_SERVICE, BACKUP_KEYCHAIN_ACCOUNT, fresh.hex())
        if keychain_get(BACKUP_KEYCHAIN_SERVICE, BACKUP_KEYCHAIN_ACCOUNT) != fresh.hex():
            raise RuntimeError("Unable to verify the saved backup key")
        return fresh


def create_encrypted_backup() -> dict[str, Any]:
    config.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    key = backup_key()
    nonce = os.urandom(12)
    encrypted = encryption_enabled()
    with closing(connect()) as live:
        if encrypted:
            with tempfile.TemporaryDirectory(dir=config.BACKUP_DIR) as tmp:
                path = Path(tmp) / "snapshot.db"
                with closing(_raw_connect(path, _snapshot_key(key, nonce))) as snapshot:
                    live.backup(snapshot)
                if file_is_plaintext(path):
                    raise RuntimeError("Snapshot encryption failed")
                payload = path.read_bytes()
        else:
            with closing(sqlite3.connect(":memory:")) as snapshot:
                live.backup(snapshot)
                payload = snapshot.serialize()
    header = json.dumps({"app": "PODA", "version": config.VERSION, "build": config.BUILD_ID,
                         "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "bytes": len(payload),
                         "snapshot_format": "sqlcipher" if encrypted else "sqlite"}).encode()
    ciphertext = AESGCM(key).encrypt(nonce, payload, header)
    out = config.BACKUP_DIR / f"poda-backup-{stamp}-{uuid.uuid4().hex}.podabkp"
    with tempfile.NamedTemporaryFile(dir=config.BACKUP_DIR, delete=False) as fh:
        partial = Path(fh.name)
        try:
            fh.write(MAGIC + len(header).to_bytes(4, "big") + header + nonce)
            fh.write(ciphertext)
            fh.flush()
            os.fsync(fh.fileno())
        except BaseException:
            fh.close()
            partial.unlink(missing_ok=True)
            raise
    try:
        os.replace(partial, out)
    finally:
        partial.unlink(missing_ok=True)
    return {"created": True, "path": str(out), "bytes": out.stat().st_size,
            "plaintext_bytes": len(payload), "key_storage": f"{STORE_NAME} (PODA.Public.BackupKey)"}


def _snapshot_key(key: bytes, nonce: bytes) -> str:
    return hmac.new(key, b"PODA backup pages v1" + nonce, hashlib.sha256).hexdigest()


def list_backups() -> list[dict[str, Any]]:
    if not config.BACKUP_DIR.exists():
        return []
    out = []
    for p in sorted(config.BACKUP_DIR.glob("*.podabkp"), reverse=True):
        try:
            with open(p, "rb") as fh:
                if fh.read(8) != MAGIC:
                    continue
                hlen = int.from_bytes(fh.read(4), "big")
                if not 0 < hlen <= 4096:
                    continue
                header = json.loads(fh.read(hlen))
            out.append({"filename": p.name, "bytes": p.stat().st_size, **header})
        except Exception:
            continue
    return out


def _read_backup(path: Path):
    with path.open("rb") as fh:
        if fh.read(8) != MAGIC:
            raise ValueError("Not a PODA backup file")
        hlen = int.from_bytes(fh.read(4), "big")
        if not 0 < hlen <= 4096:
            raise ValueError("Invalid backup header")
        header = fh.read(hlen)
        nonce = fh.read(12)
        key = backup_key()
        payload = AESGCM(key).decrypt(nonce, fh.read(), header)
    return json.loads(header), payload, _snapshot_key(key, nonce)


def restore_encrypted_backup(filename: str) -> dict[str, Any]:
    src = config.BACKUP_DIR / Path(filename).name
    header, payload, snapshot_key = _read_backup(src)
    fmt = header.get("snapshot_format", "sqlite")
    if fmt not in {"sqlcipher", "sqlite"} or header.get("bytes") != len(payload):
        raise ValueError("Invalid backup format or length")
    encrypted = encryption_enabled()
    # Stage and migrate the complete candidate before touching the live profile.
    # SQLite online backup commits to the existing database under its writer lock.
    # Open connections and the WAL therefore continue to refer to the same file.
    with tempfile.TemporaryDirectory(dir=config.BACKUP_DIR) as tmp, ExitStack() as stack:
        root = Path(tmp)
        if fmt == "sqlcipher":
            from sqlcipher3 import dbapi2 as sc
            path = root / "encrypted-snapshot.db"
            path.write_bytes(payload)
            reader = stack.enter_context(closing(_raw_connect(path, snapshot_key)))
        elif encrypted:
            # Legacy v1 archives contain plaintext SQLite inside the AES envelope.
            from sqlcipher3 import dbapi2 as sc
            with tempfile.NamedTemporaryFile(dir=root, delete=False) as temporary:
                # SQLCipher's Python driver cannot deserialize a legacy plaintext
                # image in memory. Keep its recovery file private until close.
                temporary.write(payload)
                temporary.flush()
                legacy_path = temporary.name
            reader = stack.enter_context(closing(sc.connect(legacy_path)))
        else:
            reader = stack.enter_context(closing(sqlite3.connect(":memory:")))
            # SQLite's online backup is a complete page image. deserialize()
            # cannot attach a WAL sidecar to an in-memory database.
            if payload.startswith(b"SQLite format 3\0") and payload[18:20] == b"\x02\x02":
                payload = payload[:18] + b"\x01\x01" + payload[20:]
            reader.deserialize(payload)
        if reader.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Backup database integrity check failed")
        if not reader.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='messages'").fetchone():
            raise ValueError("Backup has no PODA message table")
        stage_path = root / "verified.db"
        if (fmt == "sqlcipher") != encrypted:
            # SQLCipher rejects page backups across encrypted/plaintext codecs.
            # Export through its supported logical conversion, then run the
            # migration and final publication with the destination driver.
            stage_key = f"x'{db_key()}'" if encrypted else ""
            reader.execute("ATTACH DATABASE ? AS candidate KEY ?", (str(stage_path), stage_key))
            reader.execute("SELECT sqlcipher_export('candidate')").fetchone()
            reader.execute("DETACH DATABASE candidate")
            staged = stack.enter_context(closing(_raw_connect(stage_path, db_key() if encrypted else None)))
        else:
            staged = stack.enter_context(closing(_raw_connect(stage_path if encrypted else ":memory:",
                                                               db_key() if encrypted else None)))
            reader.backup(staged)
        init_schema(staged)
        if staged.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Backup contains invalid source relationships")
        nodes = staged.execute("SELECT COUNT(*) FROM memory_nodes").fetchone()[0]
        staged.commit()
        observer = stack.enter_context(closing(connect()))
        revision = observer.execute("PRAGMA data_version").fetchone()[0]
        previous = create_encrypted_backup()["path"]
        live = stack.enter_context(closing(connect()))
        pages = staged.execute("PRAGMA page_count").fetchone()[0]
        if pages < 2:
            raise ValueError("Incomplete staged PODA database")
        checked = False

        def check_writer(status, remaining, total):
            nonlocal checked
            # After the first partial step SQLite holds the destination writer
            # lock until commit. Raising here rolls the entire transfer back.
            if status == sqlite3.SQLITE_OK and not checked:
                if observer.execute("PRAGMA data_version").fetchone()[0] != revision:
                    raise RuntimeError("Profile changed during restore. Retry with the current profile.")
                checked = True

        staged.backup(live, pages=max(1, pages // 2), progress=check_writer)
    return {"restored": True, "from": src.name, "previous_database_saved_as": previous,
            "memory_nodes": nodes, "encrypted": not file_is_plaintext(config.DB_PATH)}
