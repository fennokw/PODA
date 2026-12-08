#!/usr/bin/env python3
"""Synthetic paired event candidate benchmark, not an LLM or Mac benchmark.

Run from repository root: python tools/brain_retrieval_benchmark.py
Requires only stdlib. Same generated vectors and queries for both paths:
previous recent-4096 vector policy vs actual indexed candidate generator.
Measures known-source top-1 recovery, candidate coverage, latency and DB size.
Never opens PODA's production database.
"""
import argparse,json,math,random,sqlite3,statistics,time,sys,platform
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from poda_app.brain import vector_index

def unit(v):
    norm=math.sqrt(sum(x*x for x in v))
    return [x/norm for x in v]

def top(q,items):
    return max(items,key=lambda item:sum(a*b for a,b in zip(q,item[1])),default=(None,[]))[0]

def summary(times):
    return {"median_ms":round(statistics.median(times),3),"p95_ms":round(sorted(times)[max(0,math.ceil(len(times)*.95)-1)],3)}

def run(sizes,dim=64,queries=24):
    db=sqlite3.connect(":memory:")
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript("""CREATE TABLE schema_migrations(version TEXT PRIMARY KEY,applied_at TEXT);
    CREATE TABLE brain_events(id TEXT PRIMARY KEY,stream_id TEXT,state TEXT);
    CREATE TABLE brain_event_vectors(event_id TEXT PRIMARY KEY,model TEXT,vector_json TEXT);""")
    db.commit()
    vector_index.install(db);db.commit()
    rng=random.Random(721);all_vectors=[]
    model="synthetic-64" if dim==64 else "synthetic-"+str(dim)
    for size in sizes:
        started=time.perf_counter()
        prior=len(all_vectors)
        for i in range(prior,size):
            v=unit([rng.gauss(0,1) for _ in range(dim)])
            key=f"{i:08d}"
            all_vectors.append(v)
            db.execute("INSERT INTO brain_events VALUES(?,'session:bench','live')",(key,))
            db.execute("INSERT INTO brain_event_vectors VALUES(?,?,?)",(key,model,json.dumps(v,separators=(",",":"))))
            vector_index.index(db,key,model,v)
        db.commit()
        build_s=time.perf_counter()-started
        targets=random.Random(size+41).sample(range(size),min(queries,size))
        # Include earliest retained sources, deliberately outside the old recent window at scale.
        targets[:min(4,len(targets))]=list(range(min(4,len(targets))))
        baseline_times=[];index_times=[];before=after=covered=0;candidate_counts=[]
        for i in targets:
            expected=f"{i:08d}"
            q=unit([x+rng.gauss(0,.008) for x in all_vectors[i]])
            started=time.perf_counter()
            recent=[(key,json.loads(raw)) for key,raw in db.execute("SELECT event_id,vector_json FROM brain_event_vectors ORDER BY rowid DESC LIMIT 4096")]
            before+=top(q,recent)==expected
            baseline_times.append((time.perf_counter()-started)*1000)
            started=time.perf_counter()
            ids=vector_index.candidates(db,model,q,"bench",False)
            # Runtime also includes 256 recent entries during migration.
            ids=set(ids)|{f"{j:08d}" for j in range(max(0,size-256),size)}
            covered+=expected in ids;candidate_counts.append(len(ids))
            rows=db.execute("SELECT event_id,vector_json FROM brain_event_vectors WHERE event_id IN (SELECT value FROM json_each(?))",(json.dumps(sorted(ids)),))
            after+=top(q,((key,json.loads(raw)) for key,raw in rows))==expected
            index_times.append((time.perf_counter()-started)*1000)
        pages=db.execute("PRAGMA page_count").fetchone()[0]
        page_size=db.execute("PRAGMA page_size").fetchone()[0]
        yield {"nodes":size,"queries":len(targets),"dimensions":dim,"incremental_build_s":round(build_s,3),
               "baseline_top1":before,"indexed_top1":after,"candidate_coverage":covered,
               "mean_candidate_count":round(statistics.mean(candidate_counts),1),
               "baseline":summary(baseline_times),"indexed":summary(index_times),"sqlite_mib":round(pages*page_size/1048576,2)}
    db.close()

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--sizes",type=int,nargs="+",default=[1000,10000,100000]);p.add_argument("--dim",type=int,default=64);p.add_argument("--queries",type=int,default=24)
    a=p.parse_args()
    if any(n<1 or n>100000 for n in a.sizes) or sorted(set(a.sizes))!=a.sizes or not 16<=a.dim<=256 or not 1<=a.queries<=100:raise SystemExit("Invalid synthetic workload")
    print(json.dumps({"host":platform.platform(),"python":platform.python_version(),"scope":"synthetic normalized vectors; in-memory SQLite; no model inference"}),flush=True)
    for result in run(a.sizes,a.dim,a.queries):print(json.dumps(result),flush=True)
