"""Bounded candidate selection for retained semantic-memory projections.

The embedding table remains the source; buckets are rebuildable derived data.
The same Brain vector signature policy is used for events and legacy projections.
"""
import json
from datetime import datetime,timezone
from .vector_index import signatures,BITS
VERSION="single-brain-memory-index-v1"
THRESHOLD=1024

def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS brain_memory_buckets(
       node_id TEXT NOT NULL,model TEXT NOT NULL,band INTEGER NOT NULL,bucket INTEGER NOT NULL,
       PRIMARY KEY(node_id,band))""")
    db.execute("CREATE INDEX IF NOT EXISTS brain_memory_bucket_lookup ON brain_memory_buckets(model,band,bucket,node_id)")
    db.execute("CREATE INDEX IF NOT EXISTS brain_memory_source_lookup ON memory_nodes(source_message_id)")
    db.execute("CREATE INDEX IF NOT EXISTS brain_memory_response_lookup ON memory_nodes(response_message_id)")
    db.execute("CREATE INDEX IF NOT EXISTS brain_memory_recent_lookup ON memory_nodes(node_type,updated_at)")
    for table,event,column in (("memory_embeddings","DELETE","node_id"),("memory_embeddings","UPDATE","node_id"),("memory_nodes","DELETE","id")):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS brain_memory_index_{table}_{event.lower()} AFTER {event} ON {table}
            BEGIN DELETE FROM brain_memory_buckets WHERE node_id=OLD.{column}; END""")
    return bool(db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(VERSION,datetime.now(timezone.utc).isoformat())).rowcount)

def installed(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='brain_memory_buckets'").fetchone())

def large(db):
    return installed(db) and bool(db.execute("SELECT 1 FROM memory_nodes WHERE node_type IN ('memory','surface') LIMIT 1 OFFSET ?",(THRESHOLD,)).fetchone())

def index(db,node,model,v):
    db.execute("DELETE FROM brain_memory_buckets WHERE node_id=?",(node,))
    db.executemany("INSERT INTO brain_memory_buckets VALUES(?,?,?,?)",[(node,model,i,b) for i,b in enumerate(signatures(model,v))])

def backfill(db,limit=128):
    if not installed(db):return 0
    records=db.execute("""SELECT e.node_id,e.model,e.vector_json FROM memory_embeddings e
        JOIN memory_nodes n ON n.id=e.node_id
        WHERE n.node_type IN ('memory','surface') AND NOT EXISTS(
          SELECT 1 FROM brain_memory_buckets b WHERE b.node_id=e.node_id AND b.band=0)
        LIMIT ?""",(max(1,min(512,limit)),)).fetchall()
    for node,model,raw in records:
        try:index(db,node,model,json.loads(raw))
        except (ValueError,TypeError,IndexError):continue
    return len(records)

def candidates(db,model,v,limit=768):
    votes={}
    for i,b in enumerate(signatures(model,v)):
        for probe in [b]+[b^(1<<j) for j in range(BITS)]:
            for (node,) in db.execute("""SELECT b.node_id FROM brain_memory_buckets b
              JOIN memory_nodes n ON n.id=b.node_id
              WHERE b.model=? AND b.band=? AND b.bucket=? AND n.superseded_by IS NULL AND n.valid_until IS NULL
              ORDER BY b.node_id LIMIT 128""",(model,i,probe)):
                votes[node]=votes.get(node,0)+(3 if probe==b else 1)
    return sorted(votes,key=lambda node:(-votes[node],node))[:max(1,min(1536,limit))]

def select_ids(db,query,model,qvec,lexical,evidence,enhanced):
    from . import associative
    ids=list(lexical)[:120]+list(enhanced)[:100]
    if evidence:
        src=json.dumps(list(evidence)[:128])
        ids.extend(r[0] for r in db.execute("""SELECT id FROM memory_nodes WHERE source_message_id IN (SELECT value FROM json_each(?))
           OR response_message_id IN (SELECT value FROM json_each(?)) LIMIT 192""",(src,src)))
    if qvec:ids.extend(candidates(db,model,qvec))
    for kind in ("memory","surface"):
        ids.extend(r[0] for r in db.execute("SELECT id FROM memory_nodes WHERE node_type=? ORDER BY updated_at DESC LIMIT 64",(kind,)))
    ids=list(dict.fromkeys(ids))[:1152]
    if associative.installed(db):
        seeds=associative.seeds_for(db,query,evidence or {})
        seeds.update({"memory:"+node:.65/(1+i*.05) for i,node in enumerate(ids[:48])})
        walk=associative.walk(db,seeds,global_history=True)
        ids.extend(k[7:] for k in walk["scores"] if k.startswith("memory:"))
    parents=db.execute("""SELECT DISTINCT surface_id FROM memory_nodes WHERE id IN (SELECT value FROM json_each(?))
         AND surface_id IS NOT NULL LIMIT 128""",(json.dumps(ids),)).fetchall()
    ids.extend(r[0] for r in parents)
    return list(dict.fromkeys(ids))[:1536]
