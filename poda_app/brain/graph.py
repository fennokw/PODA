"""One logical graph over existing encrypted source records.

Experience bodies, memory nodes, proposal checkpoints and receipts retain their
original authoritative tables. Views are read-only projections, not copies.
The FTS index is rebuildable; it has no independent write API.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

VERSION = "single-brain-context-v1"
FTS_VERSION = "single-brain-context-fts-stable-v3"
SCHEMA = (
    """CREATE VIEW IF NOT EXISTS brain_experience_view AS
       SELECT b.id,b.stream_id,b.sequence_no,b.previous_event_id,b.occurred_at,b.recorded_at,b.role,
              b.completion_state,b.state,b.provenance,b.redacted,
              CASE WHEN b.state='archived' THEN b.archived_content WHEN b.state='live' THEN m.content END AS content
       FROM brain_events b LEFT JOIN messages m ON m.id=b.id""",
    """CREATE TABLE IF NOT EXISTS brain_fts_keys(search_id INTEGER PRIMARY KEY,event_id TEXT UNIQUE NOT NULL REFERENCES brain_events(id) ON DELETE CASCADE)""",
    """CREATE VIRTUAL TABLE IF NOT EXISTS brain_experience_fts USING fts5(event_id UNINDEXED, content, tokenize='unicode61')""",
    """CREATE TRIGGER IF NOT EXISTS brain_fts_insert AFTER INSERT ON brain_events WHEN NEW.state='live' BEGIN
       INSERT OR IGNORE INTO brain_fts_keys(event_id) VALUES(NEW.id);
       INSERT INTO brain_experience_fts(rowid,event_id,content)
          SELECT k.search_id,m.id,m.content FROM messages m JOIN brain_fts_keys k ON k.event_id=m.id WHERE m.id=NEW.id;
       END""",
    """CREATE TRIGGER IF NOT EXISTS brain_fts_state AFTER UPDATE OF state,archived_content ON brain_events BEGIN
       INSERT OR IGNORE INTO brain_fts_keys(event_id) VALUES(NEW.id);
       DELETE FROM brain_experience_fts WHERE rowid=(SELECT search_id FROM brain_fts_keys WHERE event_id=NEW.id);
       INSERT INTO brain_experience_fts(rowid,event_id,content)
          SELECT k.search_id,e.id,e.content FROM brain_experience_view e JOIN brain_fts_keys k ON k.event_id=e.id
          WHERE e.id=NEW.id AND e.state!='deleted' AND e.content IS NOT NULL;
       END""",
    """CREATE TRIGGER IF NOT EXISTS brain_fts_update AFTER UPDATE OF content ON messages
       WHEN OLD.content IS NOT NEW.content AND EXISTS(SELECT 1 FROM brain_events WHERE id=NEW.id AND state='live') BEGIN
       DELETE FROM brain_experience_fts WHERE rowid=(SELECT search_id FROM brain_fts_keys WHERE event_id=NEW.id);
       INSERT INTO brain_experience_fts(rowid,event_id,content)
          SELECT k.search_id,e.id,e.content FROM brain_fts_keys k JOIN brain_experience_view e ON e.id=k.event_id WHERE e.id=NEW.id AND e.state='live';
       END""",
    """CREATE VIEW IF NOT EXISTS brain_node_view AS
       SELECT 'event:'||id AS node_id,'experience' AS kind,role AS label,occurred_at AS created_at,
              CASE WHEN role='user' THEN 'user_statement' ELSE 'assistant_output' END AS trust
          FROM brain_events WHERE state!='deleted'
       UNION ALL SELECT 'memory:'||id,CASE WHEN node_type IN ('root','domain','surface') THEN 'region' ELSE 'knowledge' END,
              title,created_at,'legacy_memory' FROM memory_nodes
       UNION ALL SELECT 'objective:'||id,'objective_checkpoint',status,created_at,'proposal'
          FROM agent_proposals
       UNION ALL SELECT 'receipt:'||id,'observation',tool,started_at,outcome FROM action_receipts""",
    """CREATE VIEW IF NOT EXISTS brain_edge_view AS
       SELECT 'event:'||previous_event_id AS src,'event:'||id AS dst,'NEXT' AS kind,1.0 AS weight
         FROM brain_events WHERE previous_event_id IS NOT NULL
       UNION ALL SELECT 'memory:'||source_id,'memory:'||target_id,relation,COALESCE(strength,0.5)
         FROM memory_links
       UNION ALL SELECT 'memory:'||id,'event:'||source_message_id,'EVIDENCED_BY',1.0
         FROM memory_nodes WHERE source_message_id IS NOT NULL
       UNION ALL SELECT 'memory:'||id,'event:'||response_message_id,'EVIDENCED_BY',1.0
         FROM memory_nodes WHERE response_message_id IS NOT NULL
       UNION ALL SELECT 'objective:'||id,'objective:'||json_extract(plan_json,'$.continuation_of'),'CONTINUES',1.0
         FROM agent_proposals WHERE json_valid(plan_json) AND json_extract(plan_json,'$.continuation_of') IS NOT NULL
       UNION ALL SELECT 'objective:'||p.id,'receipt:'||r.value,'EVIDENCED_BY',1.0
         FROM agent_proposals p JOIN json_each(CASE WHEN json_valid(p.receipt_ids_json) THEN p.receipt_ids_json ELSE '[]' END) r""",
    "CREATE INDEX IF NOT EXISTS brain_source_response ON memory_nodes(response_message_id)",
)

def install(db):
    migrated=db.execute("SELECT 1 FROM schema_migrations WHERE version=?", (FTS_VERSION,)).fetchone()
    if not migrated:
        for name in ("brain_fts_insert","brain_fts_state","brain_fts_update","brain_archive_insert"):
            db.execute("DROP TRIGGER IF EXISTS "+name)
    for stmt in SCHEMA:
        db.execute(stmt)
    db.execute("CREATE INDEX IF NOT EXISTS brain_event_utc ON brain_events(julianday(occurred_at))")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_archive_insert AFTER INSERT ON brain_events WHEN NEW.state='archived' BEGIN
        INSERT OR IGNORE INTO brain_fts_keys(event_id) VALUES(NEW.id);
        INSERT INTO brain_experience_fts(rowid,event_id,content) SELECT search_id,NEW.id,NEW.archived_content FROM brain_fts_keys WHERE event_id=NEW.id; END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS brain_fts_physical_delete BEFORE DELETE ON brain_events BEGIN
        DELETE FROM brain_experience_fts WHERE rowid=(SELECT search_id FROM brain_fts_keys WHERE event_id=OLD.id);
        DELETE FROM brain_fts_keys WHERE event_id=OLD.id; END""")
    if migrated:
        return False
    db.execute("INSERT OR IGNORE INTO brain_fts_keys(event_id) SELECT id FROM brain_events")
    db.execute("DELETE FROM brain_experience_fts")
    db.execute("""INSERT INTO brain_experience_fts(rowid,event_id,content)
         SELECT k.search_id,e.id,e.content FROM brain_fts_keys k JOIN brain_experience_view e ON e.id=k.event_id
         WHERE e.state!='deleted' AND e.content IS NOT NULL""")
    stamp=datetime.now(timezone.utc).isoformat()
    db.executemany("INSERT OR IGNORE INTO schema_migrations VALUES (?,?)",[(VERSION,stamp),("single-brain-context-fts-rowid-v2",stamp),(FTS_VERSION,stamp)])
    return True


