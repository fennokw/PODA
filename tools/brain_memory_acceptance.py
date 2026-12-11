"""Step 12 qualification: actual pinned local embeddings and production memory APIs."""
from contextlib import closing
from pathlib import Path
import argparse,json,os,sys,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

def qualify():
    from poda_app.runtime import db,config
    from poda_app.brain import context,experiences,regions,associative,retrieval
    from poda_app.memory import store
    from poda_app.memory.router import MemoryDraftNode,MemoryCommitRequest,commit_transaction
    sid="synthetic-optics"
    body="Calibrate the laboratory spectrometer with a mercury emission reference."
    a=store.save_message("user",body,session_id=sid,provenance="ordinary-chat",defer_memory=True)
    b=store.save_message("user",body,session_id="synthetic-other-optics",provenance="ordinary-chat",defer_memory=True)
    c=store.save_message("user","Prepare a sourdough loaf and knead the dough.",session_id="synthetic-baking",provenance="ordinary-chat",defer_memory=True)
    assert regions.refresh(64)["processed"]>=3
    with closing(db.connect()) as conn:
        vectors={r[0]:r[1] for r in conn.execute("SELECT event_id,vector_json FROM brain_event_vectors")}
        assert {a,b,c}<=set(vectors)
        members=list(conn.execute("SELECT r.id,r.level,r.anchor_id FROM brain_regions r JOIN brain_region_members m ON r.id=m.region_id WHERE m.node_id=? ORDER BY r.level",("event:"+a,)))
        assert {r[1] for r in members}=={0,1}
        shared=conn.execute("SELECT count(*) FROM brain_region_members a JOIN brain_region_members b ON a.region_id=b.region_id WHERE a.node_id=? AND b.node_id=?",("event:"+a,"event:"+b)).fetchone()[0]
        assert shared>=2
        walk=associative.walk(conn,{"event:"+a:1},sid,False)
        assert "event:"+b not in walk["scores"] and "event:"+c not in walk["scores"]
        assert "event:"+b in associative.walk(conn,{"event:"+a:1},sid,True)["scores"]
        region=members[0][0]
        anchor=members[0][2].split(":",1)[1]
        assert anchor in {a,b}
        with conn:
            regions.rename(conn,region,1,"Locked optics",True)
            experiences.forget(conn,anchor)
            assert not associative.allowed(conn,"region:"+region,sid,True,())
            regions.repair(conn,config.EMBED_MODEL)
        assert tuple(conn.execute("SELECT label,locked,anchor_id FROM brain_regions WHERE id=?",(region,)).fetchone())==("Locked optics",1,"event:"+(b if anchor==a else a))
    with closing(db.connect()) as conn,conn:store.ensure_seed(conn)
    nodes=[
        MemoryDraftNode(id="synthetic-memory-a",title="Spectrometer calibration",summary=body,content=body,x=-150,y=0,z=0),
        MemoryDraftNode(id="synthetic-memory-b",title="Optical bench alignment",summary="Align optics and calibrate the spectrometer.",content="Align optics and calibrate the spectrometer.",x=150,y=0,z=0),
        MemoryDraftNode(id="synthetic-memory-c",title="Sourdough baking",summary="Knead bread dough and proof the loaf.",content="Knead bread dough and proof the loaf.",x=0,y=150,z=0)]
    assert commit_transaction(MemoryCommitRequest(nodes=nodes))["status"]=="committed"
    regions.refresh(64)
    def recall():
        r=retrieval.recall("spectrometer optics calibration",limit=60,depth="deep")
        assert "hybrid" in r["mode"] and r["embedded"]>=3,r["mode"]
        return {i["id"]:i for i in r["results"]}
    def snapshot():
        with closing(db.connect()) as conn:
            return ([tuple(r) for r in conn.execute("SELECT node_id,model,vector_json,text_hash FROM memory_embeddings WHERE node_id LIKE 'synthetic-memory-%' ORDER BY node_id")],
                    [tuple(r) for r in conn.execute("SELECT id,stream_id,sequence_no,previous_event_id FROM brain_events ORDER BY id")],
                    [tuple(r) for r in conn.execute("SELECT region_id,node_id,source_hash FROM brain_region_members WHERE node_id LIKE 'memory:synthetic-memory-%' ORDER BY region_id,node_id")])
    before=recall();snap=snapshot()
    assert len(snap[0])==3
    draft=nodes[1].model_copy(update={"x":-149.0,"y":0.0,"z":0.0})
    assert snapshot()==snap
    discarded=recall()
    assert discarded[draft.id]["factors"]["geometry_cosine"]==before[draft.id]["factors"]["geometry_cosine"]
    assert commit_transaction(MemoryCommitRequest(nodes=[draft]))["position_changes"]==1
    after=recall()
    assert snapshot()==snap,"Geometry changed source embedding, chronology or membership"
    old=before[draft.id]["factors"];new=after[draft.id]["factors"]
    assert new["geometry_cosine"]>old["geometry_cosine"],(old,new)
    assert new["text_cosine"]==old["text_cosine"],(old,new)
    assert after[draft.id]["score"]!=before[draft.id]["score"]
    assert commit_transaction(MemoryCommitRequest(nodes=[nodes[1]]))["position_changes"]==1
    reverted=recall()
    assert reverted[draft.id]["factors"]["geometry_cosine"]==old["geometry_cosine"]
    q="What did we discuss earlier about the spectrometer calibration?"
    result=context.resolve(q,q,sid,classify=False)
    assert anchor not in result.trace()["event_ids"]
    assert (b if anchor==a else a) in result.trace()["event_ids"]
    assert len(result.prompt(3500))<=3500
    return {"region_overlap":shared,"locked_region_repaired":True,"scope_isolation":True,"geometry_before":old["geometry_cosine"],"geometry_after":new["geometry_cosine"],"geometry_reverted":reverted[draft.id]["factors"]["geometry_cosine"],"text_cosine":old["text_cosine"],"recall_score_before":before[draft.id]["score"],"recall_score_after":after[draft.id]["score"],"embeddings_and_chronology_unchanged":True,"embedding_dimensions":len(json.loads(vectors[a])),"forgotten_event_excluded":True}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--prepare",action="store_true");p.add_argument("--report",type=Path,required=True);args=p.parse_args()
    if not os.environ.get("PODA_DATA_DIR") or not os.environ.get("PODA_DB_KEY_HEX"):raise SystemExit("Explicit disposable encrypted profile required")
    from poda_app.runtime import db,config,model_catalog,llama_install,inference
    if config.DB_PATH.exists():raise SystemExit("Qualification requires an empty profile")
    if args.prepare:
        llama_install.install(backend="cpu")
        print("Installed:",model_catalog.install_model(config.EMBED_MODEL)["id"])
        return
    report={"scope":"synthetic encrypted profile, real local pinned embedding model","model":config.EMBED_MODEL,"passed":False}
    start=time.monotonic()
    try:
        assert model_catalog.installed(config.EMBED_MODEL) and llama_install.executable("cpu")
        db.init_database();assert db.sqlcipher_available()
        db.set_setting("llama_settings",json.dumps({**inference.settings(),"backend":"cpu","speculation":"none","threads":4,"context_limit":8192}))
        report["weights_sha256"]=model_catalog.CATALOG[config.EMBED_MODEL].weights.digest
        report["evidence"]=qualify();report["passed"]=True
    except Exception as exc:
        report["error"]=type(exc).__name__+": "+str(exc)
        raise
    finally:
        inference.shutdown()
        report["elapsed_seconds"]=round(time.monotonic()-start,3)
        args.report.write_text(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False))
        print(json.dumps(report,ensure_ascii=False),flush=True)
    if not report["passed"]:raise SystemExit(1)

if __name__=="__main__":main()
