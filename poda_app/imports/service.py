"""Transactional ingestion into the same event store and projections as native chat."""
from contextlib import closing
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import uuid

from ..runtime.db import connect, now_iso, rows, set_setting
from ..memory import store
from ..memory.embedding_jobs import enqueue
from .archive import Conversation, ImportArchiveError, Turn, records
from .profile import derive as derive_profile


def identity(*parts):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "poda:import:" + json.dumps(parts, ensure_ascii=False)))


@dataclass
class ProfileSample:
    title: str
    messages: list


def _append(db, event_id, session, role, text, at, provenance, metadata):
    # messages holds the live payload for a native brain event. The same
    # transactional triggers assign sequence, chronology, lineage and FTS.
    db.execute("""INSERT INTO messages(id,session_id,role,content,created_at,provenance,metadata_json)
        VALUES(?,?,?,?,?,?,?)""",(event_id,session,role,text,at,provenance,json.dumps(metadata)))
    if not db.execute("SELECT 1 FROM brain_events WHERE id=? AND stream_id=?",(event_id,"session:"+session)).fetchone():
        raise RuntimeError("Single Brain event ingestion unavailable")
    node = store.ingest_chat_turn(db,role,text,source_message_id=event_id,created_at=at)
    if node:
        enqueue(db,[node])


