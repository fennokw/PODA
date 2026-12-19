"""Dependency-free tests for the shared context engine using synthetic sources."""
import sqlite3
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo
from poda_app.brain import experiences,graph,context

class ContextTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.row_factory=sqlite3.Row
        for stmt in [
            "CREATE TABLE schema_migrations(version TEXT PRIMARY KEY, applied_at TEXT)",
            "CREATE TABLE messages(id TEXT PRIMARY KEY, session_id TEXT, role TEXT, content TEXT, created_at TEXT, provenance TEXT, metadata_json TEXT)",
            "CREATE TABLE memory_nodes(id TEXT PRIMARY KEY,node_type TEXT,title TEXT,created_at TEXT,source_message_id TEXT,response_message_id TEXT)",
            "CREATE TABLE memory_links(source_id TEXT,target_id TEXT,relation TEXT,strength REAL)",
            "CREATE TABLE agent_proposals(id TEXT PRIMARY KEY,session_id TEXT,status TEXT,created_at TEXT,plan_json TEXT,receipt_ids_json TEXT)",
            "CREATE TABLE action_receipts(id TEXT PRIMARY KEY,session_id TEXT,tool TEXT,outcome TEXT,verification TEXT,started_at TEXT)"
        ]:
            self.db.execute(stmt)
        experiences.install(self.db)
        graph.install(self.db)

    def tearDown(self):
        self.db.close()

    def msg(self,id,body,session="s",role="user",at="2026-12-06T15:00:00+00:00"):
        self.db.execute("INSERT INTO messages VALUES(?,?,?,?,?,?,?)",(id,session,role,body,at,"ordinary-chat",None))

    def test_archive_retrieved_and_current_excluded(self):
        self.msg("a","Use the custom launcher")
        self.msg("b","Unrelated question",role="assistant")
        experiences.archive_before_prune(self.db,["a"],lambda x:x)
        self.db.execute("DELETE FROM messages WHERE id='a'")
        self.msg("q","Use the custom launcher again")
        result=context.resolve_db(self.db,"Use the custom launcher again","Use the custom launcher again","s",request_id="q")
        self.assertIn("a",result.trace()["event_ids"])
        self.assertIn("b",result.trace()["event_ids"])
        self.assertNotIn("q",result.trace()["event_ids"])
        self.assertIn("Use the custom launcher",result.prompt())
        self.assertEqual(result.user_turns,["Use the custom launcher"])

    def test_history_date_without_keywords_and_stream_scope(self):
        self.msg("old","Prepared presentation",session="other")
        self.msg("now","Today unrelated",at="2026-12-07T15:00:00+00:00")
        now=datetime(2026,12,7,12,tzinfo=ZoneInfo("America/New_York"))
        result=context.resolve_db(self.db,"what did we work on yesterday?","what did we work on yesterday?","s",now=now)
        self.assertEqual(result.trace()["event_ids"],["old"])
        self.assertFalse(result.semantic_enabled)
        normal=context.resolve_db(self.db,"presentation","presentation","s")
        self.assertNotIn("old",normal.trace()["event_ids"])
        scheduled=context.resolve_db(self.db,"what did we work on yesterday?","what did we work on yesterday?","s",ephemeral=True,now=now)
        self.assertFalse(scheduled.evidence)

    def test_project_scope_recall_and_neighbor_expansion(self):
        self.db.execute("CREATE TABLE pm_chat_folders(session_id TEXT PRIMARY KEY, project_id TEXT)")
        self.db.executemany("INSERT INTO pm_chat_folders VALUES (?,?)", [("s","p"),("related","p"),("other","q")])
        self.msg("project_fact","The launcher uses a cobalt identifier",session="related")
        self.msg("project_reply","Confirmed the identifier",session="related",role="assistant")
        self.msg("unrelated_fact","The launcher uses a crimson identifier",session="other")
        result=context.resolve_db(self.db,"launcher identifier","launcher identifier","s")
        ids=result.trace()["event_ids"]
        self.assertIn("project_fact",ids)
        self.assertIn("project_reply",ids)
        self.assertNotIn("unrelated_fact",ids)
        self.db.execute("UPDATE pm_chat_folders SET project_id='q' WHERE session_id='related'")
        result=context.resolve_db(self.db,"launcher identifier","launcher identifier","s")
        self.assertNotIn("project_fact",result.trace()["event_ids"])

    def test_deletion_and_fts_idempotence(self):
        self.msg("a","distinctive keyword")
        self.assertFalse(graph.install(self.db))
        self.assertEqual(len(graph.lexical(self.db,"distinctive","s")),1)
        experiences.archive_before_prune(self.db,["a"],lambda x:x)
        self.db.execute("DELETE FROM messages WHERE id='a'")
        self.assertEqual(len(graph.lexical(self.db,"distinctive","s")),1)
        experiences.forget(self.db,"a")
        self.assertFalse(graph.lexical(self.db,"distinctive","s"))
        self.assertEqual(self.db.execute("SELECT count(*) FROM brain_experience_fts").fetchone()[0],0)

    def test_proposal_is_not_verified_completion(self):
        self.db.execute("INSERT INTO agent_proposals VALUES(?,?,?,?,?,?)",("p","s","interrupted","2026-12-06","{\"message\":\"Mix a song\"}","[\"r\"]"))
        self.db.execute("INSERT INTO action_receipts VALUES(?,?,?,?,?,?)",("r","s","native","running",None,"2026-12-06"))
        r=context.resolve_db(self.db,"finish what we were doing before that question","finish what we were doing before that question","s")
        self.assertEqual(r.intent,"resume")
        self.assertEqual(r.trace()["objective_ids"],["p"])
        self.assertEqual(r.objectives[0]["receipts"][0]["outcome"],"running")
        self.assertTrue(r.trace()["requires_state_refresh"])

    def test_weight_changes_real_activation(self):
        for dest,w in [("b",.1),("c",.9)]:
            self.db.execute("INSERT INTO memory_links VALUES(?,?,?,?)",("a",dest,"associated",w))
        seeds={"a":1.,"b":.05,"c":.05}
        first=graph.semantic_activation(self.db,seeds)
        self.db.execute("UPDATE memory_links SET strength=.99 WHERE target_id='b'")
        second=graph.semantic_activation(self.db,seeds)
        self.assertGreater(second["b"],first["b"])
        self.assertLess(second["c"],first["c"])
        self.assertLessEqual(sum(second.values()),1.000001)

    def test_semantic_provider_uses_exact_context_evidence(self):
        self.msg("source","Use the custom launcher")
        self.msg("question","Launch it again")
        r=context.resolve_db(self.db,"Launch it again","Launch it again","s",request_id="question")
        def provider(query,limit,**kwargs):
            seed=context.RECALL_EVIDENCE.get()
            self.assertIn("source",seed)
            self.assertNotIn("question",seed)
            linked={"id":"memory-a","source_message_id":"source"}
            stale={"id":"stale","source_message_id":"source","superseded_by":"new"}
            boost=context.episode_boost(linked,seed)
            self.assertGreater(boost,0)
            self.assertEqual(context.episode_boost(stale,seed),0)
            return {"results":[{**linked,"score":boost,"factors":{"episode_boost":boost}}]}
        r.recall(provider)
        self.assertIsNone(context.RECALL_EVIDENCE.get())
        self.assertEqual(r.trace()["semantic_nodes"][0]["source_message_id"],"source")
        def failed(*args,**kwargs):
            raise RuntimeError("provider failed")
        with self.assertRaises(RuntimeError):
            r.recall(failed)
        self.assertIsNone(context.RECALL_EVIDENCE.get())

    def test_timezone_dst(self):
        now=datetime(2026,3,9,12,tzinfo=ZoneInfo("America/New_York"))
        self.assertEqual(graph.temporal_scope("yesterday",now),["2026-03-08T05:00:00+00:00","2026-03-09T04:00:00+00:00"])

if __name__=="__main__":
    unittest.main()