def query_rows(db, sql, args=()):
    return [dict(r) for r in db.execute(sql,args).fetchall()]


def recent(db, session_id, exclude=None, limit=24, role=None):
    if not session_id:
        return []
    return query_rows(db, """SELECT * FROM brain_experience_view
        WHERE stream_id=? AND state!='deleted' AND content IS NOT NULL
        AND (? IS NULL OR id!=?) AND (? IS NULL OR role=?)
        ORDER BY sequence_no DESC LIMIT ?""",
        ("session:"+session_id,exclude,exclude,role,role,max(1,min(200,limit))))


def temporal_scope(text, now=None, zone=None):
    """Half-open UTC range anchored to explicit local time. Ambiguous dates are not guessed."""
    now = now or datetime.now().astimezone()
    local = now.astimezone(ZoneInfo(zone)) if zone else now.astimezone()
    # A supplied aware clock is also a useful explicit anchor for tests.
    if zone is None and now.tzinfo is not None:
        local = now
    day=local.date()
    low=text.casefold()
    def interval(first,last):
        start=datetime.combine(first,datetime.min.time(),tzinfo=local.tzinfo)
        end=datetime.combine(last,datetime.min.time(),tzinfo=local.tzinfo)
        return [start.astimezone(timezone.utc).isoformat(),end.astimezone(timezone.utc).isoformat()]
    if re.search(r"\bas of\b",low):
        match=re.search(r"\bas of\s+(\d{4}-\d{2}-\d{2}|\d{4}-\d{2})\b",low)
        named=re.search(r"\bas of\s+(january|february|march|april|may|june|july|august|september|october|november|december)\s+(\d{4})\b",low)
        if not match and not named:
            return None
        try:
            if named:
                date=datetime.strptime(named[1]+" "+named[2],"%B %Y").date()
                end=(date.replace(day=28)+timedelta(days=4)).replace(day=1)
            else:
                value=match[1]
                date=datetime.strptime(value,"%Y-%m-%d" if len(value)==10 else "%Y-%m").date()
                end=date+timedelta(days=1) if len(value)==10 else (date.replace(day=28)+timedelta(days=4)).replace(day=1)
            return ["0001-01-01T00:00:00+00:00",interval(date,end)[1]]
        except (ValueError,OverflowError):
            return None
    if match:=re.search(r"\b(?:from|between)\s+(\d{4}-\d{2}-\d{2})\s+(?:to|through|and)\s+(\d{4}-\d{2}-\d{2})\b",low):
        try:
            first,last=(datetime.strptime(x,"%Y-%m-%d").date() for x in match.groups())
            if first>last or (last-first).days>366:return None
            return interval(first,last+timedelta(days=1))
        except ValueError:return None
    if match:=re.search(r"\b(\d{1,2}|one|two|three|four) weeks? ago\b",low):
        words={"one":1,"two":2,"three":3,"four":4}
        count=words.get(match[1],int(match[1]) if match[1].isdigit() else 0)
        if not 1<=count<=52:return None
        first=day-timedelta(days=day.weekday()+7*count)
        return interval(first,first+timedelta(days=7))
    if re.search(r"\blast week\b",low):
        day-=timedelta(days=day.weekday()+7)
        start=datetime.combine(day,datetime.min.time(),tzinfo=local.tzinfo)
        end=start+timedelta(days=7)
        return [start.astimezone(timezone.utc).isoformat(),end.astimezone(timezone.utc).isoformat()]
    if re.search(r"\byesterday\b",low):
        day-=timedelta(days=1)
    elif match:=re.search(r"\blast (monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",low):
        target=("monday","tuesday","wednesday","thursday","friday","saturday","sunday").index(match[1])
        day-=timedelta(days=(day.weekday()-target)%7 or 7)
    elif match:=re.search(r"\b(\d{4}-\d{2}-\d{2})\b",low):
        try:
            day=datetime.strptime(match[1],"%Y-%m-%d").date()
        except ValueError:
            return None
    else:
        return None
    start=datetime.combine(day,datetime.min.time(),tzinfo=local.tzinfo)
    end=datetime.combine(day+timedelta(days=1),datetime.min.time(),tzinfo=local.tzinfo)
    return [start.astimezone(timezone.utc).isoformat(),end.astimezone(timezone.utc).isoformat()]


