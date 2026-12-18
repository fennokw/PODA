"""Stable provider identities for imported Single Brain experiences and derived profiles."""
from ..runtime.db import now_iso

VERSION = "single-brain-import-identities-v1"


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS brain_import_sources(
        provider TEXT NOT NULL, conversation TEXT NOT NULL, source TEXT NOT NULL,
        event_id TEXT NOT NULL UNIQUE REFERENCES brain_events(id), source_updated TEXT,
        PRIMARY KEY(provider,conversation,source))""")
    db.execute("""CREATE TABLE IF NOT EXISTS brain_import_profiles(
        profile_id TEXT NOT NULL REFERENCES brain_events(id), source_id TEXT NOT NULL REFERENCES brain_events(id),
        PRIMARY KEY(source_id,profile_id))""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_import_forget_profile AFTER UPDATE OF state ON brain_events
        WHEN NEW.state='deleted' AND OLD.state!='deleted' BEGIN
        DELETE FROM settings WHERE key IN ('imported_user_profile','imported_user_profile_updated_at','brain_import_profile_id')
        AND (SELECT value FROM settings WHERE key='brain_import_profile_id') IN (
            SELECT profile_id FROM brain_import_profiles WHERE source_id=NEW.id UNION SELECT NEW.id);
        UPDATE brain_events SET state='deleted',archived_content=NULL,provenance=NULL
          WHERE id IN (SELECT profile_id FROM brain_import_profiles WHERE source_id=NEW.id);
        DELETE FROM messages WHERE id IN (SELECT profile_id FROM brain_import_profiles WHERE source_id=NEW.id);
        DELETE FROM brain_import_profiles WHERE source_id=NEW.id OR profile_id=NEW.id;
        END""")
    if not db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(VERSION,now_iso())).rowcount:
        return False
    # Old imports used random event IDs. Reuse these live, already indexed
    # events when a user imports a newer export containing the same messages.
    db.execute("""INSERT OR IGNORE INTO brain_import_sources(provider,conversation,source,event_id)
        SELECT substr(m.provenance,8),json_extract(m.metadata_json,'$.conversation_id'),
               json_extract(m.metadata_json,'$.source_message_id'),m.id
        FROM messages m JOIN brain_events e ON e.id=m.id WHERE m.provenance LIKE 'import:%'
        AND json_valid(m.metadata_json) AND json_type(m.metadata_json,'$.conversation_id')='text'
        AND json_type(m.metadata_json,'$.source_message_id')='text' ORDER BY m.rowid""")
    return True
