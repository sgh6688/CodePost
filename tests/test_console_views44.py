import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import audit
import post


class ConsoleViews(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'data #44'
        self.home.mkdir()
        self.console = self.home / 'console'
        self.path = self.home / 'queue.db'
        self.db = self.enterContext(closing(post.open_db(self.path)))

    def test_read_only_view_preserves_legacy_files_and_schema(self):
        self.console.mkdir()
        legacy = self.console / 'records.html'
        legacy.write_bytes(b'legacy')
        with self.db as db:
            db.execute('DROP TABLE IF EXISTS task_ops')
            db.execute("INSERT INTO jobs(mid,question) VALUES('1','</script>')")
        view = audit._render(self.home)
        self.assertIsInstance(view, dict)
        self.assertEqual(json.loads(json.dumps(view))['jobs'][0]['question'], '</script>')
        self.assertEqual(list(self.console.iterdir()), [legacy])
        self.assertEqual(legacy.read_bytes(), b'legacy')
        self.assertIsNone(self.db.execute("SELECT 1 FROM sqlite_master WHERE name='task_ops'").fetchone())

    def test_ops_only_database(self):
        from types import SimpleNamespace
        other = self.home / 'empty'
        other.mkdir()
        with closing(sqlite3.connect(other / 'queue.db')) as db, db:
            db.execute('CREATE TABLE ops(id INTEGER PRIMARY KEY, stamp, area, detail, level)')
            db.execute("INSERT INTO ops VALUES(1,'now','后台','启动','INFO')")
        viewer = SimpleNamespace(info={'events': 'temporary'})
        view = audit._render(other, viewer=viewer, page=1)
        self.assertEqual(view['viewer'], viewer.info)
        self.assertEqual(view['ops']['system'][0]['detail'], '启动')
        self.assertEqual((view['jobs'], view['intakes'], view['more']), ([], [], False))
        self.assertFalse((other / 'console').exists())

    def test_paired_pages_use_count_and_character_limits(self):
        with self.db as db:
            db.executemany("INSERT INTO jobs(mid,question) VALUES(?,?)",
                           [(str(i), '大' * 30 if i == 3 else '问') for i in range(1, 6)])
            db.execute("""INSERT INTO intake(stamp,job,disposition)
                          SELECT received,job,'已建任务' FROM archive ORDER BY job""")
            db.execute("INSERT INTO intake(stamp,disposition) VALUES('now','限流')")
        with patch.object(audit, 'PAGE_JOBS', 2), patch.object(audit, 'PAGE_CHARS', 10):
            pages = [audit._render(self.home, page=p) for p in range(1, 5)]
            with self.assertRaises(ValueError):
                audit._render(self.home, page=5)
        self.assertEqual([[j['id'] for j in d['jobs']] for d in pages], [[5, 4], [3], [2], [1]])
        self.assertEqual([[i['id'] for i in d['intakes']] for d in pages], [[6, 5], [4], [3], [2, 1]])
        self.assertEqual(pages[1]['jobs'][0]['question'], '大' * 30)
        self.assertEqual(pages[2]['intakes'][0]['question'], '大' * 30)
        for p, view in enumerate(pages, 1):
            self.assertEqual(view['more'], p < 4)
            self.assertEqual(view['older'], f'index.html?page={p + 1}' if p < 4 else None)
            self.assertEqual(view['newer'], f'index.html?page={p - 1}' if p > 1 else None)
            seq = [e['seq'] for e in view['events']]
            self.assertEqual(len(seq), len(set(seq)))
        self.assertFalse(self.console.exists())

    def test_sparse_intake_links_only_load_related_events(self):
        with self.db as db:
            db.executemany("INSERT INTO jobs(mid,question) VALUES(?, '问')", [(str(i),) for i in range(5)])
            db.execute("""INSERT INTO intake(stamp,job,disposition)
                          SELECT received,job,'已建任务' FROM archive WHERE job IN (1,5)""")
            db.execute("INSERT INTO timeline(job,stage) SELECT rowid,'事件' FROM jobs")
        with patch.object(audit, 'PAGE_JOBS', 2):
            view = audit._render(self.home)
            live = audit._render(self.home, live=True)
            detail = audit._render(self.home, live=True, round_id=3)
        self.assertEqual({e['job'] for e in view['events']}, {1, 4, 5})
        self.assertEqual([item['id'] for item in live['jobs']], [5, 4, 3, 2, 1])
        self.assertEqual(detail['job']['id'], 3)
        self.assertEqual({e['job'] for e in detail['events']}, {3})