ANCHOR_QUERY=re.compile(r"\bbefore i asked (?:you )?about\s+(.+?)[?.!]*$",re.I)
DATE_QUERY=re.compile(r"\b(?:as of|\d{4}-\d{2}-\d{2}|(?:\d{1,2}|one|two|three|four) weeks? ago|last week|yesterday|last (?:monday|tuesday|wednesday|thursday|friday|saturday|sunday))\b",re.I)


def anchor_record(db,text,session_id,exclude=None):
    """Resolve a unique earlier user event. Ambiguous matches are not guessed."""
    match=ANCHOR_QUERY.search(text)
    if not match or not session_id:return None
    tokens=list(dict.fromkeys(re.findall(r"[A-Za-z0-9_]{3,}",match[1].casefold())))[:12]
    if not tokens:return None
    expr=" AND ".join('"'+t+'"' for t in tokens)
    anchors=query_rows(db,"""SELECT e.* FROM brain_experience_fts f
      JOIN brain_experience_view e ON e.id=f.event_id
      WHERE brain_experience_fts MATCH ? AND e.role='user' AND e.stream_id=?
      AND e.state!='deleted' AND (? IS NULL OR e.id!=?) AND trim(e.content)!=trim(?) LIMIT 2""",(expr,"session:"+session_id,exclude,exclude,text))
    return anchors[0] if len(anchors)==1 else None


def anchor_scope(db,text,session_id,exclude=None,*,anchor=None):
    anchor=anchor if anchor is not None else anchor_record(db,text,session_id,exclude)
    if not anchor:return None
    try:end=datetime.fromisoformat(anchor["occurred_at"].replace("Z","+00:00"))
    except (TypeError,ValueError):return None
    if end.tzinfo is None:return None
    return ["0001-01-01T00:00:00+00:00",end.astimezone(timezone.utc).isoformat()]


