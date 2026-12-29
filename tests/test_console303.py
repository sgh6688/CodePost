"""Real rollback-journal contention; exclusively synthetic temporary data."""
import json
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.request import build_opener, ProxyHandler
from urllib.error import HTTPError

import audit
import post


class Snapshot303(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with closing(post.open_db(self.home / 'queue.db')):
            pass
        audit.log(self.home, '任务', '#1 snapshot seed')
        audit.log(self.home, '系统', 'snapshot seed')

    def test_standalone_missing_database_is_not_created(self):
        missing = self.home / 'missing'
        missing.mkdir()
        with self.assertRaises(sqlite3.OperationalError):
            audit.diag_page(missing, {'kind': 'task'})
        self.assertEqual(list(missing.iterdir()), [])

    def test_old_schema_remains_unchanged(self):
        old = self.home / 'old'
        old.mkdir()
        with closing(sqlite3.connect(old / 'queue.db')) as db:
            db.execute('CREATE TABLE legacy(id INTEGER)')
        before = (old / 'queue.db').read_bytes()
        result = audit.diag_page(old, {'kind': 'task'})
        self.assertEqual((result['items'], result['total'], result['pages']), ([], 0, 1))
        self.assertEqual((old / 'queue.db').read_bytes(), before)

    def test_borrowed_connection_keeps_transaction_and_snapshot(self):
        with closing(sqlite3.connect(self.home / 'queue.db')) as writer:
            self.assertEqual(writer.execute('PRAGMA journal_mode=WAL').fetchone()[0], 'wal')
            uri = (self.home / 'queue.db').as_uri() + '?mode=ro'
            with closing(sqlite3.connect(uri, uri=True)) as reader:
                reader.execute('PRAGMA query_only=ON')
                reader.execute('BEGIN')
                reader.execute('SELECT count(*) FROM ops').fetchone()
                writer.execute("INSERT INTO ops(stamp,area,detail,level) VALUES('2099-01-01','系统','later WAL','INFO')")
                writer.commit()
                statements = []
                reader.set_trace_callback(statements.append)
                result = audit.diag_page(self.home, {'kind': 'system'}, _db=reader)
                self.assertNotIn('later WAL', json.dumps(result))
                self.assertTrue(reader.in_transaction)
                self.assertTrue(all(s.lstrip().upper().startswith('SELECT ') for s in statements))
                reader.rollback()
                self.assertEqual(reader.execute('SELECT count(*) FROM ops').fetchone()[0], 2)
        self.assertIn('later WAL', json.dumps(audit.diag_page(self.home, {'kind': 'system'})))

    def test_view_seed_survives_pending_writer_commit(self):
        """A pending COMMIT blocks new readers, not an existing read snapshot."""
        viewer = self.enterContext(audit.KeyViewer(self.home))
        http = build_opener(ProxyHandler({}))
        writer_started = threading.Event()
        writer_done = threading.Event()
        failures = []
        observations = []

        def write():
            try:
                with closing(sqlite3.connect(self.home / 'queue.db', timeout=15)) as db:
                    db.execute('BEGIN IMMEDIATE')
                    db.execute("INSERT INTO ops(stamp,area,detail,level) VALUES('2099-01-01','系统','after snapshot','INFO')")
                    writer_started.set()
                    db.commit()
            except BaseException as exc:
                failures.append(exc)
            finally:
                writer_done.set()

        thread = None
        original_stage = audit.console_stage

        def stage(name):
            nonlocal thread
            original_stage(name)
            if name != 'logs' or thread is not None:
                return
            thread = threading.Thread(target=write)
            thread.start()
            self.assertTrue(writer_started.wait(3))
            # Observe PENDING, not just the writer's RESERVED lock. No guessed
            # sleep: a third real connection must actually see SQLITE_BUSY.
            deadline = time.monotonic() + 3
            with closing(sqlite3.connect(self.home / 'queue.db', timeout=0)) as probe:
                while True:
                    try:
                        probe.execute('SELECT count(*) FROM ops').fetchone()
                    except sqlite3.OperationalError as exc:
                        self.assertEqual(exc.sqlite_errorcode, sqlite3.SQLITE_BUSY)
                        observations.append('pending blocks new reader')
                        break
                    if time.monotonic() >= deadline:
                        self.fail('Writer never reached pending COMMIT')
            self.assertFalse(writer_done.is_set())

        try:
            with patch.object(audit, 'console_stage', side_effect=stage):
                try:
                    response = http.open(viewer.url.replace('index.html', 'view?page=1'), timeout=12)
                except HTTPError as exc:
                    self.fail(f'view must remain available: HTTP {exc.code} {json.load(exc)}')
                payload = json.load(response)
                self.assertEqual(response.status, 200)
                self.assertEqual(payload['ops'], {k: v['items'] for k, v in payload['diag'].items()})
                self.assertTrue(payload['diag']['task']['items'])
                self.assertNotIn('after snapshot', json.dumps(payload['diag']))
        finally:
            if thread is not None:
                thread.join(5)
                self.assertFalse(thread.is_alive())
        self.assertEqual(observations, ['pending blocks new reader'])
        self.assertEqual(failures, [])
        self.assertTrue(writer_done.is_set())
        refreshed = json.load(http.open(viewer.url.replace('index.html', 'view?page=1')))
        self.assertIn('after snapshot', json.dumps(refreshed['diag']))
