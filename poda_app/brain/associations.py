"""Revisioned edits to actual committed cognitive links, not embeddings."""
from datetime import datetime, timezone
from contextlib import closing
import math
import uuid

VERSION="single-brain-associations-v1"
def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS brain_association_revisions(
        id TEXT PRIMARY KEY, link_id TEXT NOT NULL REFERENCES memory_links(id) ON DELETE CASCADE,
        before_weight REAL NOT NULL, after_weight REAL NOT NULL,
        resulting_revision TEXT NOT NULL, created_at TEXT NOT NULL, reverses TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS brain_association_history ON brain_association_revisions(link_id,created_at)")
    return bool(db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(VERSION,datetime.now(timezone.utc).isoformat())).rowcount)

def list_links(db,node_id):
    from .graph import query_rows
    return query_rows(db,"""SELECT l.*,a.title AS source_title,b.title AS target_title
      FROM memory_links l JOIN memory_nodes a ON a.id=l.source_id JOIN memory_nodes b ON b.id=l.target_id
      WHERE l.source_id=? OR l.target_id=? ORDER BY l.strength DESC LIMIT 100""",(node_id,node_id))

def history(db,link_id):
    from .graph import query_rows
    return query_rows(db,"SELECT * FROM brain_association_revisions WHERE link_id=? ORDER BY rowid DESC LIMIT 30",(link_id,))

def commit(db,link_id,expected_revision,weight,reverses=None):
    if not math.isfinite(weight) or not 0<=weight<=1:
        raise ValueError("Weight must be finite and between zero and one")
    link=db.execute("SELECT strength,updated_at,relation FROM memory_links WHERE id=?",(link_id,)).fetchone()
    if not link:
        raise KeyError("Link not found")
    if link[2].casefold() in {"next","geometry_cosine"}:
        raise ValueError("Chronology is immutable; geometry-derived weights must be edited by moving nodes")
    if link[1]!=expected_revision:
        raise ValueError("Link revision changed; discard draft and reload")
    stamp=datetime.now(timezone.utc).isoformat()
    rid=uuid.uuid4().hex
    revision=stamp+"#"+rid
    # Preserve ISO timestamps in the source table. The random audit ID is
    # separate, and the expected timestamp is the compare-and-swap token.
    revision=stamp
    updated=db.execute("UPDATE memory_links SET strength=?,updated_at=? WHERE id=? AND updated_at=?",
                       (weight,revision,link_id,expected_revision))
    if updated.rowcount!=1:
        raise ValueError("Link revision changed")
    db.execute("INSERT INTO brain_association_revisions VALUES(?,?,?,?,?,?,?)",
               (rid,link_id,link[0] if link[0] is not None else .5,weight,revision,stamp,reverses))
    return {"id":rid,"link_id":link_id,"weight":weight,"updated_at":revision}

def rollback(db,revision_id):
    row=db.execute("SELECT link_id,before_weight,resulting_revision FROM brain_association_revisions WHERE id=?",(revision_id,)).fetchone()
    if not row:
        raise KeyError("Revision not found")
    return commit(db,row[0],row[2],row[1],reverses=revision_id)

def call(fn,*args):
    from ..runtime.db import connect
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        return fn(db,*args)
