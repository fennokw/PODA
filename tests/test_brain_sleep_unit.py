"""Crash-safe queue and proof-set edge cases, using a minimal SQLite fixture."""
import unittest,json
from test_brain_context_unit import ContextTests
from poda_app.brain import learning,consolidation,execution,objectives,progress,context,lineage,experiences,outcomes

class SleepTests(unittest.TestCase):
    def setUp(self):
        self.f=ContextTests();self.f.setUp();self.addCleanup(self.f.tearDown);self.db=self.f.db
        self.db.commit();self.db.execute("PRAGMA foreign_keys=ON")
        learning.install(self.db);lineage.install(self.db);objectives.install(self.db);progress.install(self.db);consolidation.install(self.db);execution.install(self.db)
    def test_durable_queue_edit_rollback_vacuum_and_reject(self):
        self.f.msg("a","Remember to use the orange exporter.")
        self.f.msg("b","Remember to use the gray exporter.")
        self.db.commit()
        self.assertEqual(learning.run_batch(self.db,1)["candidates"],1)
        self.db.rollback()
        self.assertEqual(self.db.execute("SELECT count(*) FROM brain_sleep_queue").fetchone()[0],2)
        self.assertEqual(learning.run_batch(self.db,1)["candidates"],1)
        learning.review(self.db,"a",1,"approved")
        self.db.commit();self.db.execute("VACUUM")
        self.db.execute("UPDATE messages SET content='Correction: use the green exporter.' WHERE id='a'")
        self.assertIsNone(learning.approved(self.db,"a"))
        self.assertEqual(learning.run_batch(self.db,1)["candidates"],1)
        self.assertEqual(learning.run_batch(self.db,1)["candidates"],1)
        row=self.db.execute("SELECT state,version FROM brain_procedures WHERE id='a'").fetchone()
        self.assertEqual(tuple(row),("candidate",4))
        learning.review(self.db,"a",4,"retired")
        self.db.execute("UPDATE messages SET content='Remember to use purple exporter.' WHERE id='a'")
        learning.run_batch(self.db)
        self.assertEqual(self.db.execute("SELECT state FROM brain_procedures WHERE id='a'").fetchone()[0],"retired")
        experiences.forget(self.db,"a")
        self.assertEqual(self.db.execute("SELECT count(*) FROM brain_procedure_reviews WHERE procedure_id='a'").fetchone()[0],0)
    def test_shared_receipt_preserves_two_exact_criteria(self):
        self.f.msg("g","Check the two reviewed file conditions")
        objectives.begin(self.db,"g","s")
        # One actual typed observation satisfies two separately reviewed
        # criteria. The historical goal-verification table has one row per
        # receipt, but the procedure must preserve both exact proofs.
        args={"account_id":"synthetic-account","message_id":"synthetic-message"};raw=execution.canonical(args)
        for k,field,expected in (("c1","read",True),("c2","flagged",False)):
            self.db.execute("INSERT INTO brain_objective_criteria VALUES(?,?,?,?,?,?,NULL)",(k,"g","mail_read",raw,field,json.dumps(expected)))
        execution.seal(self.db,"g",1,True)
        self.db.execute("INSERT INTO action_receipts VALUES(?,?,?,?,?,?)",("r","s","mail_read","succeeded","observed both reviewed fields","2026-12-06"))
        res=context.resolve_db(self.db,"Check files","Check files","s");res.objective_id="g";res.operation_mode="read"
        token=outcomes.BATCH.set("batch-fixture")
        batch=execution.VERIFY_BATCH.set("g")
        try:
            with execution.scope(res):
                self.assertIsNone(execution.open_dispatch(self.db,"r","mail_read","s",False,args))
                self.assertIsNone(execution.before_dispatch(self.db,"r","mail_read",False,args))
                execution.observe(self.db,"r","mail_read",args,{"ok":True,"result":{"account_id":"synthetic-account","id":"synthetic-message","read":True,"flagged":False}},False)
        finally:
            execution.VERIFY_BATCH.reset(batch);outcomes.BATCH.reset(token)
        self.assertTrue(execution.finish_verified(self.db,"g"))
        self.assertEqual(consolidation.collect(self.db),1)
        self.assertEqual(len(consolidation.evidence(self.db,"g")["verifications"]),2)
        with self.assertRaisesRegex(ValueError,"explicitly"):
            learning.review(self.db,"g",1,"approved")
        draft=learning.candidate_draft(self.db,"g")
        self.assertIn("mail_read",draft["verification"])
        learning.review(self.db,"g",1,"approved",reviewed_details=draft)
        self.db.execute("DELETE FROM brain_readback_proofs WHERE criterion_id='c2' AND receipt_id='r'")
        self.assertIsNone(learning.approved(self.db,"g"))
        self.assertEqual(self.db.execute("SELECT state FROM brain_procedures WHERE id='g'").fetchone()[0],"retired")

    def test_dated_review_is_exact_and_retired_method_is_not_active(self):
        from datetime import datetime,timezone
        def fields(scope,steps):
            return dict(scope=scope,prerequisites="Inspect the current target.",steps=steps,expected_effect="Exact output.",verification="Read the result.",failure_modes="Stop on changed conditions.")
        self.f.msg("a","Remember to use the Amberstone export method.",at="2026-12-08T12:00:00Z")
        self.f.msg("other","Remember to use the unrelated cooking workflow.",session="else",at="2026-12-09T12:00:00Z")
        learning.run_batch(self.db)
        old=fields("Amberstone export","Use blue marker.")
        learning.review(self.db,"a",1,"approved",reviewed_details=old)
        self.db.execute("UPDATE brain_procedure_reviews SET recorded_at='2026-12-08T12:30:00Z' WHERE procedure_id='a'")
        learning.review(self.db,"other",1,"approved",reviewed_details=fields("Cooking","Bake bread."))
        now=datetime(2026,12,13,tzinfo=timezone.utc)
        q="Use the Amberstone export method from last Tuesday."
        r=context.resolve_db(self.db,q,q,"fresh",now=now,zone="UTC")
        self.assertEqual(r.trace()["procedure_ids"],["a"])
        self.assertEqual(r.dated_procedures[0]["version"],2)
        self.assertIn("Use blue marker.",r.prompt())
        self.assertFalse(r.unresolved_references)
        self.f.msg("b","Correction: use the Amberstone export method with orange marker.",at="2026-12-10T12:00:00Z")
        learning.run_batch(self.db)
        learning.review(self.db,"b",1,"approved",supersedes="a",expected_superseded_version=2,reviewed_details=fields("Amberstone export","Use orange marker."))
        r=context.resolve_db(self.db,q,q,"fresh",now=now,zone="UTC")
        self.assertEqual(r.trace()["procedure_ids"],[])
        self.assertFalse(r.dated_procedures[0]["currently_eligible"])
        self.assertTrue(r.unresolved_references)
        self.assertIn("historical_only",r.prompt())
        self.assertIn("procedure_use_blocked",r.prompt())
        self.assertNotIn("Use blue marker.",r.prompt())
        self.assertNotIn("Use orange marker.",r.prompt())
        hist="What was the Amberstone export method as of 2026-12-08?"
        r=context.resolve_db(self.db,hist,hist,"fresh",now=now,zone="UTC")
        self.assertEqual(r.trace()["procedure_ids"],[])
        self.assertEqual([x["id"] for x in r.dated_procedures],["a"])
        self.assertIn("Use blue marker.",r.prompt())
        self.assertEqual(context.resolve_db(self.db,q,q,"fresh",now=now,zone="UTC",use_memory=False).dated_procedures,[])
        experiences.forget(self.db,"a")
        self.assertEqual(context.resolve_db(self.db,q,q,"fresh",now=now,zone="UTC").dated_procedures,[])

    def test_dated_review_ambiguity_does_not_activate_a_method(self):
        from datetime import datetime,timezone
        self.f.msg("a","Remember to use the copper export method.",at="2026-12-08T12:00:00Z")
        self.f.msg("b","Remember to use the silver export method.",at="2026-12-08T13:00:00Z")
        learning.run_batch(self.db)
        learning.review(self.db,"a",1,"approved")
        learning.review(self.db,"b",1,"approved")
        q="Use the export method from last Tuesday."
        r=context.resolve_db(self.db,q,q,"fresh",now=datetime(2026,12,13,tzinfo=timezone.utc),zone="UTC")
        self.assertEqual(r.trace()["procedure_ids"],[])
        self.assertEqual({x["id"] for x in r.dated_procedures},{"a","b"})
        self.assertTrue(r.unresolved_references)

    def test_live_domain_date_belongs_to_method_only_when_explicit(self):
        from datetime import datetime,timezone
        self.f.msg("a","Remember to use the Amberstone email workflow.",at="2026-12-08T12:00:00Z")
        self.f.msg("b","Remember to use the unrelated calendar workflow.",session="else",at="2026-12-09T12:00:00Z")
        learning.run_batch(self.db)
        learning.review(self.db,"a",1,"approved")
        learning.review(self.db,"b",1,"approved")
        now=datetime(2026,12,13,tzinfo=timezone.utc)
        q="Use the Amberstone email workflow from last Tuesday."
        r=context.resolve_db(self.db,q,q,"fresh",now=now,zone="UTC")
        self.assertEqual(r.trace()["procedure_ids"],["a"])
        self.assertIsNotNone(r.time_scope)
        q="Use the Amberstone workflow to find emails from yesterday."
        r=context.resolve_db(self.db,q,q,"fresh",now=now,zone="UTC")
        self.assertIsNone(r.time_scope)
        self.assertEqual(r.dated_procedures,[])
