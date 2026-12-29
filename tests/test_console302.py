"""Controlled failures over real loopback; no real mailbox or desktop data."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.request import build_opener, ProxyHandler
from urllib.error import HTTPError

import audit
import post


class Diagnostics302(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with closing(post.open_db(self.home / 'queue.db')):
            pass
        self.viewer = self.enterContext(audit.KeyViewer(self.home))
        self.http = build_opener(ProxyHandler({}))
        self.url = self.viewer.url.replace('index.html', 'view?page=1')

    def test_failure_has_correlated_safe_diagnosis_and_refresh_recovers(self):
        exc = sqlite3.OperationalError('secret-body token=private no such table: private')
        exc.sqlite_errorcode = sqlite3.SQLITE_BUSY
        with patch.object(audit, '_stats', side_effect=exc):
            with self.assertRaises(HTTPError) as failed:
                self.http.open(self.url)
            self.assertEqual(failed.exception.code, 503)
            payload = json.load(failed.exception)
        self.assertEqual(payload['diagnostic']['category'], 'sqlite_busy')
        rid = payload['diagnostic']['request_id']
        self.assertEqual(failed.exception.headers['X-CodePost-Request-ID'], rid)
        rows = [json.loads(s) for s in (self.home/'log'/'CodePost.console.jsonl').read_text(encoding='utf8').splitlines()]
        row = next(r for r in rows if r['request_id'] == rid and r['result'] == 'error')
        self.assertEqual(row['stage'], 'statistics')
        self.assertEqual(row['sqlite_errorcode'], 5)
        self.assertTrue(row['steps'])
        self.assertNotIn('secret-body', json.dumps(rows))
        self.assertNotIn('private', json.dumps(rows))
        self.assertTrue(json.load(self.http.open(self.url))['full'])

    def test_phase_faults_and_serialization_are_distinct(self):
        cases = [('connect', PermissionError(13, 'private'), 'db_monitor', 'file_permission'),
                 ('_stats', TimeoutError('private'), 'statistics', 'timeout'),
                 ('diag_page', RuntimeError('private'), 'logs', 'unknown'),
                 ('_recovery_links', OSError(5, 'private'), 'recovery_links', 'file_io')]
        for name, exc, stage, category in cases:
            with self.subTest(name=name):
                self.viewer._console_cache.value = None
                target = audit.sqlite3 if name == 'connect' else audit
                with patch.object(target, name, side_effect=exc):
                    with self.assertRaises(HTTPError) as failed:
                        self.http.open(self.url)
                    d = json.load(failed.exception)['diagnostic']
                self.assertEqual((d['stage'], d['category']), (stage, category))
        with patch.object(audit, 'console_view', return_value={'invalid': {1, 2}}):
            with self.assertRaises(HTTPError) as failed:
                self.http.open(self.url)
            self.assertEqual(json.load(failed.exception)['diagnostic']['category'], 'serialization')

    def test_diagnostics_do_not_change_revision_and_successes_are_retained(self):
        first = audit.live_facts(self.home, self.viewer)['revision']
        for _ in range(8):
            json.load(self.http.open(self.url))
        self.assertEqual(audit.live_facts(self.home, self.viewer, first), {'unchanged': True, 'revision': first})
        rows = (self.home/'log'/'CodePost.console.jsonl').read_text(encoding='utf8').splitlines()
        # The success trace is persisted just after the HTTP response is written.
        import time
        for _ in range(100):
            rows = (self.home/'log'/'CodePost.console.jsonl').read_text(encoding='utf8').splitlines()
            completed = [json.loads(s) for s in rows if 'steps' in json.loads(s)]
            if len(completed) >= 8:
                break
            time.sleep(.02)
        self.assertGreaterEqual(len(completed), 8)
        phases = {s['stage'] for s in completed[0]['steps']}
        self.assertTrue({'validation','cache_wait','db_monitor','db_connect','snapshot','statistics','logs','query_assembly','json','response'} <= phases)

    def test_log_failure_does_not_mask_original_error(self):
        (self.home/'log').mkdir(exist_ok=True)
        (self.home/'log'/'CodePost.console.jsonl').mkdir()
        with patch.object(audit, 'console_view', side_effect=PermissionError(13, 'credential private')):
            with self.assertRaises(HTTPError) as failed:
                self.http.open(self.url)
            d = json.load(failed.exception)['diagnostic']
        self.assertEqual(d['category'], 'file_permission')
        self.assertEqual(d['errno'], 13)

    def test_real_sqlite_lock_and_schema_failure(self):
        with closing(sqlite3.connect(self.home/'queue.db', timeout=.1)) as writer:
            writer.execute('BEGIN EXCLUSIVE')
            with self.assertRaises(HTTPError) as failed:
                self.http.open(self.url, timeout=15)
            self.assertEqual(json.load(failed.exception)['diagnostic']['category'], 'sqlite_busy')
            writer.rollback()
        self.assertTrue(json.load(self.http.open(self.url))['full'])
        with closing(sqlite3.connect(self.home/'queue.db')) as db, db:
            db.execute('DROP TABLE archive')
        with self.assertRaises(HTTPError) as failed:
            self.http.open(self.url)
        self.assertEqual(json.load(failed.exception)['diagnostic']['category'], 'schema')

    def test_post_facts_status_auth_and_telemetry_whitelist(self):
        from urllib.request import Request
        origin = 'http://127.0.0.1:' + str(self.viewer.port)
        base = self.viewer.url.rsplit('/',1)[0] + '/'
        def send(action, data, headers=None):
            return self.http.open(Request(base+action, data=json.dumps(data).encode(), headers=headers or {'Content-Type':'application/json','Origin':origin, 'X-CodePost-Request-ID':'a'*32}))
        with patch.object(audit, 'live_facts', side_effect=TimeoutError('private')):
            with self.assertRaises(HTTPError) as failed:
                send('facts', {})
            d = json.load(failed.exception)['diagnostic']
            self.assertEqual(d['category'], 'timeout')
            self.assertEqual(d['request_id'], 'a'*32)
        self.assertTrue(json.load(send('facts', {}))['full'])
        self.assertIn('items', json.load(send('status', {})))
        import scheduler
        with patch.object(scheduler, 'status', side_effect=PermissionError(13, 'private')):
            with self.assertRaises(HTTPError) as failed:
                send('status', {})
            d = json.load(failed.exception)['diagnostic']
            self.assertEqual((d['stage'],d['category']), ('queue_read','file_permission'))
        with self.assertRaises(HTTPError) as denied:
            send('facts', {}, {'Content-Type':'application/json','Origin':'http://invalid'})
        self.assertEqual(denied.exception.code, 403)
        report = dict(action='view',request_id='b'*32,steps=[dict(stage='render',ms=12,result='error')],result='error')
        self.assertEqual(json.load(send('client-diagnostic', report)), {})
        report['steps'][0]['business'] = 'private'
        with self.assertRaises(HTTPError) as denied:
            send('client-diagnostic', report)
        self.assertEqual(denied.exception.code, 403)
        self.assertNotIn('private', (self.home/'log'/'CodePost.console.jsonl').read_text(encoding='utf8'))

    def test_response_failure_and_request_id_sanitization(self):
        handler = self.viewer.server.RequestHandlerClass
        with patch.object(handler, 'respond', side_effect=BrokenPipeError(32, 'private')):
            with self.assertRaises(Exception):
                self.http.open(self.url)
        row = json.loads((self.home/'log'/'CodePost.console.jsonl').read_text(encoding='utf8').splitlines()[-1])
        self.assertEqual((row['stage'], row['category']), ('response', 'response_io'))
        from urllib.request import Request
        response = self.http.open(Request(self.url, headers={'X-CodePost-Request-ID':'private-ticket'}))
        self.assertRegex(response.headers['X-CodePost-Request-ID'], '^[a-f0-9]{32}$')
        self.assertNotIn('private', (self.home/'log'/'CodePost.console.jsonl').read_text(encoding='utf8'))

    def test_rotation_bounds_failure_logs(self):
        path = self.home/'log'/'CodePost.console.jsonl'
        with patch.object(audit, 'LOG_LIMIT', 1024), patch.object(audit, 'console_view', side_effect=RuntimeError('private')):
            for _ in range(12):
                with self.assertRaises(HTTPError):
                    self.http.open(self.url)
        self.assertTrue(path.with_suffix('.jsonl.1').exists())
        for file in (path, path.with_suffix('.jsonl.1')):
            self.assertLess(file.stat().st_size, 2048)
            for line in file.read_text(encoding='utf8').splitlines():
                self.assertIn(json.loads(line)['result'], ('start','ok','error'))
        self.assertIn('error', [json.loads(s)['result'] for s in path.read_text(encoding='utf8').splitlines()])

    def test_error_classification_uses_extended_codes_and_fixed_types(self):
        for code, category in [(5,'sqlite_busy'), (6,'sqlite_locked'), (9,'query_timeout'), (17,'schema'), (10,'file_io'), (11,'sqlite_corrupt'), (14,'file_open'), (26,'sqlite_format'), (261,'sqlite_busy')]:
            e = sqlite3.OperationalError('private')
            e.sqlite_errorcode = code
            self.assertEqual(audit.console_error(e, 'query')['category'], category)
        with closing(sqlite3.connect(':memory:')) as db:
            try:
                db.execute('SELECT private FROM missing')
            except sqlite3.Error as e:
                self.assertEqual(audit.console_error(e, 'query')['category'], 'schema')
        class PrivateException(Exception):
            pass
        self.assertEqual(audit.console_error(PrivateException('private'), 'query')['error_type'], 'Exception')


import os
import test_panel21
import test_console22


@unittest.skipUnless(os.getenv('CODEPOST_BROWSER_TEST'), 'requires Chromium')
class Browser302(unittest.TestCase):
    setUp = test_panel21.Panel21.setUp
    tearDown = test_panel21.Panel21.tearDown
    wait_until = test_console22.Browser.wait_until

    def test_failed_view_displays_diagnosis_then_reload_recovers(self):
        with patch.object(audit, '_stats', side_effect=PermissionError(13, 'private-token')):
            self.page.goto(self.viewer.url)
            self.expect(self.page.locator('#startup')).to_contain_text('file_permission')
            self.expect(self.page.locator('#startup')).to_contain_text('请求编号')
            self.assertNotIn('已过期', self.page.inner_text('#startup'))
            self.assertNotIn('private-token', self.page.inner_text('body'))
        self.page.reload()
        self.wait_until('complete')
        self.assertTrue(self.page.locator('#startup').is_hidden())

    def test_live_facts_and_queue_failures_keep_identity_and_recover(self):
        p = self.page
        p.goto(self.viewer.url)
        self.wait_until('complete')
        with patch.object(audit, 'live_facts', side_effect=TimeoutError('private')):
            p.evaluate('refreshFacts()')
            self.expect(p.locator('#sync')).to_contain_text('timeout')
            self.expect(p.locator('#sync')).to_contain_text('请求编号')
            self.assertFalse(p.evaluate('sessionExpired'))
            self.assertEqual(p.evaluate('jobs.length'), 2)
        import scheduler
        with patch.object(scheduler, 'status', side_effect=PermissionError(13, 'private')):
            p.evaluate('refreshQueue()')
            self.expect(p.locator('#queueCount')).to_contain_text('file_permission')
            self.expect(p.locator('#queueCount')).to_contain_text('queue_read')
        p.evaluate('refreshFacts();refreshQueue()')
        self.wait_until('live && queue!==null')
        self.wait_until('!clientDiagnosticPending')
        rows = [json.loads(s) for s in (self.home/'log'/'CodePost.console.jsonl').read_text(encoding='utf8').splitlines()]
        for action in ('facts','status'):
            matches = [r for r in rows if r['action'] == action]
            self.assertIn('error', [r['result'] for r in matches])
            self.assertEqual(matches[-1]['result'], 'ok')
        self.assertNotIn('private', json.dumps(rows))

    def test_network_failure_is_not_expiration(self):
        p = self.page
        p.route('**/view?*', lambda route: route.abort('failed'))
        p.goto(self.viewer.url)
        self.expect(p.locator('#startup')).to_contain_text('network')
        self.assertNotIn('已过期', p.inner_text('#startup'))
        p.unroute('**/view?*')
        p.reload()
        self.wait_until('complete')

    def test_parse_validation_render_failures_are_distinct_and_logged(self):
        for stage, source in [('parse','not json'), ('validate','{}')]:
            self.page.route('**/view?*', lambda route, request, source=source: route.fulfill(body=source, content_type='application/json'))
            self.page.goto(self.viewer.url)
            self.expect(self.page.locator('#startup')).to_contain_text(stage)
            self.page.unroute('**/view?*')
        self.page.goto(self.viewer.url)
        self.wait_until('complete')
        self.page.evaluate("live=false;render=()=>{throw Error('private business')};void 0")
        self.page.evaluate("refreshFacts()")
        self.expect(self.page.locator('#sync')).to_contain_text('render')
        self.assertNotIn('private business', self.page.inner_text('body'))
        self.wait_until('!clientDiagnosticPending')
        raw = (self.home/'log'/'CodePost.console.jsonl').read_text(encoding='utf8')
        self.assertIn('client_render', raw)
        self.assertNotIn('private business', raw)
