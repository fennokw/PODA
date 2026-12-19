"""Audit imported source deletion, reimport and logical residue in a fresh encrypted profile."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sys
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[1]


def scan(conn, marker):
    """Look for an exact synthetic canary in *all* readable logical table values."""
    found = []
    for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
        for row in conn.execute('SELECT * FROM "' + table.replace('"', '""') + '"'):
            if any(marker in (v if isinstance(v, bytes) else v.encode() if isinstance(v, str) else b"") for v in row):
                found.append(table)
                break
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT))
    with tempfile.TemporaryDirectory(prefix="poda-import-privacy-") as directory:
        os.environ.update(PODA_DATA_DIR=directory, PODA_DB_KEY_HEX=os.urandom(32).hex(),
                          PODA_DB_ENCRYPTION="required", PODA_BACKUP_DIR=str(Path(directory) / "backups"))
        from fastapi.testclient import TestClient
        from poda_app.main import app
        from poda_app.runtime import db, config
        from poda_app.imports.service import identity
        from poda_app.brain import graph
        marker = "zebravoidera" + uuid.uuid4().hex
        conversation = {"uuid": "privacy-audit", "name": "Synthetic import", "chat_messages": [
            {"uuid": "delete", "sender": "human", "text": f"My synthetic preference is {marker}.", "created_at": "2020-01-01"},
            {"uuid": "keep", "sender": "human", "text": "Unrelated retained message", "created_at": "2020-01-02"}]}
        url = "/imports/llm-export?filename=conversations.json&apply_profile=false"
        eid = identity("claude", "privacy-audit", "delete")
        with TestClient(app, base_url=f"http://127.0.0.1:{config.PORT}") as client:
            client.get("/").raise_for_status()
            imported = client.post(url, json=[conversation])
            imported.raise_for_status()
            with closing(db.connect()) as conn:
                before = scan(conn, marker.encode())
                assert before and graph.lexical(conn, marker, "fresh", global_history=True)
            forgot = client.post("/brain/events/" + eid + "/forget", json={"confirm": True})
            forgot.raise_for_status()
            conversation["chat_messages"].append({"uuid": "later", "sender": "human", "text": "New unrelated message", "created_at": "2020-01-03"})
            reimported = client.post(url, json=[conversation])
            reimported.raise_for_status()
            with closing(db.connect()) as conn:
                after = scan(conn, marker.encode())
                state, content = conn.execute("SELECT state,content FROM brain_experience_view WHERE id=?", (eid,)).fetchone()
                assert not graph.lexical(conn, marker, "fresh", global_history=True)
                assert state == "deleted" and content is None
                assert reimported.json()["messages"] == 1 and reimported.json()["details"]["duplicates"] == 2
            plaintext_files = []
            for path in Path(directory).rglob("*"):
                if path.is_file() and marker.encode() in path.read_bytes():
                    plaintext_files.append(str(path.relative_to(directory)))
            report = {"before": before, "after": after, "plaintext_files": plaintext_files,
                      "forgot": forgot.json(), "reimported": reimported.json(), "source_state": state,
                      "scope": "Logical SQL values and plaintext bytes of a disposable encrypted imported profile. Not guaranteed physical erasure, backups, or every external store."}
            args.report.write_text(json.dumps(report, indent=2) + "\n")
            assert not after and not plaintext_files, report
            print("PASS deleted import canary absent from all readable logical tables and plaintext profile files")


if __name__ == "__main__":
    main()
