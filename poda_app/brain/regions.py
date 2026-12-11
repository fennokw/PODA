"""Rebuildable semantic topology over canonical experiences and knowledge.

Online centroid assignment is bounded (64 coarse + 128 fine regions per model).
No conversation IDs or layout coordinates enter clustering. Memberships are
overlapping, and source deletion/edit invalidates derived assignments.
"""
from __future__ import annotations
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import math
import re
import uuid

VERSION="single-brain-regions-v1"
REPAIR_VERSION="single-brain-regions-repair-v2"
SCHEMA=(
    """CREATE TABLE IF NOT EXISTS brain_event_vectors(
        event_id TEXT PRIMARY KEY REFERENCES brain_events(id) ON DELETE CASCADE,
        model TEXT NOT NULL, content_hash TEXT NOT NULL, vector_json TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS brain_regions(
        id TEXT PRIMARY KEY, model TEXT NOT NULL, level INTEGER NOT NULL,
        label TEXT NOT NULL, locked INTEGER NOT NULL DEFAULT 0,
        parent_id TEXT REFERENCES brain_regions(id) ON DELETE SET NULL,
        anchor_id TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1,
        centroid_json TEXT NOT NULL, updated_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS brain_region_members(
        region_id TEXT NOT NULL REFERENCES brain_regions(id) ON DELETE CASCADE,
        node_id TEXT NOT NULL, membership REAL NOT NULL, source_hash TEXT NOT NULL,
        PRIMARY KEY(region_id,node_id))""",
    "CREATE INDEX IF NOT EXISTS brain_region_member_node ON brain_region_members(node_id)",
    """CREATE TRIGGER IF NOT EXISTS brain_region_event_forget AFTER UPDATE OF state ON brain_events
        WHEN NEW.state='deleted' BEGIN
        DELETE FROM brain_region_members WHERE node_id='event:'||NEW.id;
        DELETE FROM brain_event_vectors WHERE event_id=NEW.id;
        UPDATE brain_regions SET anchor_id='',centroid_json='[]',label=CASE WHEN locked=1 THEN label ELSE 'Pending semantic repair' END WHERE anchor_id='event:'||NEW.id;
        END""",
    """CREATE TRIGGER IF NOT EXISTS brain_region_event_edit AFTER UPDATE OF content ON messages WHEN OLD.content IS NOT NEW.content BEGIN
        DELETE FROM brain_region_members WHERE node_id='event:'||NEW.id;
        DELETE FROM brain_event_vectors WHERE event_id=NEW.id;
        UPDATE brain_regions SET anchor_id='',centroid_json='[]',label=CASE WHEN locked=1 THEN label ELSE 'Pending semantic repair' END WHERE anchor_id='event:'||NEW.id;
        END""",
    """CREATE TRIGGER IF NOT EXISTS brain_region_archive_redaction AFTER UPDATE OF archived_content ON brain_events
        WHEN NEW.state='archived' AND NEW.redacted=1 BEGIN
        DELETE FROM brain_region_members WHERE node_id='event:'||NEW.id;
        DELETE FROM brain_event_vectors WHERE event_id=NEW.id;
        UPDATE brain_regions SET anchor_id='',centroid_json='[]',label=CASE WHEN locked=1 THEN label ELSE 'Pending semantic repair' END WHERE anchor_id='event:'||NEW.id;
        END""",
    """CREATE TRIGGER IF NOT EXISTS brain_region_memory_delete AFTER DELETE ON memory_nodes BEGIN
        DELETE FROM brain_region_members WHERE node_id='memory:'||OLD.id;
        UPDATE brain_regions SET anchor_id='',centroid_json='[]',label=CASE WHEN locked=1 THEN label ELSE 'Pending semantic repair' END WHERE anchor_id='memory:'||OLD.id;
        END""",
    """CREATE TRIGGER IF NOT EXISTS brain_region_memory_edit AFTER UPDATE OF title,summary,content ON memory_nodes BEGIN
        DELETE FROM brain_region_members WHERE node_id='memory:'||NEW.id;
        UPDATE brain_regions SET anchor_id='',centroid_json='[]',label=CASE WHEN locked=1 THEN label ELSE 'Pending semantic repair' END WHERE anchor_id='memory:'||NEW.id;
        END""",
)

