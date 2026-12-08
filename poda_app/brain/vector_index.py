"""Encrypted-DB approximate event search, with bounded exact reranking."""
import hashlib
import random
import json
from functools import lru_cache
from datetime import datetime,timezone
VERSION="single-brain-vector-index-v1"
BANDS=8
BITS=12
SAMPLES=24
MAX_CANDIDATES=1536

def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS brain_vector_buckets(
       event_id TEXT NOT NULL REFERENCES brain_event_vectors(event_id) ON DELETE CASCADE,
       model TEXT NOT NULL,band INTEGER NOT NULL,bucket INTEGER NOT NULL,
       PRIMARY KEY(event_id,band))""")
    db.execute("CREATE INDEX IF NOT EXISTS brain_vector_lookup ON brain_vector_buckets(model,band,bucket,event_id)")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_vector_bucket_delete AFTER DELETE ON brain_event_vectors BEGIN
       DELETE FROM brain_vector_buckets WHERE event_id=OLD.event_id; END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_vector_bucket_update AFTER UPDATE OF vector_json,model ON brain_event_vectors BEGIN
       DELETE FROM brain_vector_buckets WHERE event_id=NEW.event_id; END""")
    return bool(db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(VERSION,datetime.now(timezone.utc).isoformat())).rowcount)

@lru_cache(maxsize=8)
def planes(model,dim):
    rng=random.Random(int.from_bytes(hashlib.sha256((VERSION+model+str(dim)).encode()).digest()[:8],"little"))
    return tuple(tuple(tuple((i,1 if rng.getrandbits(1) else -1) for i in rng.sample(range(dim),min(dim,SAMPLES))) for _ in range(BITS)) for _ in range(BANDS))

def signatures(model,v):
    if not v or len(v)>8192:raise ValueError("Invalid vector size")
    return [sum((1<<i) for i,p in enumerate(band) if sum(v[j]*sign for j,sign in p)>=0) for band in planes(model,len(v))]

def index(db,event_id,model,v):
    buckets=signatures(model,v)
    db.execute("DELETE FROM brain_vector_buckets WHERE event_id=?",(event_id,))
    db.executemany("INSERT INTO brain_vector_buckets VALUES(?,?,?,?)",[(event_id,model,i,b) for i,b in enumerate(buckets)])

def backfill(db,limit=128):
    rows=db.execute("""SELECT v.event_id,v.model,v.vector_json FROM brain_event_vectors v
       WHERE NOT EXISTS(SELECT 1 FROM brain_vector_buckets b WHERE b.event_id=v.event_id AND b.band=0)
       LIMIT ?""",(max(1,min(512,int(limit))),)).fetchall()
    for r in rows:index(db,r[0],r[1],json.loads(r[2]))
    return len(rows)

def candidates(db,model,v,session_id,global_history,limit=MAX_CANDIDATES):
    stream="session:"+(session_id or "")
    votes={}
    for i,b in enumerate(signatures(model,v)):
        for probe in [b]+[b^(1<<j) for j in range(BITS)]:
            for r in db.execute("""SELECT x.event_id FROM brain_vector_buckets x
              JOIN brain_events e ON e.id=x.event_id
              WHERE x.model=? AND x.band=? AND x.bucket=? AND e.state!='deleted'
              AND (? OR e.stream_id=?) ORDER BY x.event_id LIMIT 192""",(model,i,probe,int(global_history),stream)):
                votes[r[0]]=votes.get(r[0],0)+(3 if probe==b else 1)
    return sorted(votes,key=lambda id:(-votes[id],id))[:max(1,min(MAX_CANDIDATES,limit))]
