"""One exported TXT is the user-facing diagnostic contract (R130/A190)."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing, nullcontext
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler

import audit
import desk
import post


class Export304(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with closing(post.open_db(self.home/'queue.db')):
            pass
        self.http = build_opener(ProxyHandler({}))

    def test_export_alone_explains_server_failure_client_and_recovery(self):
        with audit.KeyViewer(self.home) as viewer:
            base = viewer.url.rsplit('/', 1)[0] + '/'
            exc = sqlite3.OperationalError('private-body credential ticket')
            exc.sqlite_errorcode = 5
            with patch.object(audit, '_stats', side_effect=exc):
                with self.assertRaises(HTTPError) as failed:
                    self.http.open(base+'view?page=1')
                rid = json.load(failed.exception)['diagnostic']['request_id']
            report = dict(action='view', request_id=rid, steps=[dict(stage='http', ms=17, result='error')], result='error')
            self.http.open(Request(base+'client-diagnostic', data=json.dumps(report).encode(), headers={'Content-Type':'application/json', 'Origin':f'http://127.0.0.1:{viewer.port}'})).close()
            json.load(self.http.open(base+'view?page=1'))
            target = self.home/'export.txt'
            desk.export_diagnostics(self.home, target)
        text = target.read_text(encoding='utf8')
        for token in ('statistics', 'sqlite_busy', 'sqlite_errorcode=5', rid, 'client_view', 'ms', '恢复', 'CodePost', '平台'):
            self.assertIn(token, text)
        for secret in ('private-body', 'credential', 'ticket', base):
            self.assertNotIn(secret, text)
        rows = audit.export_logs(self.home, {})
        self.assertEqual([r['time'] for r in rows], sorted(r['time'] for r in rows))

    def test_locked_missing_and_invalid_database_export_is_readonly(self):
        for state in ('locked', 'missing', 'invalid'):
            with self.subTest(state=state):
                dbfile = self.home/'queue.db'
                if state == 'missing':
                    dbfile.unlink()
                elif state == 'invalid':
                    dbfile.write_bytes(b'not sqlite private')
                trace = audit._RequestTrace(self.home, 'view', 'a'*32, {})
                trace.stage('db_connect')
                trace.finish(PermissionError(13, 'private'))
                before = dbfile.read_bytes() if dbfile.exists() else None
                with closing(sqlite3.connect(dbfile)) if state == 'locked' else nullcontext() as writer:
                    if writer:
                        writer.execute('BEGIN EXCLUSIVE')
                    target = self.home/f'{state}.txt'
                    desk.export_diagnostics(self.home, target)
                    if writer:
                        writer.rollback()
                text = target.read_text(encoding='utf8')
                self.assertIn('主库部分不可用', text)
                self.assertIn('file_permission', text)
                self.assertIn('errno=13', text)
                self.assertEqual(dbfile.read_bytes() if dbfile.exists() else None, before)

    def test_every_success_and_slow_step_retained_without_revision_writes(self):
        before = (self.home/'queue.db').read_bytes()
        for _ in range(3):
            t = audit._RequestTrace(self.home, 'facts', 'b'*32, {})
            t.stage('snapshot')
            t.tick -= 1.25
            t.stage('statistics')
            t.finish()
        rows = audit.export_logs(self.home, {'kind':'system'})
        text = '\n'.join(audit.log_line(r) for r in rows)
        self.assertGreaterEqual(text.count('action=facts'), 3)
        self.assertIn('snapshot', text)
        self.assertIn('1250', text)
        self.assertEqual((self.home/'queue.db').read_bytes(), before)
        self.assertFalse(audit.export_logs(self.home, {'kind':'task'}))
        self.assertFalse(audit.export_logs(self.home, {'kind':'system','job':'999'}))

    def test_smtp_original_classification_survives_notsent_translation(self):
        import smtplib
        from test_post import C
        with audit.Diagnostic(self.home, 'worker'), patch.object(post.smtplib, 'SMTP_SSL', side_effect=smtplib.SMTPAuthenticationError(535, b'private secret')):
            with self.assertRaises(post.NotSent):
                post.smtp(C, 'private-password')
        text = audit.export_text(self.home, {})
        for token in ('action=smtp', 'stage=connect', 'category=smtp', 'SMTPError', 'smtp_code=535'):
            self.assertIn(token, text)
        self.assertNotIn('private', text)

    def test_admission_queue_execution_and_delivery_are_timed(self):
        from test_post import C, mail
        with closing(post.open_db(self.home/'queue.db')) as db:
            post.enqueue(db, mail(text='private-business'), C)
            post.step(db, C, lambda *a: 'sid', lambda *a: 'private-output', lambda *a: None)
        text = audit.export_text(self.home, {})
        for token in ('action=admission', 'action=execution', 'stage=claim', 'stage=model', 'stage=send', '#1'):
            self.assertIn(token, text)
        self.assertNotIn('private-business', text)
        self.assertNotIn('private-output', text)

    def test_queue_wait_is_correlated_and_has_elapsed_wait(self):
        import scheduler
        from test_post import C, mail
        with closing(post.open_db(self.home/'queue.db')) as db:
            post.enqueue(db, mail(), C)
            parent = db.execute('SELECT rid FROM jobs WHERE rowid=1').fetchone()[0]
            scheduler.claim(db, C)
            post.enqueue(db, mail(mid='2', parent=parent), C)
            self.assertFalse(post.step(db, C, lambda: 'sid', lambda *a: 'answer', lambda *a: None))
        text = audit.export_text(self.home, {})
        self.assertIn('stage=reference_wait', text)
        self.assertIn('wait_ms=', text)
        self.assertIn('#2', text)

    def test_json_sink_failure_still_keeps_readable_text_diagnostics(self):
        (self.home/'log').mkdir()
        (self.home/'log'/'CodePost.console.jsonl').mkdir()
        with audit.Diagnostic(self.home, 'view') as trace:
            trace.stage('statistics')
        textfile = self.home/'log'/'CodePost.diagnostic.log'
        self.assertTrue(textfile.is_file())
        self.assertIn('stage=statistics', textfile.read_text(encoding='utf8'))
        self.assertIn('stage=statistics', audit.export_text(self.home, {}))

    def test_real_slow_query_groups_remain_visible_in_export(self):
        import time
        for name, stage in (('_stats','statistics'), ('labels','labels'), ('diag_page','logs'),
                            ('_observations','health'), ('_recovery_links','recovery_links'),
                            ('_attachment_warnings','attachment_warnings')):
            original = getattr(audit, name)
            def delayed(*args, **kwargs):
                time.sleep(.08)
                return original(*args, **kwargs)
            with self.subTest(stage=stage), audit.KeyViewer(self.home) as viewer, patch.object(audit, name, side_effect=delayed):
                json.load(self.http.open(viewer.url.replace('index.html','view?page=1')))
                rows = audit.export_logs(self.home, {'kind':'system'})
                import re
                timings = [float(m[1]) for row in rows for m in re.finditer(rf'stage={stage} · result=ok · ms=([0-9.]+)', row['detail'])]
                self.assertTrue(any(ms >= 40 for ms in timings), stage)

    def test_cross_process_writes_are_complete_and_mirrors_not_duplicated(self):
        import subprocess
        import sys
        code = ('import audit,sys,secrets;from pathlib import Path;'
                'home=Path(sys.argv[1]);'
                '\nfor i in range(8):\n t=audit._RequestTrace(home,"facts",secrets.token_hex(16),{});t.stage("snapshot");t.finish()')
        children = [subprocess.Popen([sys.executable,'-B','-c',code,str(self.home)], stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(3)]
        for child in children:
            out, err = child.communicate(timeout=15)
            self.assertEqual(child.returncode, 0, err.decode())
        raw = [json.loads(line) for line in (self.home/'log'/'CodePost.console.jsonl').read_text(encoding='utf8').splitlines()]
        completed = [r for r in raw if 'steps' in r]
        self.assertEqual(len(completed), 24)
        self.assertEqual(len({r['request_id'] for r in completed}), 24)
        self.assertEqual(len([r for r in audit.export_logs(self.home, {}) if 'action=' in r['detail']]), len(raw))

    def test_error_retention_privacy_and_readonly_export(self):
        samples = {}
        for _ in range(4):
            t = audit._RequestTrace(self.home, 'facts', 'd'*32, samples)
            t.stage('statistics')
            t.finish(PermissionError(13, 'private credential body'))
        raw = [json.loads(s) for s in (self.home/'log'/'CodePost.console.jsonl').read_text(encoding='utf8').splitlines()]
        self.assertEqual(len([r for r in raw if r['result']=='error']), 4)
        # Unrecognized diagnostic fields cannot smuggle content into the TXT.
        raw[-1]['business'] = 'private credential body'
        with (self.home/'log'/'CodePost.console.jsonl').open('a') as stream:
            stream.write(json.dumps(raw[-1])+'\n')
        with patch.object(audit, 'init', side_effect=AssertionError('export must never migrate')):
            text = audit.export_text(self.home, {})
        self.assertNotIn('private', text)
        self.assertIn('errno=13', text)

    def test_network_and_tls_failures_are_not_misclassified_as_disk_io(self):
        import socket
        import ssl
        cases = [(socket.gaierror(-2, 'private'), 'dns', 'NetworkError'),
                 (ConnectionRefusedError(61, 'private'), 'network', 'NetworkError'),
                 (ssl.SSLError('private'), 'tls', 'TLSError')]
        for exc, category, kind in cases:
            with self.subTest(category=category):
                self.assertEqual(audit.console_error(exc,'connect')['category'], category)
                self.assertEqual(audit.console_error(exc,'connect')['error_type'], kind)

    def test_windows_gate_does_not_read_a_byte_locked_by_another_process(self):
        from unittest.mock import Mock
        import sys
        original = Path.open
        class NoGateRead:
            def __init__(self, stream):
                self.stream = stream
            def __getattr__(self, key):
                return getattr(self.stream, key)
            def read(self, *args):
                raise PermissionError(13, 'mandatory byte lock')
            def __enter__(self):
                return self
            def __exit__(self, *args):
                self.stream.close()
        def opened(path, *args, **kwargs):
            stream = original(path, *args, **kwargs)
            return NoGateRead(stream) if path.name == '.diagnostic.lock' else stream
        fake = Mock(LK_LOCK=1, LK_UNLCK=0)
        with patch.dict(sys.modules, msvcrt=fake), patch('os.name','nt'), patch.object(Path,'open',opened):
            t = audit._RequestTrace(self.home, 'facts', 'e'*32, {})
            t.finish()
        self.assertTrue((self.home/'log'/'CodePost.console.jsonl').is_file())
        self.assertGreaterEqual(fake.locking.call_count, 4)

    def test_client_report_response_disconnect_is_logged_without_raw_traceback(self):
        with audit.KeyViewer(self.home) as viewer:
            handler = viewer.server.RequestHandlerClass
            base = viewer.url.rsplit('/',1)[0]+'/'
            report = dict(action='view',request_id='f'*32,steps=[dict(stage='http',ms=2,result='error')],result='error')
            request = Request(base+'client-diagnostic', data=json.dumps(report).encode(), headers={'Content-Type':'application/json','Origin':f'http://127.0.0.1:{viewer.port}'})
            with patch.object(handler,'respond',side_effect=BrokenPipeError(32,'private')):
                with self.assertRaises(Exception):
                    self.http.open(request)
            self.assertIn('category=response_io', audit.export_text(self.home, {}))

    def test_query_groups_are_timed_and_start_visible_before_block(self):
        with audit.KeyViewer(self.home) as viewer:
            json.load(self.http.open(viewer.url.replace('index.html', 'view?page=1')))
        text = audit.export_text(self.home, {})
        for stage in ('labels','health','recovery_links','attachment_warnings','issues','page_sizes','task_rows','intake_rows','event_rows','crypto'):
            self.assertIn('stage='+stage, text)
        t = audit._RequestTrace(self.home, 'view', 'c'*32, {})
        t.stage('statistics')
        try:
            self.assertIn('stage=statistics · result=start', audit.export_text(self.home, {}))
        finally:
            t.finish()


import os
import test_panel21
import test_console22


@unittest.skipUnless(os.getenv('CODEPOST_BROWSER_TEST'), 'requires Chromium')
class Browser304(unittest.TestCase):
    setUp = test_panel21.Panel21.setUp
    tearDown = test_panel21.Panel21.tearDown
    wait_until = test_console22.Browser.wait_until

    def test_real_download_alone_explains_failure_propagation_and_recovery(self):
        with patch.object(audit, '_stats', side_effect=PermissionError(13, 'private-credential-business')):
            self.page.goto(self.viewer.url+'#diag')
            self.expect(self.page.locator('#startup')).to_contain_text('file_permission')
            self.wait_until('!clientDiagnosticPending')
        self.page.reload()
        self.wait_until('complete && !clientDiagnosticPending')
        self.page.goto(self.viewer.url+'#diag')
        self.wait_until('complete')
        with self.page.expect_download() as download:
            self.page.click('#exportLogs')
        text = download.value.path().read_text(encoding='utf-8-sig')
        for token in ('statistics','file_permission','errno=13','client_view','恢复','ms='):
            self.assertIn(token, text)
        self.assertNotIn('private-credential-business', text)
        # Pair front/server only using the exported TXT, not a separate JSONL.
        import re
        failed = next(line for line in text.splitlines() if 'action=view' in line and 'category=file_permission' in line)
        rid = re.search(r'request_id=([a-f0-9]{32})', failed)[1]
        self.assertTrue(any('action=client_view' in line and rid in line and 'result=error' in line for line in text.splitlines()))


@unittest.skipUnless(os.getenv('CODEPOST_GUI_TEST'), 'requires graphical desktop')
class Desktop304(unittest.TestCase):
    setUp = Export304.setUp

    def test_about_export_button_works_without_browser_and_locked_db(self):
        import tkinter as tk
        from tkinter import ttk
        from unittest.mock import Mock
        from test_post import C
        target = self.home/'about.txt'
        desk.save(self.home/'settings.json', C)
        failures = []
        def walk(widget):
            yield widget
            for child in widget.winfo_children():
                yield from walk(child)
        def inspect(root):
            try:
                tabs = next(w for w in walk(root) if isinstance(w, ttk.Notebook))
                tabs.select(3)
                root.update()
                button = next(w for w in walk(root) if isinstance(w, ttk.Button) and w.cget('text')=='导出排障日志')
                self.assertTrue(button.winfo_viewable())
                with closing(sqlite3.connect(self.home/'queue.db')) as writer:
                    writer.execute('BEGIN EXCLUSIVE')
                    button.invoke()
                    writer.rollback()
                self.assertIn('主库部分不可用', target.read_text(encoding='utf8'))
            except Exception as exc:
                failures.append(exc)
            finally:
                root.quit()
        with patch.dict(os.environ, CODEPOST_PROFILE_DIR=str(self.home/'profile')), patch.object(desk,'home',self.home), patch.object(desk,'credential',return_value='saved'), patch.object(desk,'safety_notice',side_effect=lambda root,proceed,leave:proceed()), patch('tray.Tray',return_value=Mock(events=[],available=False,secondary=False)), patch.object(tk.Tk,'mainloop',inspect), patch('tkinter.filedialog.asksaveasfilename',return_value=str(target)), patch('tkinter.messagebox.showinfo'):
            desk.gui()
        self.assertFalse(failures, failures)

    def test_startup_export_button_works_with_hidden_root_and_locked_db(self):
        import tkinter as tk
        from tkinter import ttk
        profile = self.home/'profile.json'
        profile.write_text(json.dumps({'data_dir': str(self.home)}))
        target = self.home/'desktop.txt'
        with audit.Diagnostic(self.home, 'view') as trace:
            trace.stage('db_connect')
        root = tk.Tk()
        root.withdraw()
        def walk(widget):
            yield widget
            for child in widget.winfo_children():
                yield from walk(child)
        errors = []
        def invoke():
            try:
                buttons = {w.cget('text'): w for w in walk(root) if isinstance(w, ttk.Button)}
                buttons['导出排障日志'].invoke()
                buttons['取消启动'].invoke()
            except Exception as exc:
                errors.append(type(exc).__name__)
                root.destroy()
        try:
            with closing(sqlite3.connect(self.home/'queue.db')) as writer, patch.object(desk, 'profile_path', return_value=profile), patch('tkinter.filedialog.asksaveasfilename', return_value=str(target)), patch('tkinter.messagebox.showinfo'):
                writer.execute('BEGIN EXCLUSIVE')
                root.after(150, invoke)
                self.assertIsNone(desk.startup_dialog(root))
                writer.rollback()
            self.assertFalse(errors)
            self.assertIn('主库部分不可用', target.read_text(encoding='utf8'))
            self.assertIn('action=view', target.read_text(encoding='utf8'))
        finally:
            root.destroy()


if __name__ == '__main__':
    unittest.main()
