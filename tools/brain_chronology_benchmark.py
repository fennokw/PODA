"""Measured canonical storage/pagination gate, isolated synthetic profile."""
import json
import sqlite3
import time
import sys
from pathlib import Path
sys.path[:0]=[str(Path(__file__).resolve().parents[1]/"tests"),str(Path(__file__).resolve().parents[1])]
from test_brain_context_unit import ContextTests
from poda_app.brain import experiences,graph,context,lineage

def main():
    f=ContextTests()
    f.setUp()
    db=f.db
    lineage.install(db)
    n=100000
    start=time.perf_counter()
    with db:
        db.executemany("INSERT INTO messages VALUES(?,?,?,?,?,?,?)",
            ((f"e{i:06d}",f"s{i%4}","user" if i%2==0 else "assistant",f"unique_{i:06d} body\n  ","2026-06-01T12:00:00Z","chat",None) for i in range(n)))
    ingest=time.perf_counter()-start
    start=time.perf_counter()
    ids=[f"e{i:06d}" for i in range(0,n,100)]
    with db:
        experiences.archive_before_prune(db,ids,lambda s:s)
        db.executemany("DELETE FROM messages WHERE id=?",((i,) for i in ids))
    archive=time.perf_counter()-start
    count=0
    start=time.perf_counter()
    for stream in range(4):
        before=None
        expected=n//4
        while True:
            page=experiences.stream(db,f"s{stream}",before=before,limit=200)
            if not page:break
            for r in reversed(page):
                i=(expected-1)*4+stream
                assert r["sequence_no"]==expected and r["id"]==f"e{i:06d}"
                assert r["content"]==f"unique_{i:06d} body\n  "
                assert r["previous_event_id"]==(f"e{i-4:06d}" if expected>1 else None)
                assert r["next_event_id"]==(f"e{i+4:06d}" if expected<n//4 else None)
                count+=1
                expected-=1
            before=page[0]["sequence_no"]
        assert expected==0
    seconds=time.perf_counter()-start
    assert count==n
    assert db.execute("SELECT count(*) FROM brain_experience_fts").fetchone()[0]==n
    assert graph.lexical(db,"unique_000000","s0")[0]["id"]=="e000000"
    resolution=context.resolve_db(db,"unique_000000","unique_000000","s0")
    assert "e000000" in resolution.trace()["event_ids"]
    assert len(resolution.prompt(3500))<=3500
    print(json.dumps({"events":n,"exact_reconstruction":count,"archived":len(ids),"ingest_seconds":round(ingest,3),"archive_seconds":round(archive,3),"pagination_seconds":round(seconds,3),"sqlite_bytes":db.execute("PRAGMA page_count").fetchone()[0]*db.execute("PRAGMA page_size").fetchone()[0],"earliest_recalled":True}))
    f.tearDown()

if __name__=="__main__":main()
