"""Step 12 regression gates, against the canonical experience/context path."""
import unittest
from datetime import datetime, timezone
from test_brain_context_unit import ContextTests as Fixture
from poda_app.brain import context, graph, experiences, lineage, regions, associative, associations


class UnifiedMemoryTests(unittest.TestCase):
    def setUp(self):
        self.f=Fixture()
        self.f.setUp()
        self.addCleanup(self.f.tearDown)
        self.db=self.f.db

    def test_complete_paginated_retained_chronology_and_revisions(self):
        lineage.install(self.db)
        gold=[]
        for i in range(407):
            key=f"e{i:04d}"
            body=f"exact retained text {i}\n  "
            self.f.msg(key,body,role="assistant" if i%2 else "user")
            gold.append((key,body))
        self.f.msg("unrelated","other stream",session="other")
        self.db.execute("UPDATE messages SET content='edited body' WHERE id='e0010'")
        self.assertEqual(lineage.revisions(self.db,"e0010")[0]["content"],gold[10][1])
        gold[10]=("e0010","edited body")
        ids=[f"e{i:04d}" for i in range(0,407,3)]
        experiences.archive_before_prune(self.db,ids,lambda s:s)
        self.db.executemany("DELETE FROM messages WHERE id=?",[(i,) for i in ids])
        pages=[];before=None
        while True:
            page=experiences.stream(self.db,"s",before=before,limit=37)
            if not page:break
            pages=page+pages
            before=page[0]["sequence_no"]
        self.assertEqual([(r["id"],r["content"]) for r in pages],gold)
        self.assertEqual([r["sequence_no"] for r in pages],list(range(1,408)))
        for i,row in enumerate(pages):
            self.assertEqual(row["previous_event_id"],gold[i-1][0] if i else None)
            self.assertEqual(row["next_event_id"],gold[i+1][0] if i+1<len(gold) else None)
        experiences.forget(self.db,"e0010")
        self.assertEqual(lineage.revisions(self.db,"e0010"),[])
        page=experiences.stream(self.db,"s",before=12,limit=2)
        self.assertIsNone(page[-1]["content"])
        self.assertEqual(page[-1]["state"],"deleted")

    def test_utc_order_and_temporal_prompt_isolation(self):
        self.f.msg("utc-first","earliest",session="other",at="2026-12-06T20:00:00+05:00")
        self.f.msg("utc-later","latest",session="other",at="2026-12-06T16:00:00Z")
        self.f.msg("out","OUT_OF_SCOPE",at="2026-12-07T15:00:00Z")
        self.db.execute("INSERT INTO agent_proposals VALUES(?,?,?,?,?,?)",("p","s","interrupted","2026-12-07",'{"message":"OUT_OF_SCOPE"}',"[]"))
        q="What did we work on 2026-12-06?"
        scope=graph.temporal_scope(q,datetime(2026,12,8,tzinfo=timezone.utc))
        self.assertEqual([r["id"] for r in graph.lexical(self.db,q,"s",scope=scope,global_history=True)],["utc-later","utc-first"])
        r=context.resolve_db(self.db,q,q,"s",now=datetime(2026,12,8,tzinfo=timezone.utc))
        self.assertEqual({e["id"] for e in r.evidence},{"utc-later","utc-first"})
        self.assertFalse(r.objectives)
        self.assertFalse(r.semantic_enabled)
        r.references=[{"source":"test","id":"test","text":"OUT_OF_SCOPE"}]
        self.assertNotIn("OUT_OF_SCOPE",r.prompt(recalled={"results":[{"id":"m","summary":"OUT_OF_SCOPE"}]},skill_notes="OUT_OF_SCOPE"))
        self.assertFalse(r.recall(lambda *a,**k:self.fail("out-of-scope semantic provider invoked"))["results"])

    def test_ambiguous_anchor_and_invalid_date_never_fall_back(self):
        self.f.msg("a","Explain physics",at="2026-12-06T10:00:00Z")
        self.f.msg("b","Explain physics again",at="2026-12-06T11:00:00Z")
        self.f.msg("c","Unrelated current history")
        for q in ["What did we do before I asked about physics?","What did we do on 2026-02-30?"]:
            r=context.resolve_db(self.db,q,q,"s")
            self.assertTrue(r.temporal_error)
            self.assertTrue(r.unresolved_references)
            self.assertFalse(r.evidence)
            self.assertFalse(r.semantic_enabled)

    def test_budget_for_every_small_limit(self):
        self.f.msg("a","History "+"🧠"*800)
        r=context.resolve_db(self.db,"History","History","s")
        for n in [0,1,25,100,110,150,200,300,500,1000,3500]:
            prompt=r.prompt(n)
            self.assertLessEqual(len(prompt),n)
            self.assertEqual(r.prompt_budget["characters"],len(prompt))

    def test_committed_association_weight_and_rollback(self):
        # Exercise the same transaction implementation exposed by Brain API.
        self.db.execute("ALTER TABLE memory_links ADD COLUMN id TEXT")
        self.db.execute("ALTER TABLE memory_links ADD COLUMN updated_at TEXT")
        self.db.execute("CREATE UNIQUE INDEX link_id ON memory_links(id)")
        associations.install(self.db)
        self.db.executemany("INSERT INTO memory_links VALUES(?,?,?,?,?,?)",[("a","b","associated",.1,"ab","v0"),("a","c","associated",.9,"ac","v0")])
        def score():return graph.semantic_activation(self.db,{"a":1.,"b":.05,"c":.05})
        before=score()
        self.assertEqual(before,score()) # no mutation for an uncommitted draft
        rev=associations.commit(self.db,"ab","v0",.99)
        after=score()
        self.assertGreater(after["b"],before["b"])
        self.assertLess(after["c"],before["c"])
        with self.assertRaises(ValueError):associations.commit(self.db,"ab","v0",.5)
        associations.rollback(self.db,rev["id"])
        self.assertEqual(score(),before)

    def test_region_parent_edges_and_existence(self):
        regions.install(self.db)
        self.f.msg("a","Optics test")
        members=regions.assign(self.db,"event:a","test",[1,0,0],"Optics test","hash")
        coarse,fine=members
        edges=associative.adjacent(self.db,"region:"+fine)
        self.assertTrue(any(a=="region:"+fine and b=="region:"+coarse and rel=="SUBREGION" for a,b,rel,w in edges))
        self.assertTrue(associative.allowed(self.db,"region:"+coarse,"s",False,()))
        self.assertFalse(associative.allowed(self.db,"region:missing","s",False,()))

    def test_historical_version_as_of_and_exact_reply_parent(self):
        import json
        lineage.install(self.db)
        self.f.msg("june","Address was Cedar Street",at="2026-06-01T15:00:00Z")
        self.f.msg("other","Another request")
        self.db.execute("INSERT INTO messages VALUES(?,?,?,?,?,?,?)",
            ("answer","s","assistant","Cedar Street answer","2026-06-01T15:01:00Z","chat",json.dumps({"reply_to_event_id":"june"})))
        self.assertEqual(tuple(self.db.execute("SELECT child_id,parent_id,kind FROM brain_event_relations").fetchone()),("answer","june","REPLY_TO"))
        self.db.execute("UPDATE messages SET content='Address is Birch Avenue' WHERE id='june'")
        self.db.execute("UPDATE brain_event_versions SET recorded_at='2026-07-01T12:00:00Z' WHERE event_id='june'")
        q="What address did we discuss as of 2026-06?"
        r=context.resolve_db(self.db,q,q,"s",now=datetime(2026,12,8,tzinfo=timezone.utc))
        self.assertIn("Cedar Street",r.prompt())
        self.assertNotIn("Birch Avenue",r.prompt())
        q="What address did we discuss as of 2026-07?"
        self.assertIn("Birch Avenue",context.resolve_db(self.db,q,q,"s").prompt())
        experiences.forget(self.db,"june")
        self.assertEqual(self.db.execute("SELECT count(*) FROM brain_event_version_fts").fetchone()[0],0)

    def test_region_anchor_repair_keeps_locked_label(self):
        import json
        regions.install(self.db)
        for key in ("anchor","survivor"):
            self.f.msg(key,"Optics laboratory")
            h=regions.digest("Optics laboratory")
            self.db.execute("INSERT INTO brain_event_vectors VALUES(?,?,?,?)",(key,"test",h,json.dumps([1,0,0])))
            assigned=regions.assign(self.db,"event:"+key,"test",[1,0,0],"Optics laboratory",h)
        coarse=assigned[0]
        regions.rename(self.db,coarse,1,"My optics region",True)
        experiences.forget(self.db,"anchor")
        self.assertFalse(associative.allowed(self.db,"region:"+coarse,"s",False,()))
        regions.repair(self.db,"test")
        row=self.db.execute("SELECT label,locked,anchor_id FROM brain_regions WHERE id=?",(coarse,)).fetchone()
        self.assertEqual(tuple(row),("My optics region",1,"event:survivor"))
        self.assertTrue(associative.allowed(self.db,"region:"+coarse,"s",False,()))

    def test_same_timestamp_relative_anchor_uses_exact_sequence(self):
        self.f.msg("prior","Long preceding work",at="2026-06-01T09:00:00Z")
        self.f.msg("tied","Earlier at the same timestamp",at="2026-06-05T12:00:00Z")
        self.f.msg("anchor","Question about quartz",at="2026-06-05T12:00:00Z")
        self.f.msg("after","Later at the same timestamp",at="2026-06-05T12:00:00Z")
        self.f.msg("cross","Unrelated stream",session="other",at="2026-06-04T12:00:00Z")
        q="What did we work on before I asked about quartz?"
        r=context.resolve_db(self.db,q,q,"s")
        self.assertEqual(set(r.trace()["event_ids"]),{"prior","tied"})
        self.assertEqual(r.temporal_anchor_sequence,3)
        self.assertEqual(graph.temporal_scope("as of June 2026",datetime(2026,12,8,tzinfo=timezone.utc))[1],"2026-07-01T00:00:00+00:00")

    def test_fts_identity_survives_vacuum_and_version_deletion(self):
        lineage.install(self.db)
        for i in range(12):self.f.msg(str(i),"original word_"+str(i))
        self.db.execute("UPDATE messages SET content='revised alpha' WHERE id='3'")
        self.db.execute("UPDATE messages SET content='revised beta' WHERE id='5'")
        experiences.forget(self.db,"3")
        self.db.commit()
        self.db.execute("VACUUM")
        self.db.execute("UPDATE messages SET content='unique delta' WHERE id='5'")
        self.assertEqual([r["id"] for r in graph.lexical(self.db,"delta","s")],["5"])
        self.assertFalse(graph.lexical(self.db,"beta","s"))
        experiences.forget(self.db,"5")
        self.assertEqual(self.db.execute("SELECT count(*) FROM brain_event_version_fts").fetchone()[0],0)
        self.assertFalse(graph.lexical(self.db,"delta","s"))
        self.assertEqual(self.db.execute("SELECT count(*) FROM brain_experience_fts").fetchone()[0],10)

    def test_cross_stream_branch_backfill_and_ingestion_no_cycles(self):
        import json
        lineage.install(self.db)
        self.f.msg("root","Original request",session="parent")
        self.f.msg("later","Original later message",session="parent")
        # The child has sequence 1, while its explicit parent has sequence 2.
        self.db.execute("INSERT INTO messages VALUES(?,?,?,?,?,?,?)",
            ("fork","child","user","Alternative","2026-12-06T15:00:00Z","chat",json.dumps({"branched_from_event_id":"later"})))
        relation=lambda: [tuple(r) for r in self.db.execute("SELECT child_id,parent_id,kind FROM brain_event_relations ORDER BY child_id")]
        self.assertEqual(relation(),[("fork","later","BRANCHED_FROM")])
        self.assertIsNone(experiences.stream(self.db,"child")[0]["previous_event_id"])
        # Metadata on a second event must not establish cross-stream replies or cycles.
        self.db.execute("UPDATE messages SET metadata_json=? WHERE id='later'",(json.dumps({"branched_from_event_id":"fork"}),))
        self.db.execute("INSERT INTO messages VALUES(?,?,?,?,?,?,?)",
            ("bad-reply","third","assistant","Not a reply","2026-12-06T15:00:00Z","chat",json.dumps({"reply_to_event_id":"root"})))
        self.assertEqual(relation(),[("fork","later","BRANCHED_FROM")])
        self.f.msg("descendant","Later child turn",session="child")
        self.db.execute("UPDATE messages SET metadata_json=? WHERE id='root'",(json.dumps({"branched_from_event_id":"descendant"}),))
        self.assertEqual(relation(),[("fork","later","BRANCHED_FROM")])
        self.db.execute("UPDATE messages SET metadata_json=NULL WHERE id='root'")
        # Recreate the prior migration state and prove the upgrade repairs its omission.
        self.db.execute("UPDATE messages SET metadata_json=NULL WHERE id='later'")
        self.db.execute("DELETE FROM brain_event_relations WHERE child_id='fork'")
        self.db.execute("DELETE FROM schema_migrations WHERE version=?",(lineage.BRANCH_VERSION,))
        self.assertTrue(lineage.install(self.db))
        self.assertEqual(relation(),[("fork","later","BRANCHED_FROM")])
        self.assertFalse(lineage.install(self.db))
        self.assertEqual(relation(),[("fork","later","BRANCHED_FROM")])

    def test_explicit_branch_source_version_scope_and_deletion(self):
        lineage.install(self.db)
        self.f.msg("first","Prior text",session="parent")
        self.f.msg("source","Selected original text",session="parent",role="assistant")
        self.f.msg("future","AFTER_BRANCH_ANCHOR",session="parent")
        origin=lineage.create_branch(self.db,"source","child","2026-12-06T16:00:00Z")
        self.assertEqual(origin["source_sequence"],2)
        with self.assertRaises(ValueError):lineage.create_branch(self.db,"source","parent")
        self.db.execute("UPDATE messages SET content='Later edited source' WHERE id='source'")
        r=context.resolve_db(self.db,"Explain this","Explain this","child")
        self.assertEqual([e["id"] for e in r.branch_evidence],["source","first"])
        self.assertIn("Selected original text",r.prompt())
        self.assertNotIn("Later edited source",r.prompt())
        self.assertNotIn("AFTER_BRANCH_ANCHOR",r.prompt())
        self.assertFalse(r.user_turns)
        self.assertFalse(r.objectives)
        self.assertFalse(context.resolve_db(self.db,"Explain this","Explain this","child",use_memory=False).branch_evidence)
        self.assertFalse(context.resolve_db(self.db,"Explain this","Explain this","child",ephemeral=True).branch_evidence)
        self.f.msg("new","New instruction",session="child")
        self.assertEqual(lineage.parent_relations(self.db,["new"])["new"][0]["parent_id"],"source")
        self.f.msg("next","Followup",session="child")
        self.assertEqual(lineage.parent_relations(self.db,["next"]),{})
        self.assertEqual([e["id"] for e in experiences.stream(self.db,"parent")],["first","source","future"])
        self.assertEqual([e["id"] for e in experiences.stream(self.db,"child")],["new","next"])
        experiences.forget(self.db,"source")
        self.assertFalse(lineage.branch_evidence(self.db,"child"))
        self.assertEqual(lineage.branch_origin(self.db,"child")["source_state"],"deleted")
        self.assertEqual(lineage.parent_relations(self.db,["new"])["new"][0]["parent_state"],"deleted")
        with self.assertRaises(KeyError):lineage.create_branch(self.db,"source","invalid")

    def test_branch_source_exact_current_revision_under_clock_tie(self):
        lineage.install(self.db)
        self.f.msg("source","Original text",session="parent")
        self.db.execute("UPDATE messages SET content='Current corrected text' WHERE id='source'")
        self.db.execute("UPDATE brain_event_versions SET recorded_at='2026-12-06T16:00:00Z' WHERE event_id='source'")
        origin=lineage.create_branch(self.db,"source","child","2026-12-06T16:00:00Z")
        self.assertEqual(origin["source_revision"],2)
        self.assertEqual(lineage.branch_evidence(self.db,"child")[0]["content"],"Current corrected text")
        self.db.execute("UPDATE messages SET content='Edited after branch' WHERE id='source'")
        self.assertEqual(lineage.branch_evidence(self.db,"child")[0]["content"],"Current corrected text")

    def test_upgrade_replaces_old_trigger_and_rejects_existing_indirect_cycle(self):
        import json
        lineage.install(self.db)
        self.f.msg("a","Original",session="parent")
        lineage.create_branch(self.db,"a","child")
        self.f.msg("b","Branch first",session="child")
        self.f.msg("c","Branch second",session="child")
        # Simulate a malformed relation accepted by the earlier development
        # trigger, then upgrade without discarding the real explicit branch.
        self.db.execute("INSERT INTO brain_event_relations VALUES('a','c','BRANCHED_FROM')")
        self.db.execute("DROP TRIGGER brain_relation_metadata")
        self.db.execute("CREATE TRIGGER brain_relation_metadata AFTER UPDATE OF metadata_json ON messages BEGIN SELECT 1; END")
        self.db.execute("DELETE FROM schema_migrations WHERE version=?",(lineage.BRANCH_VERSION,))
        self.db.execute("INSERT INTO schema_migrations VALUES('single-brain-cross-stream-branches-v4','2026-12-12')")
        self.assertTrue(lineage.install(self.db))
        self.assertEqual([tuple(r) for r in self.db.execute("SELECT child_id,parent_id,kind FROM brain_event_relations")],
                         [("b","a","BRANCHED_FROM")])
        self.assertEqual(tuple(self.db.execute("SELECT child_id,parent_id,reason FROM brain_lineage_rejections").fetchone()),
                         ("a","c","invalid or cyclic source ancestry"))
        self.db.execute("UPDATE messages SET metadata_json=? WHERE id='a'",(json.dumps({"branched_from_event_id":"c"}),))
        self.assertEqual(self.db.execute("SELECT count(*) FROM brain_event_relations").fetchone()[0],1)
        self.assertFalse(lineage.install(self.db))
        self.assertEqual(self.db.execute("SELECT count(*) FROM brain_lineage_rejections").fetchone()[0],1)

if __name__=="__main__":unittest.main()
