import http.client
import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import audit
import post


class ConsolePerformance(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.home = Path(self.tmp)
        with closing(post.open_db(self.home / 'queue.db')) as db, db:
            db.execute("INSERT INTO jobs(mid,owner,question) VALUES('synthetic','old@example.org','test')")
            db.execute("INSERT INTO intake(stamp,owner,mid,disposition,job) VALUES(?, 'old@example.org','synthetic','已建任务',1)", (post.stamp_now(),))

    def test_loopback_server_skips_name_resolution_and_serves_get(self):
        with patch('socket.getfqdn', side_effect=AssertionError('DNS must not run')) as dns:
            with audit.KeyViewer(self.home) as viewer:
                conn = http.client.HTTPConnection('127.0.0.1', viewer.port, timeout=3)
                try:
                    conn.request('GET', viewer.url.split(str(viewer.port), 1)[1])
                    response = conn.getresponse()
                    self.assertEqual(response.status, 200)
                    self.assertIn(b'<!doctype html>', response.read().lower())
                finally:
                    conn.close()
            dns.assert_not_called()

    def test_view_reuses_stats_and_unchanged_facts_skip_render(self):
        with audit.KeyViewer(self.home) as viewer, patch.object(audit, '_stats', wraps=audit._stats) as stats:
            first = audit.console_view(self.home, viewer=viewer)
            self.assertIsInstance(first.get('revision'), str)
            first['stats']['scopes']['all']['total'] = -100
            second = audit.console_view(self.home, viewer=viewer)
            self.assertEqual(second['stats']['scopes']['all']['total'], 1)
            self.assertEqual(stats.call_count, 1)
            second = audit.live_facts(self.home, viewer)
            self.assertEqual(stats.call_count, 1)
            with patch.object(audit, '_render', side_effect=AssertionError('unchanged must not render')):
                self.assertEqual(audit.live_facts(self.home, viewer, second['revision']),
                                 dict(unchanged=True, revision=second['revision']))

    def write(self, sql, args=()):
        import sqlite3
        with closing(sqlite3.connect(self.home / 'queue.db', timeout=1)) as db, db:
            db.execute(sql, args)

    def test_external_update_insert_delete_and_ui_log_invalidate(self):
        with audit.KeyViewer(self.home) as viewer:
            first = audit.live_facts(self.home, viewer)
            operations = [
                ("UPDATE intake SET disposition='限流' WHERE id=1", (), 1, 1),
                ("INSERT INTO intake(stamp,mid,disposition) VALUES(?, 'extra','只读查询')", (post.stamp_now(),), 2, 1),
                ("DELETE FROM intake WHERE mid='extra'", (), 1, 1),
            ]
            for sql, args, total, limited in operations:
                self.write(sql, args)
                current = audit.live_facts(self.home, viewer, first['revision'])
                self.assertNotIn('unchanged', current)
                self.assertNotEqual(current['revision'], first['revision'])
                self.assertEqual(current['stats']['scopes']['all']['total'], total)
                self.assertEqual(current['stats']['scopes']['all']['limited'], limited)
                first = current
            audit.log(self.home, '控制台', '合成界面日志')
            self.assertNotIn('unchanged', audit.live_facts(self.home, viewer, first['revision']))

    @unittest.skipIf(os.name == 'nt', 'Windows SQLite blocks replacement while a viewer holds the file')
    def test_live_database_replacement_invalidation(self):
        import sqlite3
        with audit.KeyViewer(self.home) as viewer:
            first = audit.live_facts(self.home, viewer)
            replacement = self.home / 'replacement.db'
            with closing(sqlite3.connect(self.home / 'queue.db')) as source, closing(sqlite3.connect(replacement)) as target:
                source.backup(target)
                target.execute("UPDATE intake SET disposition='只读查询'")
                target.commit()
            os.replace(replacement, self.home / 'queue.db')
            current = audit.live_facts(self.home, viewer, first['revision'])
            self.assertNotEqual(first['revision'], current['revision'])
            self.assertEqual(current['stats']['scopes']['all']['tasks'], 0)

    def test_directory_isolation_and_new_viewer(self):
        with audit.KeyViewer(self.home) as viewer:
            current = audit.live_facts(self.home, viewer)
            other = self.home / 'other'
            other.mkdir()
            with closing(post.open_db(other / 'queue.db')):
                pass
            empty = audit.live_facts(other, viewer, current['revision'])
            self.assertEqual(empty['stats']['scopes']['all']['total'], 0)
            self.assertNotEqual(empty['revision'], current['revision'])
        with audit.KeyViewer(self.home) as another:
            self.assertNotEqual(current['revision'], audit.live_facts(self.home, another)['revision'])

    def test_database_replacement_after_viewer_shutdown(self):
        import sqlite3
        replacement = self.home / 'replacement.db'
        with audit.KeyViewer(self.home) as viewer:
            first = audit.live_facts(self.home, viewer)
            monitor = viewer._console_cache.db
            with closing(sqlite3.connect(self.home / 'queue.db')) as source, closing(sqlite3.connect(replacement)) as target:
                source.backup(target)
                target.execute("UPDATE intake SET disposition='只读查询'")
                target.commit()
        with self.assertRaises(sqlite3.ProgrammingError):
            monitor.execute('SELECT 1')
        # Mirrors desktop cleanup/migration: close the viewer before replacement.
        os.replace(replacement, self.home / 'queue.db')
        with audit.KeyViewer(self.home) as reopened:
            current = audit.live_facts(self.home, reopened)
            self.assertNotEqual(current['revision'], first['revision'])
            self.assertEqual(current['stats']['scopes']['all']['tasks'], 0)

    def test_rolling_window_expiry_invalidates_without_database_writes(self):
        import datetime
        base = datetime.datetime.combine(datetime.date.today(), datetime.time(10))
        class Clock(datetime.datetime):
            current = base
            @classmethod
            def now(cls, tz=None):
                return cls.current
        self.write('UPDATE intake SET stamp=? WHERE id=1',
                   ((base - datetime.timedelta(days=7) + datetime.timedelta(minutes=1)).isoformat(' '),))
        self.write("INSERT INTO intake(stamp,mid,disposition) VALUES(?, 'old-window','只读查询')",
                   ((base - datetime.timedelta(days=30) + datetime.timedelta(minutes=1)).isoformat(' '),))
        with audit.KeyViewer(self.home) as viewer, patch('datetime.datetime', Clock), \
             patch.object(audit, '_stats', wraps=audit._stats) as stats:
            first = audit.live_facts(self.home, viewer)
            self.assertEqual(first['stats']['scopes']['7d']['total'], 1)
            self.assertEqual(first['stats']['scopes']['30d']['total'], 2)
            Clock.current = base + datetime.timedelta(seconds=30)
            self.assertTrue(audit.live_facts(self.home, viewer, first['revision'])['unchanged'])
            Clock.current = base + datetime.timedelta(minutes=2)
            changed = audit.live_facts(self.home, viewer, first['revision'])
            self.assertNotIn('unchanged', changed)
            self.assertEqual(changed['stats']['scopes']['7d']['total'], 0)
            self.assertEqual(changed['stats']['scopes']['30d']['total'], 1)
            self.assertEqual(stats.call_count, 2)

    def test_cross_day_invalidates(self):
        import datetime
        today = datetime.date.today()
        class Tomorrow(datetime.date):
            @classmethod
            def today(cls):
                return today + datetime.timedelta(days=1)
        with audit.KeyViewer(self.home) as viewer, patch.object(audit, '_stats', wraps=audit._stats) as stats:
            first = audit.live_facts(self.home, viewer)
            with patch('datetime.date', Tomorrow):
                current = audit.live_facts(self.home, viewer, first['revision'])
            self.assertNotIn('unchanged', current)
            self.assertNotEqual(first['revision'], current['revision'])
            self.assertEqual(stats.call_count, 2)

    def test_concurrent_calls_and_close_release_monitor(self):
        import sqlite3
        from concurrent.futures import ThreadPoolExecutor
        with audit.KeyViewer(self.home) as viewer, patch.object(audit, '_stats', wraps=audit._stats) as stats:
            with ThreadPoolExecutor(max_workers=8) as pool:
                responses = list(pool.map(lambda _: audit.live_facts(self.home, viewer), range(16)))
            self.assertEqual(stats.call_count, 1)
            self.assertEqual(len({r['revision'] for r in responses}), 1)
            monitor = viewer._console_cache.db
            self.assertFalse(monitor.in_transaction)
            self.write("UPDATE jobs SET subject='writer can commit'")
        with self.assertRaises(sqlite3.ProgrammingError):
            monitor.execute('SELECT 1')
        with self.assertRaises(ValueError):
            audit.live_facts(self.home, viewer)

    def test_write_during_render_never_acknowledges_stale_snapshot(self):
        with audit.KeyViewer(self.home) as viewer:
            original = audit._render
            def racing(*args, **kwargs):
                result = original(*args, **kwargs)
                self.write("UPDATE intake SET disposition='限流' WHERE id=1")
                return result
            with patch.object(audit, '_render', side_effect=racing):
                first = audit.live_facts(self.home, viewer)
            current = audit.live_facts(self.home, viewer, first['revision'])
            self.assertNotIn('unchanged', current)
            self.assertEqual(current['stats']['scopes']['all']['limited'], 1)

    def test_oversize_revision_is_lightweight_without_claiming_full_history(self):
        with audit.KeyViewer(self.home) as viewer, patch.object(audit, 'LIVE_BODY_LIMIT', 1):
            first = audit.live_facts(self.home, viewer)
            self.assertIn('error', first)
            self.assertIsInstance(first.get('revision'), str)
            self.assertNotIn('full', first)
            with patch.object(audit, '_render', side_effect=AssertionError('unchanged paging must not render')):
                self.assertEqual(audit.live_facts(self.home, viewer, first['revision']),
                                 dict(unchanged=True, revision=first['revision']))
            self.write("UPDATE jobs SET subject='changed budget snapshot'")
            changed = audit.live_facts(self.home, viewer, first['revision'])
            self.assertIn('error', changed)
            self.assertNotEqual(changed['revision'], first['revision'])
            self.assertFalse(viewer._console_cache.complete)

    def test_paged_view_revision_does_not_bypass_live_budget(self):
        with audit.KeyViewer(self.home) as viewer, patch.object(audit, 'LIVE_BODY_LIMIT', 1):
            first = audit.console_view(self.home, viewer=viewer)
            for _ in range(2):
                current = audit.live_facts(self.home, viewer, first['revision'])
                self.assertEqual(current['error'], '流水较多，已切换为分页查看。')
                self.assertNotIn('full', current)
                self.assertTrue(current['revision'].endswith('.paged'))

    def test_real_http_view_facts_and_update(self):
        import json
        with audit.KeyViewer(self.home) as viewer:
            prefix = viewer.url.split(str(viewer.port), 1)[1].rsplit('/', 1)[0] + '/'
            origin = f'http://127.0.0.1:{viewer.port}'
            conn = http.client.HTTPConnection('127.0.0.1', viewer.port, timeout=3)
            def request(method, endpoint, data=None):
                body = None if data is None else json.dumps(data)
                conn.request(method, prefix + endpoint, body=body,
                             headers={'Origin': origin, 'Content-Type': 'application/json'})
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                return json.loads(response.read())
            try:
                view = request('GET', 'view')
                first = request('POST', 'facts', {'revision': view['revision']})
                self.assertTrue(first['full'])
                with patch.object(audit, '_render', side_effect=AssertionError('must not render')):
                    unchanged = request('POST', 'facts', {'revision': first['revision']})
                self.assertEqual(unchanged, dict(unchanged=True, revision=first['revision']))
                self.write("UPDATE jobs SET subject='updated synthetic' WHERE rowid=1")
                changed = request('POST', 'facts', {'revision': first['revision']})
                self.assertEqual(changed['jobs'][0]['subject'], 'updated synthetic')
            finally:
                conn.close()

    def test_wal_commits_invalidate_without_schema_writes(self):
        import sqlite3
        with closing(sqlite3.connect(self.home / 'queue.db')) as writer:
            self.assertEqual(writer.execute('PRAGMA journal_mode=WAL').fetchone()[0], 'wal')
            schema = writer.execute('SELECT type,name,sql FROM sqlite_master ORDER BY name').fetchall()
            with audit.KeyViewer(self.home) as viewer:
                first = audit.live_facts(self.home, viewer)
                writer.execute("UPDATE intake SET disposition='限流' WHERE id=1")
                writer.commit()
                current = audit.live_facts(self.home, viewer, first['revision'])
                self.assertEqual(current['stats']['scopes']['all']['limited'], 1)
                self.assertNotEqual(first['revision'], current['revision'])
                self.assertEqual(viewer._console_cache.db.execute('PRAGMA query_only').fetchone()[0], 1)
                self.assertFalse(viewer._console_cache.db.in_transaction)
            self.assertEqual(schema, writer.execute('SELECT type,name,sql FROM sqlite_master ORDER BY name').fetchall())

    def test_other_tab_full_facts_cannot_make_paged_view_token_complete(self):
        with audit.KeyViewer(self.home) as viewer:
            paged = audit.console_view(self.home, viewer=viewer)
            audit.live_facts(self.home, viewer)
            result = audit.live_facts(self.home, viewer, paged['revision'])
            self.assertNotIn('unchanged', result)

    def test_without_viewer_keeps_full_render_and_round_compatibility(self):
        first = audit.live_facts(self.home)
        self.assertTrue(first['full'])
        self.assertEqual(first['jobs'][0]['owner'], 'old@example.org')
        self.assertNotIn('revision', first)
        self.assertEqual(audit._render(self.home, round_id=1)['job']['id'], 1)