def install(db):
    migrated=db.execute("SELECT 1 FROM schema_migrations WHERE version=?",(REPAIR_VERSION,)).fetchone()
    if not migrated:
        for name in ("brain_region_event_forget","brain_region_event_edit","brain_region_archive_redaction","brain_region_memory_delete","brain_region_memory_edit"):
            db.execute("DROP TRIGGER IF EXISTS "+name)
    # Lightweight fixtures do not have the full memory schema.
    cols={r[1] for r in db.execute("PRAGMA table_info(memory_nodes)")}
    fields=[c for c in ("title","summary","content","tags_json","reference_triggers") if c in cols]
    for sql in SCHEMA:
        if "brain_region_memory_edit AFTER" in sql:
            sql=sql.replace("UPDATE OF title,summary,content ON memory_nodes BEGIN",
               "UPDATE OF "+",".join(fields)+" ON memory_nodes WHEN "+" OR ".join("OLD."+c+" IS NOT NEW."+c for c in fields)+" BEGIN")
        db.execute(sql)
    db.execute("CREATE INDEX IF NOT EXISTS brain_region_anchor ON brain_regions(anchor_id)")
    for version in (VERSION,REPAIR_VERSION):
        db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",(version,stamp()))
    return not bool(migrated)

def stamp():return datetime.now(timezone.utc).isoformat()

def unit(v):
    v=[float(x) for x in v]
    n=math.sqrt(sum(x*x for x in v))
    if not v or not math.isfinite(n) or n<=1e-12 or len(v)>8192:raise ValueError("Invalid embedding")
    return [x/n for x in v]

def cos(a,b):
    return sum(x*y for x,y in zip(a,b)) if len(a)==len(b) else -1.

def digest(s):return hashlib.sha256(s.encode("utf-8")).hexdigest()

def label(text):
    stop={"this","that","what","with","from","about","have","please","there","would","could","your","their","then","when","will","should","been","were","into","just","also","only","because","using","use","poda"}
    words=Counter(w for w in re.findall(r"[A-Za-z][A-Za-z0-9_-]{3,}",text.lower()) if w not in stop)
    return " / ".join(w for w,_ in words.most_common(4)) or "Unclassified"

def source(db,identifier):
    kind,_,key=identifier.partition(":")
    if kind=="event":
        row=db.execute("SELECT content FROM brain_experience_view WHERE id=? AND state!='deleted'",(key,)).fetchone()
        return row[0] if row else None
    if kind=="memory":
        row=db.execute("SELECT title,summary,content FROM memory_nodes WHERE id=?",(key,)).fetchone()
        return "\n".join(x or "" for x in row) if row else None
    return None

def repair(db,model):
    """Re-anchor pending regions only to a surviving, source-valid member.
    Locked user labels and stable region IDs survive a repair.
    """
    has_memory_vectors=db.execute("SELECT 1 FROM sqlite_master WHERE name='memory_embeddings'").fetchone()
    for region in list(db.execute("SELECT * FROM brain_regions WHERE model=? AND anchor_id='' ORDER BY level,id",(model,))):
        for member in db.execute("SELECT node_id,source_hash FROM brain_region_members WHERE region_id=? ORDER BY membership DESC,node_id LIMIT 64",(region["id"],)):
            identifier=member[0]
            kind,_,key=identifier.partition(":")
            if kind=="event":
                vector=db.execute("SELECT vector_json,content_hash FROM brain_event_vectors WHERE event_id=? AND model=?",(key,model)).fetchone()
                current=source(db,identifier)
                valid=current is not None and vector and vector[1]==digest(current)==member[1]
            elif kind=="memory" and has_memory_vectors:
                vector=db.execute("SELECT v.vector_json,v.text_hash FROM memory_embeddings v JOIN memory_nodes n ON n.id=v.node_id WHERE v.node_id=? AND v.model=? AND n.superseded_by IS NULL AND n.valid_until IS NULL",(key,model)).fetchone()
                current=source(db,identifier)
                valid=current is not None and vector and vector[1]==member[1]
            else:continue
            if not valid:continue
            db.execute("UPDATE brain_regions SET anchor_id=?,centroid_json=?,label=CASE WHEN locked=1 THEN label ELSE ? END,revision=revision+1,updated_at=? WHERE id=?",
                       (identifier,json.dumps(unit(json.loads(vector[0]))),label(current),stamp(),region["id"]))
            break
    db.execute("DELETE FROM brain_regions WHERE locked=0 AND anchor_id=''")
    # Fixtures and older profiles may not have foreign-key cascades enabled.
    db.execute("DELETE FROM brain_region_members WHERE region_id NOT IN (SELECT id FROM brain_regions)")


