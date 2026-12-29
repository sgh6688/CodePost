import http.client
import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import audit
import post
from test_post import C, mail


class Manual(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.home / 'settings.json').write_text(json.dumps(C), encoding='utf8')
        self.db = self.enterContext(closing(post.open_db(self.home / 'queue.db')))
        self.viewer = self.enterContext(audit.KeyViewer(self.home))
        url = urlsplit(self.viewer.url)
        self.base = url.path.rsplit('/', 1)[0] + '/'
        self.origin = 'http://' + url.netloc

    def request(self, path, data=None, **headers):
        with closing(http.client.HTTPConnection('127.0.0.1', self.viewer.port, timeout=4)) as conn:
            if data is None:
                conn.request('GET', path, headers=headers)
            else:
                conn.request('POST', path, json.dumps(data),
                             {'Origin': self.origin, 'Content-Type': 'application/json', **headers})
            result = conn.getresponse()
            return result.status, result.read()

    def api(self, name, data=None):
        status, body = self.request(self.base + name, data or {})
        self.assertEqual(status, 200)
        return body.decode('utf8') if name == 'export' else json.loads(body)

    def test_unconfigured_console_has_no_live_jobs(self):
        post.enqueue(self.db, mail(), C)
        (self.home / 'settings.json').unlink()
        self.assertEqual(self.api('status'), dict(running=0, limit=3, queued=0, items=[]))

    def test_scheduler_routes(self):
        from types import SimpleNamespace
        scheduler = SimpleNamespace(status=lambda folder, c: [c['key']], cancel=lambda folder, n: n == 7)
        with patch.dict('sys.modules', scheduler=scheduler), patch.object(audit, 'export_logs', create=True,
                                                                         side_effect=lambda folder, d: [audit.diagnostic_row(d['kind'], '2026-01-01 09:00:00', '队列', '#7 入队', 'INFO')]):
            self.assertEqual(self.api('status'), [C['key']])
            self.assertTrue(self.api('export', {'kind': 'task'}).endswith('2026-01-01 09:00:00 INFO 队列 #7 入队\r\n'))
            self.assertEqual(self.request(self.base+'export', {})[0], 403)
            for value in (False, 'true', 1):
                self.assertEqual(self.request(self.base + 'cancel', {'confirmed': value, 'id': 7})[0], 403)
            self.assertEqual(self.api('cancel', {'confirmed': True, 'id': '7'}), {'ok': True})

    def mailbox(self):
        box = self.enterContext(patch('post.inbox')).return_value.__enter__.return_value
        self.enterContext(patch('desk.credential', return_value='never-send'))
        self.validity = b'42'
        box.response.side_effect = lambda name: (name, [self.validity if name == 'UIDVALIDITY' else b'5'])
        self.messages = {1: mail('1'), 2: mail('2', text='private-body'),
                         3: mail('3', sender='other@example.org'), 4: mail('4', **{'Auto-Submitted': 'auto-replied'})}
        self.reads = []

        def command(name, uid, part, *rest):
            if name == 'SEARCH':
                return 'OK', [' '.join(map(str, sorted(self.messages))).encode()]
            self.assertIn('BODY.PEEK', part)
            if 'HEADER' not in part:
                self.reads.append(int(uid))
            raw = self.messages[int(uid)].as_bytes()
            return 'OK', [(b'', raw.partition(b'\n\n')[0] + b'\n\n' if 'HEADER' in part else raw)]
        box.uid.side_effect = command

    def test_isolated_scan_failure(self):
        self.mailbox()
        self.messages[1] = mail('1', text='正文\n    缩进\n> 口令：not-visible')
        original = post.fetch_headers
        def broken(box, uid):
            if uid == b'2':
                raise ValueError('private failure')
            return original(box,uid)
        with patch.object(post, 'fetch_headers', broken):
            scanned = self.api('scan', {'preview': True})
        self.assertEqual(scanned['failed'], 1)
        item, = scanned['items']
        self.assertNotIn('not-visible', item['summary'])
        body = self.api('preview', {'ticket':item['ticket']})['body']
        self.assertIn('    缩进', body)
        self.assertNotIn('not-visible', body)

    def test_conflicting_password_reply(self):
        # 3.0.0 single mailbox: a self-mail whose conflicting references cannot
        # be resolved to a unique outgoing id is not offered as a candidate,
        # so its bare key never reaches the console or the queue.
        self.mailbox()
        rid, other = '<prompt@example.org>', '<other@example.org>'
        with self.db as db:
            db.executemany("""INSERT INTO jobs(account,owner,mid,rid,subject,question,state,delivery)
                VALUES(?,?,?,?,'主题','任务','已有答复','SMTP已接收')""",
                [(C['account'], C['allow'][0], str(n), r) for n,r in enumerate((rid, other))])
            db.execute('INSERT INTO envelopes(job,encrypted,waiting) VALUES(1,1,1)')
        for n, (parent, tail) in enumerate(((rid, other), (other, rid)), 1):
            self.messages[n] = mail(str(n), parent=parent, References=tail, text='bare-never-show')
        items = self.api('scan', {'preview': True, 'searchable': True})['items']
        self.assertEqual(items, [])
        for n in (1,2):
            post.enqueue(self.db, self.messages[n], C)
        self.assertNotIn('bare-never-show', '\n'.join(self.db.iterdump()))
        self.assertEqual(tuple(self.db.execute('SELECT waiting,consumed FROM envelopes').fetchone()), (1,0))
        self.assertEqual(self.db.execute('SELECT count(*) FROM jobs').fetchone()[0], 2)

    def test_preview_password_reply(self):
        self.mailbox()
        rid = '<prompt@example.org>'
        with self.db as db:
            db.execute("""INSERT INTO jobs(account,owner,mid,rid,subject,question,state,delivery)
                VALUES(?,?,'original',?,'主题','任务','已有答复','SMTP已接收')""",
                       (C['account'], C['allow'][0], rid))
            db.execute('INSERT INTO envelopes(job,encrypted,waiting) VALUES(1,1,1)')
        self.messages[2] = mail('2', parent=rid, text='bare-never-show\n> 请回复口令')
        self.messages[1] = mail('1', References=rid, text='bare-never-show')
        items = self.api('scan', {'preview': True})['items']
        self.assertEqual(len(items), 2)
        for item in items:
            body = self.api('preview', {'ticket': item['ticket']})['body']
            for text in (item['summary'], body):
                self.assertNotIn('bare-never-show', text)
                self.assertIn('已隐藏', text)
        self.assertEqual(tuple(db.execute('SELECT waiting,consumed FROM envelopes').fetchone()), (1,0))
        self.assertEqual(db.execute('SELECT count(*) FROM jobs').fetchone()[0], 1)
        for table in ('intake', 'cursor'):
            self.assertFalse(db.execute('SELECT * FROM ' + table).fetchall())
        self.assertNotIn('bare-never-show', str([row[0] for row in db.execute('SELECT detail FROM ops')]))

    def test_searchable_batch(self):
        self.mailbox()
        self.messages[2] = mail('2', subject='[OC] ' + '长'*150 + '主题尾',
                                Date='Fri, 10 Apr 2026 23:46:02 -0400',
                                text='口令：never-show\n' + '中'*70000 + '正文尾')
        result = self.api('scan', {'preview': True, 'searchable': True})
        self.assertEqual(result.get('scanned'), 4)
        first, second = result['items']
        self.assertIn('主题尾', first['subject'])
        self.assertIn('正文尾', first['searchText'])
        self.assertNotIn('never-show', str(result))
        self.assertEqual(first['sent'], '2026-04-11T03:46:02+00:00')
        self.assertIsNone(second['sent'])
        self.assertEqual(self.reads, [2, 1])
        # A matching ticket must not override a later configuration change:
        # the subject marker changed, so the ticketed mail no longer passes
        # admission and nothing is accepted.
        (self.home / 'settings.json').write_text(json.dumps(dict(C, key='[另]')), encoding='utf8')
        self.assertEqual(self.api('enqueue', {'selected': [first['ticket']]})['accepted'], 0)
        for table in ('jobs', 'cursor', 'intake'):
            self.assertFalse(self.db.execute('SELECT * FROM ' + table).fetchall())

    def test_preview(self):
        self.mailbox()
        self.messages[2] = mail('2', text='口令：never-show\n正文  内容' + '中'*300 + '末尾')
        self.messages[1].add_attachment(b'abc', maintype='application', subtype='pdf', filename='a.pdf')
        first, second = self.api('scan', {'preview': True})['items']
        self.assertNotIn('never-show', str(first))
        self.assertIn('正文 内容', first['summary'])
        self.assertNotIn('末尾', first['summary'])
        self.assertEqual(second['files'], 1)
        self.messages[1] = mail('changed')
        self.assertIn('error', self.api('preview', {'ticket': second['ticket']}))
        body = self.api('preview', {'ticket': first['ticket']})['body']
        self.assertIn('末尾', body)
        self.assertNotIn('never-show', body)
        for table in ('jobs', 'cursor', 'intake'):
            self.assertFalse(self.db.execute('SELECT * FROM ' + table).fetchall())

    def test_scan_and_select(self):
        self.mailbox()
        result = self.api('scan')
        self.assertNotIn('private-body', str(result))
        self.assertNotIn('never-send', str(result))
        self.assertEqual(self.reads, [])
        self.assertEqual([r['uid'] for r in result['items']], [2, 1])
        selected = {'selected': [result['items'][0]['ticket']]}
        self.assertEqual(self.api('enqueue', selected)['accepted'], 1)
        self.assertEqual(self.reads, [2])
        self.assertFalse(self.db.execute('SELECT * FROM cursor').fetchall())
        self.assertEqual(self.db.execute('SELECT mid FROM jobs').fetchone()[0], '<2@example.org>')
        self.assertEqual([r['uid'] for r in self.api('scan')['items']], [1])

    @unittest.skipUnless(__import__('os').environ.get('CODEPOST_BROWSER_TEST'), 'requires Chromium')
    def test_scan_filters(self):
        import os
        from playwright.sync_api import sync_playwright
        self.mailbox()
        for uid in range(5, 33):
            self.messages[uid] = mail(str(uid), sender='other@example.org')
        self.messages[32] = mail('32', subject='[OC] Quarterly', Date='Fri, 10 Apr 2026 23:46:02 -0400',
                                 text='中'*500 + 'NeedleTail')
        self.messages[32].add_attachment(b'abc', maintype='application', subtype='pdf', filename='a.pdf')
        self.messages[31] = mail('31')
        self.messages[1] = mail('1', text='NeedleTail')
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get('CODEPOST_CHROMIUM'), headless=True)
            page = browser.new_page(timezone_id='Asia/Shanghai')
            page.set_default_timeout(4000)
            posts = []
            page.on('request', lambda req: posts.append(req.post_data or ''))
            page.goto(self.viewer.url)
            page.click('#t-flow')
            page.click('#scanInbox')
            page.wait_for_selector('#uid-32')
            self.assertNotIn(self.base.strip('/'),page.evaluate('JSON.stringify(localStorage)'))
            rows = page.locator('#inboxList .preview-row:visible')
            self.assertEqual(rows.count(), 2)
            self.assertIn('2026-04-11 11:46', rows.first.inner_text())
            self.assertIn('附件 1', rows.first.inner_text())
            self.assertNotIn('NeedleTail', page.text_content('#inboxList'))
            page.check('#uid-31')
            q = page.locator('#inboxQuery')
            q.fill('quarterly')
            self.assertEqual(rows.count(), 1)
            self.assertTrue(page.is_disabled('#queueSelected'))
            q.fill(C['allow'][0].upper())
            self.assertEqual(rows.count(), 0)  # sender is no longer a search field
            q.fill('')
            self.assertEqual(rows.count(), 2)
            self.assertFalse(page.is_checked('#uid-31'))
            page.fill('#inboxStart', '2026-04-11T11:46')
            page.fill('#inboxEnd', '2026-04-11T11:46')
            self.assertEqual(rows.count(), 1)
            page.fill('#inboxEnd', '2026-04-11T11:45')
            self.assertEqual(rows.count(), 0)
            self.assertIn('早于', page.inner_text('#inboxCount'))
            page.click('#inboxReset')
            q.fill('needletail')
            self.assertEqual(rows.count(), 1)
            self.assertEqual(self.reads, [32, 31])
            page.check('#uid-32')
            page.click('#olderInbox')
            page.wait_for_selector('#uid-1')
            self.assertEqual(q.input_value(), 'needletail')
            self.assertEqual(rows.count(), 1)
            self.assertTrue(page.is_disabled('#queueSelected'))
            self.assertFalse(page.is_visible('#olderInbox'))
            self.assertIn('2 封', page.inner_text('#inboxHint'))
            page.click('#closeInbox')
            self.assertEqual(q.input_value(), '')
            self.assertNotIn('needletail', str(posts))
            self.assertNotIn('needletail', '\n'.join(self.db.iterdump()))
            self.assertFalse(self.db.execute('SELECT * FROM intake').fetchall())
            browser.close()

    @unittest.skipUnless(__import__('os').environ.get('CODEPOST_BROWSER_TEST'), 'requires Chromium')
    def test_checkboxes(self):
        from playwright.sync_api import sync_playwright
        import os
        self.mailbox()
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get('CODEPOST_CHROMIUM'))
            page = browser.new_page()
            page.set_default_timeout(3500)
            page.goto(self.viewer.url)
            page.click('#t-flow')
            page.click('#scanInbox')
            choices = page.locator('#inboxList input')
            choices.first.wait_for()
            self.assertEqual(choices.count(), 2)
            self.assertTrue(page.is_disabled('#queueSelected'))
            choices.first.check()
            self.assertNotIn('private-body', page.text_content('#inboxList'))
            page.locator('#inboxList button').first.click()
            page.locator('#inboxList pre').first.wait_for()
            self.assertIn('private-body', page.inner_text('#inboxList'))
            self.assertFalse(self.db.execute('SELECT * FROM intake').fetchall())
            page.click('#privacy')
            self.assertFalse(page.is_visible('#closeInbox'))
            self.assertFalse(page.is_visible('#inboxList pre'))
            page.click('#privacy')
            page.click('#closeInbox')
            self.assertEqual(page.inner_text('#inboxHint'), '')
            self.assertEqual(choices.count(), 0)
            self.assertTrue(page.is_disabled('#queueSelected'))
            page.click('#scanInbox')
            choices.first.wait_for()
            self.assertFalse(choices.first.is_checked())
            choices.first.check()
            page.click('#queueSelected')
            page.get_by_text('新增流水 1 条', exact=False).first.wait_for()
            self.assertEqual(self.reads, [2, 1, 2, 2, 1, 2])
            browser.close()

    @unittest.skipUnless(__import__('os').environ.get('CODEPOST_BROWSER_TEST'), 'requires Chromium')
    def test_live_queue_and_history(self):
        import os, scheduler, desk
        from playwright.sync_api import sync_playwright
        cfg = desk.load(self.home/'settings.json')
        self.assertEqual((cfg.get('concurrency'),cfg.get('timeout_minutes')),('3','60'))
        for i in range(3):
            post.enqueue(self.db, mail(str(i+11)), C)
        scheduler.claim(self.db,C,'model')
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get('CODEPOST_CHROMIUM'))
            page=browser.new_page();page.set_default_timeout(4000);page.goto(self.viewer.url)
            page.get_by_text('运行 1/3 · 排队 2',exact=True).wait_for()
            page.on('dialog',lambda d:d.accept())
            page.click('#liveQueue button')
            page.get_by_text('正在终止',exact=False).first.wait_for()
            self.assertEqual(self.db.execute('select job from claims where cancelled=1').fetchone()[0],1)
            order=page.evaluate("""()=>{const box=document.createElement('div');
              const g=[3,1,2].map(id=>({id,received:'2026-01-0'+id,attachments:[]}));
              renderTaskDetail(box,g[0],g);return Array.from(box.querySelectorAll('section[data-ref]'),e=>e.dataset.ref)}""")
            self.assertEqual(order,['1','2','3'])
            browser.close()

    def test_open_console(self):
        import desk
        with patch.object(desk.os, 'startfile', create=True) as launch:
            desk.open_console(self.viewer)
            launch.assert_called_once_with(self.viewer.url)

    def test_stale_selection(self):
        self.mailbox()
        ticket = self.api('scan')['items'][0]['ticket']
        self.validity = b'99'
        for ids in ([], ['2'], [ticket, ticket], [ticket]):
            self.assertEqual(self.request(self.base + 'enqueue', {'selected': ids})[0], 403)
        self.assertFalse(self.reads)
        self.validity = b'42'
        self.messages[2] = mail('replacement')
        self.assertEqual(self.api('enqueue', {'selected': [ticket]})['accepted'], 0)
        self.assertFalse(self.db.execute('SELECT * FROM jobs').fetchall())

    def test_automatic_manual_race(self):
        import threading
        from concurrent.futures import ThreadPoolExecutor
        self.mailbox()
        ticket = self.api('scan')['items'][0]['ticket']
        with self.db:
            self.db.execute('INSERT INTO cursor VALUES(?,1)', (json.dumps([C['account'], C['imap'], 42]),))
        barrier = threading.Barrier(2, timeout=3)
        fetch = post.fetch

        def overlap(box, uid, c):
            if int(uid) == 2:
                barrier.wait()
            return fetch(box, uid, c)
        with patch('post.fetch', overlap), ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self.api, 'enqueue', {'selected': [ticket]})
            post.poll(self.db, C, 'never-send')
            future.result()
        for table in ('intake', 'jobs'):
            self.assertEqual(self.db.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0], 1)
        self.assertEqual([r['uid'] for r in self.api('scan')['items']], [1])

    def test_manual_intake_excludes_worker_recovery(self):
        import desk
        self.mailbox()
        ticket = self.api('scan')['items'][0]['ticket']
        handle = desk.lock_open(self.home,'admission.lock')
        try:
            self.assertNotEqual(self.request(self.base+'enqueue',{'selected':[ticket]})[0],200)
            self.assertIsNone(self.db.execute('SELECT 1 FROM jobs').fetchone())
        finally:
            desk.lock_close(handle)
        self.assertEqual(self.api('enqueue',{'selected':[ticket]})['accepted'],1)

    def test_scan_never_runs_worker_recovery(self):
        self.mailbox()
        with self.db:
            self.db.execute("INSERT INTO jobs(account,owner,mid,state) VALUES('a','b','old','处理中')")
        self.api('scan')
        self.assertEqual(self.db.execute('SELECT state FROM jobs').fetchone()[0], '处理中')

    def test_scheduler_cannot_take_partially_admitted_mail(self):
        import scheduler
        self.mailbox()
        ticket = self.api('scan')['items'][0]['ticket']
        observed = []
        original = post.mail_attachments

        def inspect(*args):
            with closing(scheduler.connect(self.home)) as worker:
                observed.append(scheduler.claim(worker, C))
            return original(*args)
        with patch('post.mail_attachments', inspect):
            self.api('enqueue', {'selected': [ticket]})
        self.assertEqual(observed, [None])
        self.assertIsNotNone(scheduler.claim(self.db, C))

    def test_rate_includes_concurrent_automatic_intake(self):
        self.mailbox()
        settings = dict(C, rate_limit_pm=1)
        (self.home / 'settings.json').write_text(json.dumps(settings), encoding='utf8')
        ticket = self.api('scan')['items'][0]['ticket']
        with self.db:
            self.db.execute('INSERT INTO intake(account,owner,mid,stamp) VALUES(?,?,?,?)',
                            (C['account'], C['allow'][0], '<earlier@example.org>', post.stamp_now()))
        with patch('post.smtp'):
            self.api('enqueue', {'selected': [ticket]})
        self.assertEqual(self.db.execute('SELECT disposition FROM intake WHERE uid=2').fetchone()[0], '限流')
        self.assertFalse(self.db.execute('SELECT * FROM jobs').fetchall())

    def test_first_manual_scan_before_worker_started(self):
        import sqlite3
        self.mailbox()
        self.db.close()
        path = self.home / 'queue.db'
        path.unlink()
        with closing(sqlite3.connect(path)):
            pass
        ticket = self.api('scan')['items'][0]['ticket']
        with patch('audit.capacity', return_value='暂停收信'):
            self.assertNotEqual(self.request(self.base + 'enqueue', {'selected': [ticket]})[0], 200)
        self.assertFalse(self.reads)
        self.assertEqual(self.api('enqueue', {'selected': [ticket]})['accepted'], 1)

    def test_scan_filters_loop_and_duplicate_candidates(self):
        self.mailbox()
        c = dict(C, allow=C['allow']+[C['account']])
        (self.home / 'settings.json').write_text(json.dumps(c), encoding='utf8')
        self.messages[3] = mail('3', sender=C['account'], subject='Re: [OC] hello')
        self.messages[4] = self.messages[1]
        self.assertEqual([row['uid'] for row in self.api('scan')['items']], [4, 2])

    def test_close_drains_active_requests_before_storage_switch(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        import time
        started, finished = Event(), Event()

        def export(*args):
            started.set()
            time.sleep(.25)
            finished.set()
            return []
        with patch.object(audit, 'export_logs', side_effect=export), ThreadPoolExecutor(1) as pool:
            with audit.KeyViewer(self.home) as viewer:
                self.viewer = viewer
                url = urlsplit(viewer.url)
                self.origin, self.base = 'http://' + url.netloc, url.path.rsplit('/', 1)[0] + '/'
                future = pool.submit(self.api, 'export', {'kind':'system'})
                self.assertTrue(started.wait(2))
            self.assertTrue(finished.is_set())
            self.assertEqual(future.result(), '')

    def test_http_local_file_actions(self):
        import os
        msg=mail('doc')
        msg.add_attachment(b'sample',maintype='application',subtype='octet-stream',filename='demo.txt')
        post.enqueue(self.db,msg,C)
        num,stored=self.db.execute('SELECT id,stored FROM attachments').fetchone()
        path=self.home/'attachments'/stored
        audit.log(self.home,'任务','#1 入队')
        with patch.object(os,'startfile',create=True) as launch:
            self.assertEqual(self.request(self.base+'attachment/'+str(num)),(200,b'sample'))
            launch.assert_not_called()
            self.api('folder',{'id':num})
            launch.assert_called_once_with(path.parent.resolve())
            self.api('log',{'kind':'task'})
            self.assertEqual(launch.call_args.args[0],audit.log_path(self.home,'task').resolve())
            self.assertEqual(self.request(self.base+'log',{'kind':'../settings.json'})[0],403)
            with self.db:
                self.db.execute("UPDATE attachments SET stored='../settings.json'")
            self.assertEqual(self.request(self.base+'attachment/'+str(num))[0],403)
            self.assertEqual(self.request(self.base+'folder',{'id':num})[0],403)
            self.assertEqual(launch.call_count,2)

    def test_protected_view_and_static_files_do_not_persist_business_data(self):
        post.enqueue(self.db, mail(text='private-view-marker'), C)
        legacy=self.home/'console'; legacy.mkdir()
        previous=legacy/'records.html'; previous.write_text('old private data')
        for asset in ['index.html','index.html?page=1','app.js','style.css']:
            status, data = self.request(self.base + asset)
            self.assertEqual(status,200,asset)
            self.assertNotIn(b'private-view-marker',data)
            self.assertNotIn(self.viewer.info['events'].encode(),data)
        self.assertEqual(self.request(self.base+'view?page=1', Origin='null')[0],403)
        self.assertEqual(self.request(self.base+'view', Origin='https://example.org')[0],403)
        status, data=self.request(self.base+'view?page=1')
        self.assertEqual(status,200)
        self.assertIn('private-view-marker',json.loads(data)['jobs'][0]['question'])
        post.enqueue(self.db, mail('2', text='updated-view-marker'), C)
        self.assertIn(b'updated-view-marker',self.request(self.base+'view?page=1')[1])
        self.assertEqual(previous.read_text(),'old private data')
        self.assertEqual(list(legacy.iterdir()),[previous])
        self.assertEqual(self.request(self.base+'view?page=1&page=2')[0],403)
        self.assertEqual(self.request(self.base+'view',Host='elsewhere')[0],403)

    def test_local_page(self):
        self.assertEqual(self.viewer.server.server_address[0], '127.0.0.1')
        self.assertEqual(self.request(self.base + 'index.html')[0], 200)
        for path in ['/records.html',self.base+'records.html',self.base+'settings.json',self.base+'view?page=0',self.base+'view?page=-1', self.base + '../settings.json', self.base + '%2e%2e/queue.db']:
            self.assertEqual(self.request(path)[0], 403)
        self.assertEqual(self.request(self.base + 'index.html', Host='elsewhere')[0], 403)
        for headers in [{'Origin': 'null'}, {'Origin': 'https://example.org'}, {'Host': 'elsewhere'},
                        {'Content-Type': 'text/plain'}]:
            self.assertEqual(self.request(self.base + 'scan', {}, **headers)[0], 403)
        self.assertEqual(self.request('/scan', {})[0], 403)