def historical_content(db, rows, scope):
    """Use the version replaced at or after the exclusive historical cutoff."""
    if not scope or not db.execute("SELECT 1 FROM sqlite_master WHERE name='brain_event_versions'").fetchone():
        return rows
    for row in rows:
        if row.get("redacted"):
            continue
        old=db.execute("""SELECT revision,content,recorded_at FROM brain_event_versions
            WHERE event_id=? AND julianday(recorded_at)>=julianday(?) ORDER BY revision LIMIT 1""",
            (row["id"],scope[1])).fetchone()
        if old:
            row["content"]=old[1]
            row["historical_revision"]=old[0]
            row["revision_replaced_at"]=old[2]
    return rows


def lexical(db,text,session_id,exclude=None,scope=None,global_history=False,limit=40,*,anchor_sequence=None,allowed_streams=()):
    limit=max(1,min(100,limit))
    stream="session:"+session_id if session_id else ""
    if anchor_sequence is not None:
        return historical_content(db,query_rows(db,"""SELECT * FROM brain_experience_view
            WHERE stream_id=? AND sequence_no<? AND state!='deleted' AND content IS NOT NULL
            AND (? IS NULL OR id!=?) ORDER BY sequence_no DESC LIMIT ?""",
            (stream,anchor_sequence,exclude,exclude,limit)),scope)
    if scope:
        # julianday handles both Z and offsets in legacy timestamp records.
        rows=query_rows(db,"""SELECT * FROM brain_experience_view
            WHERE state!='deleted' AND content IS NOT NULL AND (? IS NULL OR id!=?)
            AND (? OR stream_id=?) AND julianday(occurred_at)>=julianday(?) AND julianday(occurred_at)<julianday(?)
            ORDER BY julianday(occurred_at) DESC, stream_id, sequence_no DESC LIMIT ?""",(exclude,exclude,int(global_history),stream,*scope,limit))
        if re.search(r"\bas of\b",text,re.I):
            terms=list(dict.fromkeys(re.findall(r"[A-Za-z_]{3,}",text.lower())))
            terms=[t for t in terms if t not in {"what","when","where","that","which","was","were","the","have","from","remember","recall","please","did","had","been"}][:12]
            if terms:
                expr=" OR ".join('"'+t+'"' for t in terms)
                candidates=query_rows(db,"""SELECT e.* FROM brain_experience_fts f JOIN brain_experience_view e ON e.id=f.event_id
                    WHERE brain_experience_fts MATCH ? AND e.state!='deleted' AND e.content IS NOT NULL
                      AND (? IS NULL OR e.id!=?) AND (? OR e.stream_id=?)
                      AND julianday(e.occurred_at)>=julianday(?) AND julianday(e.occurred_at)<julianday(?)
                    ORDER BY bm25(brain_experience_fts),julianday(e.occurred_at) DESC LIMIT ?""",
                    (expr,exclude,exclude,int(global_history),stream,*scope,limit))
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='brain_event_version_fts'").fetchone():
                    candidates+=query_rows(db,"""SELECT e.* FROM brain_event_version_fts f JOIN brain_experience_view e ON e.id=f.event_id
                        WHERE brain_event_version_fts MATCH ? AND e.state!='deleted' AND e.redacted=0
                        AND (? IS NULL OR e.id!=?) AND (? OR e.stream_id=?)
                        AND julianday(e.occurred_at)>=julianday(?) AND julianday(e.occurred_at)<julianday(?)
                        ORDER BY bm25(brain_event_version_fts) LIMIT ?""",(expr,exclude,exclude,int(global_history),stream,*scope,limit))
                if candidates:
                    rows=list({r["id"]:r for r in candidates+rows}.values())[:limit]
        return historical_content(db,rows,scope)
    # Common grammar and output-only directions are not subject evidence.
    # In particular a remembered "reply only with the label" must not be
    # retrieved for every unrelated request that contains "the" or "word".
    stop=set("""what that with from this please were have about your there thing doing would could
        the and for are was has had who when where which how why did does can may should
        its his her him hers our ours their theirs them they yours myself yourself itself
        themselves ourselves these those some any each every all both such
        reply return answer respond output only just give tell copy exact exactly one single
        word words number digit digits string punctuation lowercase uppercase without following
        other text explanation preserving case""".split())
    terms=list(dict.fromkeys(t for t in re.findall(r"[a-zA-Z0-9_]{3,}",text.lower()) if t not in stop))[:20]
    if not terms:
        return []
    expr=" OR ".join('"'+t+'"' for t in terms)
    return query_rows(db,"""SELECT e.*,bm25(brain_experience_fts) AS lexical_rank
       FROM brain_experience_fts JOIN brain_experience_view e ON e.id=brain_experience_fts.event_id
       WHERE brain_experience_fts MATCH ? AND e.state!='deleted' AND (? IS NULL OR e.id!=?)
         AND (? OR e.stream_id=? OR e.stream_id IN (SELECT value FROM json_each(?))) ORDER BY lexical_rank LIMIT ?""",
        (expr,exclude,exclude,int(global_history),stream,__import__('json').dumps(sorted(allowed_streams)),limit))