def assign(db,node_id,model,vector,text,source_hash):
    """Two-level overlapping membership; stable anchor-based region IDs.
    Reassignment changes derived memberships, never original vectors.
    """
    v=unit(vector)
    db.execute("DELETE FROM brain_region_members WHERE node_id=?",(node_id,))
    assigned=[]
    parent=None
    for level,threshold,cap in ((0,.55,64),(1,.76,128)):
        regions=[dict(r) for r in db.execute("SELECT * FROM brain_regions WHERE model=? AND level=? AND anchor_id!=''",(model,level))]
        ranked=sorted(((cos(v,json.loads(r["centroid_json"])),r) for r in regions),key=lambda x:(-x[0],x[1]["id"]))
        matches=[(s,r) for s,r in ranked if s>=threshold][:3]
        if not matches and len(regions)<cap:
            rid=uuid.uuid4().hex
            db.execute("INSERT INTO brain_regions(id,model,level,label,parent_id,anchor_id,centroid_json,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                       (rid,model,level,label(text),parent,node_id,json.dumps(v),stamp()))
            matches=[(1.,{"id":rid})]
        # A genuine outlier remains unassigned rather than being forced into an unrelated cluster.
        for score,r in matches:
            rid=r["id"]
            db.execute("INSERT INTO brain_region_members VALUES(?,?,?,?)",(rid,node_id,max(0.,min(1.,score)),source_hash))
            assigned.append(rid)
        if level==0 and matches:parent=matches[0][1]["id"]
    return assigned

def refresh(limit=16):
    """Local embedding inference outside the DB write transaction; check source
    identity again before committing. Retry unavailable models without losing data."""
    from ..runtime import config,inference
    from ..runtime.db import connect
    from ..security.redact import redact_text
    limit=max(1,min(64,int(limit)))
    model=config.EMBED_MODEL
    with closing(connect()) as db:
        events=[dict(r) for r in db.execute("""SELECT e.id,e.content FROM brain_experience_view e
            LEFT JOIN brain_event_vectors v ON v.event_id=e.id AND v.model=?
            WHERE e.state!='deleted' AND e.content IS NOT NULL AND v.event_id IS NULL
            ORDER BY e.recorded_at DESC LIMIT ?""",(model,limit))]
        memories=[dict(r) for r in db.execute("""SELECT n.id,n.title,n.summary,n.content,v.vector_json,v.text_hash
            FROM memory_nodes n JOIN memory_embeddings v ON v.node_id=n.id AND v.model=?
            WHERE n.node_type IN ('memory','surface') AND n.superseded_by IS NULL AND n.valid_until IS NULL
            AND NOT EXISTS(SELECT 1 FROM brain_region_members m WHERE m.node_id='memory:'||n.id AND m.source_hash=v.text_hash)
            ORDER BY n.updated_at DESC LIMIT ?""",(model,limit))]
    texts=[redact_text(e["content"])[:12000] for e in events]
    vectors=inference.embed(texts,model=model) if texts else []
    if len(vectors)!=len(events):raise ValueError("Embedding count mismatch")
    count=0
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        repair(db,model)
        for e,v in zip(events,vectors):
            current=source(db,"event:"+e["id"])
            if current!=e["content"]:continue
            v=unit(v);h=digest(current)
            db.execute("INSERT OR REPLACE INTO brain_event_vectors VALUES(?,?,?,?)",(e["id"],model,h,json.dumps(v)))
            from . import vector_index
            vector_index.index(db,e["id"],model,v)
            assign(db,"event:"+e["id"],model,v,redact_text(current),h);count+=1
        for m in memories:
            identifier="memory:"+m["id"]
            current=source(db,identifier)
            expected="\n".join(m[k] or "" for k in ("title","summary","content"))
            latest=db.execute("SELECT text_hash FROM memory_embeddings WHERE node_id=? AND model=?",(m["id"],model)).fetchone()
            if current!=expected or not latest or latest[0]!=m["text_hash"]:continue
            assign(db,identifier,model,json.loads(m["vector_json"]),redact_text(current),m["text_hash"]);count+=1
        # Regions invalidated before this migration can leave valid cached
        # event vectors without memberships. Reuse the vectors, never fabricate.
        for row in list(db.execute("""SELECT v.event_id,v.vector_json,v.content_hash,e.content
            FROM brain_event_vectors v JOIN brain_experience_view e ON e.id=v.event_id
            WHERE v.model=? AND e.state!='deleted' AND NOT EXISTS(
                SELECT 1 FROM brain_region_members m WHERE m.node_id='event:'||v.event_id)
            ORDER BY e.sequence_no LIMIT ?""",(model,limit))):
            if row[3] is not None and digest(row[3])==row[2]:
                assign(db,"event:"+row[0],model,json.loads(row[1]),redact_text(row[3]),row[2]);count+=1
        from . import vector_index
        vector_index.backfill(db,128)
        db.execute("DELETE FROM brain_regions WHERE locked=0 AND NOT EXISTS(SELECT 1 FROM brain_region_members m WHERE m.region_id=brain_regions.id)")
    return {"processed":count,"model":model}

def neighbors(db,node_ids,limit=96):
    """Source-linked semantic neighborhood; caller enforces eligibility/scope."""
    if not node_ids:return []
    marks=",".join("?" for _ in node_ids)
    return [dict(r) for r in db.execute(f"""SELECT a.node_id AS src,b.node_id AS dst,
        MAX(a.membership*b.membership) AS weight FROM brain_region_members a
        JOIN brain_region_members b ON b.region_id=a.region_id JOIN brain_regions r ON r.id=a.region_id
        WHERE r.anchor_id!='' AND a.node_id IN ({marks}) AND a.node_id!=b.node_id
        GROUP BY a.node_id,b.node_id ORDER BY weight DESC,src,dst LIMIT ?""",(*node_ids,limit))]

def list_regions(db):
    return [dict(r) for r in db.execute("""SELECT r.id,r.label,r.level,r.parent_id,r.locked,r.revision,r.anchor_id,r.model,
        (SELECT COUNT(*) FROM brain_region_members m WHERE m.region_id=r.id) AS members
        FROM brain_regions r WHERE r.anchor_id!='' ORDER BY level,label LIMIT 192""")]

def rename(db,rid,revision,name,locked):
    if not name.strip() or len(name)>120:raise ValueError("Invalid region label")
    if db.execute("UPDATE brain_regions SET label=?,locked=?,revision=revision+1,updated_at=? WHERE id=? AND revision=?",
                  (name.strip(),int(locked),stamp(),rid,revision)).rowcount!=1:raise ValueError("Region revision changed")


def semantic_hits(db,query_vector,model,session_id,global_history=False,limit=20):
    """Indexed approximate candidate generation, exact cosine reranking."""
    q=unit(query_vector)
    found=[]
    from . import vector_index
    indexed=db.execute("SELECT 1 FROM sqlite_master WHERE name='brain_vector_buckets'").fetchone()
    ids=vector_index.candidates(db,model,q,session_id,global_history) if indexed else []
    for row in db.execute("""WITH candidates(id) AS (
        SELECT value FROM json_each(?) UNION
        SELECT event_id FROM (SELECT event_id FROM brain_event_vectors WHERE model=? ORDER BY rowid DESC LIMIT 256)
        ) SELECT e.*,v.vector_json FROM candidates c
        JOIN brain_event_vectors v ON v.event_id=c.id JOIN brain_experience_view e ON e.id=c.id
        WHERE v.model=? AND e.state!='deleted' AND e.content IS NOT NULL
          AND (? OR e.stream_id=?) LIMIT 1792""",(json.dumps(ids),model,model,int(global_history),"session:"+(session_id or ""))):
        item=dict(row)
        try:score=cos(q,unit(json.loads(item.pop("vector_json"))))
        except (ValueError,TypeError):continue
        if score>=.40:found.append((score,item))
    found.sort(key=lambda x:(-x[0],x[1]["id"]))
    return [(s,r) for s,r in found[:max(1,min(40,limit))]]

def projection(db,nodes):
    """Read-only 3D overlay of canonical memberships, separate from layout edits."""
    from collections import defaultdict
    coordinates={"memory:"+n["id"]:[float(n.get(k) or 0) for k in ("x","y","z")] for n in nodes}
    by_region=defaultdict(list);members=defaultdict(list)
    for r in db.execute("SELECT region_id,node_id,membership FROM brain_region_members"):
        members[r[0]].append(r[1])
        if r[1] in coordinates:by_region[r[0]].append(coordinates[r[1]])
    result=[]
    for r in list_regions(db):
        points=by_region[r["id"]]
        if points:
            center=[sum(p[i] for p in points)/len(points) for i in range(3)]
            radius=max(12.,min(220.,max(math.dist(p,center) for p in points)+12.))
        else:
            # No legacy display positions exist: deterministic semantic projection,
            # not a claim that 3D distance exactly represents high-dimensional cosine.
            v=json.loads(db.execute("SELECT centroid_json FROM brain_regions WHERE id=?",(r["id"],)).fetchone()[0])
            center=[sum(x*(1 if hashlib.sha256(f"{axis}:{i}".encode()).digest()[0]&1 else -1) for i,x in enumerate(v))*45 for axis in range(3)]
            radius=18.
        result.append({**r,"title":r["label"],"x":center[0],"y":center[1],"z":center[2],"radius":radius,"node_type":"brain_region",
                       "member_ids":members[r["id"]][:100]})
    return result[:192]