def import_file(source, filename, apply_profile, fingerprint=None, cancelled=None):
    def check_cancelled():
        if cancelled is not None and cancelled.is_set():
            raise ImportArchiveError("Import cancelled; no partial memories were committed.")
    check_cancelled()
    if fingerprint is None:
        source.seek(0)
        fingerprint = hashlib.file_digest(source, "sha256").hexdigest()
    stats = {"skipped_non_json_files": 0, "duplicates": 0, "conflicting_versions": 0,
             "undated_turns": 0, "updated": 0}
    stamp = now_iso()
    import_id = str(uuid.uuid4())
    counts = {"messages": 0, "memories": 0}
    providers = set()
    samples = []
    sample_ids = []
    remaining = 120_000
    retired_profile = False
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute("SELECT * FROM llm_imports WHERE fingerprint=?", (fingerprint,)).fetchone()
        if previous:
            return {"status":"already_imported","import_id":previous["id"],"provider":previous["provider"],
                    "conversations":previous["conversation_count"],"memories":previous["memory_count"]}
        # Use the profile database (encrypted whenever the profile is encrypted)
        # as scratch. Rollback, including on process death, removes partial work.
        db.execute("""CREATE TABLE import_pending(ordinal INTEGER PRIMARY KEY,node_key TEXT,source TEXT,
            parent TEXT,role TEXT,body TEXT,at TEXT,updated TEXT)""")
        db.execute("CREATE INDEX import_pending_keys ON import_pending(node_key)")
        db.execute("CREATE TABLE import_seen_streams(id TEXT PRIMARY KEY)")
        for record in records(source, filename, stats):
            check_cancelled()
            if isinstance(record, Turn):
                db.execute("INSERT INTO import_pending(node_key,source,parent,role,body,at,updated) VALUES(?,?,?,?,?,?,?)",
                           (record.key,record.source_id,record.parent,record.role,record.text,record.at,record.updated))
                continue
            assert isinstance(record, Conversation)
            if not db.execute("SELECT 1 FROM import_pending LIMIT 1").fetchone():
                continue
            provider, cid = record.provider, record.source_id
            providers.add(provider)
            legacy = db.execute("""SELECT e.stream_id FROM brain_import_sources i JOIN brain_events e ON e.id=i.event_id
                WHERE provider=? AND conversation=? LIMIT 1""",(provider,cid)).fetchone()
            session = legacy[0].removeprefix("session:") if legacy else "import-" + identity(provider,cid)
            db.execute("INSERT OR IGNORE INTO import_seen_streams VALUES(?)",(session,))
            db.execute("INSERT OR IGNORE INTO chat_discussions(session_id,title,created_at) VALUES(?,?,?)",
                       (session,record.title,record.at or stamp))
            sample = ProfileSample(record.title, [])
            for row in db.execute("SELECT * FROM import_pending ORDER BY coalesce(at,?),ordinal",(record.at or stamp,)):
                check_cancelled()
                sid = row["source"]
                current = db.execute("""SELECT e.id,e.state,e.content,i.source_updated FROM brain_import_sources i
                    JOIN brain_experience_view e ON e.id=i.event_id WHERE provider=? AND conversation=? AND source=?""",
                    (provider,cid,sid)).fetchone()
                if current:
                    if current["state"] == "deleted" or current["content"] == row["body"]:
                        if current["state"] != "deleted" and row["updated"] and row["updated"] > (current["source_updated"] or ""):
                            db.execute("UPDATE brain_import_sources SET source_updated=? WHERE event_id=?", (row["updated"],current["id"]))
                        stats["duplicates"] += 1
                    elif current["state"] == "live" and row["updated"] and row["updated"] > (current["source_updated"] or ""):
                        # Derived profiles are fallible and may contain the old
                        # content. Retire them through the canonical forget path.
                        from ..brain.privacy import forget_event
                        derived = db.execute("SELECT profile_id FROM brain_import_profiles WHERE source_id=?", (current["id"],)).fetchall()
                        for profile_row in derived:
                            forget_event(db, profile_row[0],compact=False)
                            retired_profile = True
                        # The existing revision trigger retains the previous payload.
                        db.execute("UPDATE messages SET content=? WHERE id=?", (row["body"],current["id"]))
                        db.execute("UPDATE brain_import_sources SET source_updated=? WHERE event_id=?", (row["updated"],current["id"]))
                        db.execute("DELETE FROM memory_nodes WHERE source_message_id=? OR response_message_id=?",(current["id"],current["id"]))
                        node = store.ingest_chat_turn(db,row["role"],row["body"],current["id"],row["at"] or stamp)
                        if node:
                            enqueue(db,[node])
                        stats["updated"] += 1
                    else:
                        stats["conflicting_versions"] += 1
                    continue
                eid = identity(provider,cid,sid)
                at = row["at"] or record.at or stamp
                stats["undated_turns"] += int(not row["at"])
                metadata = {"import_id":import_id, "source_message_id":sid, "conversation_id":cid,
                            "conversation_title":record.title, "timestamp_from_provider":bool(row["at"])}
                parent = db.execute("SELECT source FROM import_pending WHERE node_key=? LIMIT 1",(row["parent"],)).fetchone() if row["parent"] else None
                if parent:
                    existing = db.execute("SELECT event_id FROM brain_import_sources WHERE provider=? AND conversation=? AND source=?",
                                          (provider,cid,parent[0])).fetchone()
                    if existing:
                        metadata["reply_to_event_id"] = existing[0]
                _append(db,eid,session,row["role"],row["body"],at,"import:"+provider,metadata)
                db.execute("INSERT INTO brain_import_sources VALUES(?,?,?,?,?)",(provider,cid,sid,eid,row["updated"] or row["at"]))
                counts["messages"] += 1
                counts["memories"] += 1
                if apply_profile and remaining and row["role"] == "user":
                    text = row["body"][:min(remaining,5000)]
                    sample.messages.append(Turn(provider,"",sid,"","user",text,at))
                    sample_ids.append(eid)
                    remaining -= max(len(text),64) if remaining >= max(len(text),64) else remaining
            if sample.messages:
                samples.append(sample)
            db.execute("DELETE FROM import_pending")
        conversations = db.execute("SELECT COUNT(*) FROM import_seen_streams").fetchone()[0]
        db.execute("DROP TABLE import_seen_streams")
        db.execute("DROP TABLE import_pending")
        if not conversations:
            raise ImportArchiveError("No supported conversations or saved memories were found.")
        check_cancelled()
        profile = derive_profile(samples) if samples else {}
        check_cancelled()
        if profile:
            profile_id = identity("profile", fingerprint)
            value = json.dumps(profile,ensure_ascii=False)
            _append(db,profile_id,"import-profiles","assistant",value,stamp,"derived:import-profile",{"import_id":import_id})
            db.executemany("INSERT INTO brain_import_profiles VALUES(?,?)",((profile_id,eid) for eid in sample_ids))
            for key,val in (("brain_import_profile_id", profile_id),("imported_user_profile",value),("imported_user_profile_updated_at",stamp)):
                set_setting(key,val,conn=db)
            counts["memories"] += 1
        check_cancelled()
        if retired_profile:
            # One merge per archive, not one per edited turn in a large export.
            from ..brain.privacy import compact_search_indexes
            compact_search_indexes(db)
            check_cancelled()
        provider = next(iter(providers)) if len(providers)==1 else "mixed"
        db.execute("""INSERT INTO llm_imports(id,provider,source_filename,fingerprint,conversation_count,message_count,
            memory_count,cloud_count,parser_meta_json,created_at) VALUES(?,?,?,?,?,?,?,0,?,?)""",
            (import_id,provider,Path(filename).name[:260],fingerprint,conversations,counts["messages"],counts["memories"],json.dumps(stats),stamp))
    return {"status":"imported","import_id":import_id,"provider":provider,"conversations":conversations,
            **counts,"profile":profile,"clouds":[],"details":stats}


def history():
    with closing(connect()) as db:
        return rows(db,"SELECT id,provider,source_filename,conversation_count,message_count,memory_count,cloud_count,created_at FROM llm_imports ORDER BY created_at DESC")
