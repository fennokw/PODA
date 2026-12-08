"""Dependency-free experience migration tests with synthetic SQLite sources."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from poda_app.brain import experiences as brain


class ExperienceTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.execute('CREATE TABLE schema_migrations(version TEXT PRIMARY KEY, applied_at TEXT)')
        self.db.execute('CREATE TABLE messages(id TEXT PRIMARY KEY, session_id TEXT, role TEXT, content TEXT, created_at TEXT, provenance TEXT, metadata_json TEXT)')
        self.db.execute('CREATE TABLE memory_nodes(source_message_id TEXT, response_message_id TEXT)')
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def message(self, mid, session='s', role='user', content='exact\n text ', metadata=None):
        self.db.execute('INSERT INTO messages VALUES(?,?,?,?,?,?,?)',
                        (mid,session,role,content,'2026-12-07T12:00:00+00:00','ordinary-chat',metadata))

    def test_backfill_sequence_and_idempotence(self):
        self.message('z')
        self.message('b','other')
        self.message('a',role='assistant',metadata='{"completed":false}')
        self.assertTrue(brain.install(self.db))
        self.assertFalse(brain.install(self.db))
        self.message('c')
        page=brain.stream(self.db,'s')
        self.assertEqual([v['id'] for v in page],['z','a','c'])
        self.assertEqual([v['previous_event_id'] for v in page],[None,'z','a'])
        self.assertEqual([v['next_event_id'] for v in page],['a','c',None])
        self.assertEqual(page[1]['completion_state'],'partial')
        self.assertEqual(page[0]['content'],'exact\n text ')
        self.assertEqual([v['id'] for v in brain.stream(self.db,'s',before=3,limit=1)],['a'])
        self.assertEqual([v['id'] for v in brain.stream(self.db,'other')],['b'])

    def test_archive_preserves_source_then_forget(self):
        brain.install(self.db)
        self.message('a')
        self.message('b',role='assistant',content='token=secret')
        brain.archive_before_prune(self.db,['a','b'],lambda s:s.replace('secret','[REDACTED]'))
        self.db.execute('DELETE FROM messages')
        page=brain.stream(self.db,'s')
        self.assertEqual(page[0]['content'],'exact\n text ')
        self.assertEqual(page[1]['content'],'token=[REDACTED]')
        self.assertEqual(page[1]['redacted'],1)
        brain.forget(self.db,'a')
        self.assertEqual(brain.stream(self.db,'s')[0]['state'],'deleted')
        self.assertIsNone(brain.stream(self.db,'s')[0]['content'])
        self.assertEqual(brain.stream(self.db,'s')[1]['previous_event_id'],'a')

    def test_unmarked_delete_never_archives(self):
        brain.install(self.db)
        self.message('a')
        self.db.execute('DELETE FROM messages WHERE id=\'a\'')
        row=brain.stream(self.db,'s')[0]
        self.assertEqual(row['state'],'deleted')
        self.assertIsNone(row['content'])

    def test_atomic_rollback_and_sequence(self):
        brain.install(self.db)
        self.db.commit()
        self.message('a')
        self.db.commit()
        brain.archive_before_prune(self.db,['a'],lambda s:s)
        self.db.execute('DELETE FROM messages WHERE id=\'a\'')
        self.message('b')
        self.db.rollback()
        self.assertEqual(brain.stream(self.db,'s')[0]['state'],'live')
        self.message('c')
        self.assertEqual([v['sequence_no'] for v in brain.stream(self.db,'s')],[1,2])

    def test_orphans_and_unknown_legacy(self):
        self.message('a',None)
        self.message('b',None)
        self.db.execute('INSERT INTO memory_nodes VALUES(?,?)',('old','missing'))
        brain.install(self.db)
        self.assertEqual(self.db.execute('SELECT count(DISTINCT stream_id) FROM brain_events').fetchone()[0],2)
        self.assertEqual(brain.status(self.db)['legacy_nodes_with_unavailable_lineage'],1)

    def test_archive_missing_fails_closed(self):
        brain.install(self.db)
        with self.assertRaises(RuntimeError):
            brain.archive_before_prune(self.db,['missing'],lambda s:s)

    def test_completion_metadata_and_provenance(self):
        brain.install(self.db)
        self.message('a',role='assistant',metadata='bad json')
        self.assertEqual(brain.stream(self.db,'s')[0]['completion_state'],'unknown')
        self.db.execute('UPDATE messages SET metadata_json=?,provenance=? WHERE id=?',('{"completed":true}','work-discussion','a'))
        row=brain.stream(self.db,'s')[0]
        self.assertEqual((row['completion_state'],row['provenance']),('complete','work-discussion'))

if __name__ == '__main__':
    unittest.main()