def activate(seeds, adjacency, *, hops=3, damping=.65, max_nodes=128):
    """Bounded personalized PageRank over a sparse relation-aware neighborhood."""
    seeds={k:float(v) for k,v in seeds.items() if v>0}
    seeds=dict(sorted(seeds.items(),key=lambda x:(-x[1],x[0]))[:max_nodes])
    total=sum(seeds.values())
    if not total:
        return {}
    initial={k:v/total for k,v in seeds.items()}
    active=dict(initial)
    for _ in range(max(0,min(hops,5))):
        nxt={k:(1-damping)*v for k,v in initial.items()}
        dangling=0.
        for src,value in active.items():
            targets=[(dst,float(w)) for dst,w in adjacency.get(src,()) if w>0][:24]
            denom=sum(w for _,w in targets)
            if not denom:
                dangling+=value
                continue
            for dst,w in targets:
                nxt[dst]=nxt.get(dst,0.)+damping*value*w/denom
        for k,v in initial.items():
            nxt[k]=nxt.get(k,0.)+damping*dangling*v
        active=dict(sorted(nxt.items(),key=lambda x:(-x[1],x[0]))[:max_nodes])
    return active


def experience_neighborhood(db,seeds,session_id,exclude,global_history=False,scope=None,*,anchor_sequence=None,allowed_streams=()):
    """Chronology expansion, including exact neighboring turns; never cross streams implicitly."""
    stream="session:"+(session_id or "")
    found={r["id"]:r for r in seeds}
    frontier=list(found)
    adjacency={}
    for _ in range(2):
        if not frontier:
            break
        marks=",".join("?" for _ in frontier)
        nearby=query_rows(db,f"""SELECT * FROM brain_experience_view
             WHERE state!='deleted' AND content IS NOT NULL AND (? IS NULL OR id!=?)
               AND (? OR stream_id=? OR stream_id IN (SELECT value FROM json_each(?)))
               AND (id IN (SELECT previous_event_id FROM brain_events WHERE id IN ({marks}))
                    OR previous_event_id IN ({marks})) LIMIT 128""",
             (exclude,exclude,int(global_history),stream,__import__('json').dumps(sorted(allowed_streams)),*frontier,*frontier))
        new=[]
        for r in historical_content(db,nearby,scope):
            if anchor_sequence is not None:
                if r["stream_id"]!=stream or r["sequence_no"]>=anchor_sequence:continue
            elif scope:
                try:
                    at=datetime.fromisoformat(r["occurred_at"].replace("Z","+00:00"))
                    if at.tzinfo is None:at=at.replace(tzinfo=timezone.utc)
                    if not datetime.fromisoformat(scope[0]) <= at < datetime.fromisoformat(scope[1]):
                        continue
                except (TypeError,ValueError):
                    continue
            if r["id"] not in found and len(found)<128:
                found[r["id"]]=r
                new.append(r["id"])
        frontier=new
    for r in found.values():
        prev=r["previous_event_id"]
        if prev in found and found[prev]["stream_id"]==r["stream_id"]:
            adjacency.setdefault(prev,[]).append((r["id"],.8))
            adjacency.setdefault(r["id"],[]).append((prev,1.))
    return found,adjacency


def semantic_activation(db, scores):
    """Propagate the existing semantic seed scores through actual committed links.
    Only rerank candidates already eligible under legacy trust/validity filters.
    """
    ids=list(scores)[:256]
    if not ids:
        return {}
    ids_set=set(ids)
    marks=",".join("?" for _ in ids)
    links=query_rows(db,f"""SELECT source_id,target_id,relation,strength FROM memory_links
          WHERE source_id IN ({marks}) AND target_id IN ({marks}) LIMIT 4096""",(*ids,*ids))
    adjacency={}
    for link in links:
        a,b=link["source_id"],link["target_id"]
        if a==b or a not in ids_set or b not in ids_set or link["relation"].casefold() in {"inhibits","contradicts","supersedes"}:
            continue
        w=max(0.,min(1.,float(link["strength"] or 0)))
        if w:
            adjacency.setdefault(a,[]).append((b,w))
            adjacency.setdefault(b,[]).append((a,w*.7))
    return activate(scores,adjacency)
