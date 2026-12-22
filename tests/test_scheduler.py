from contextlib import closing
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import post
from test_post import B, C, mail


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.folder / 'queue.db'
        self.db = self.enterContext(closing(post.open_db(self.path)))
        self.c = dict(C, concurrency='2', timeout_minutes='7', cross_mail='是')

    def test_rate_alert_atomic_reservation(self):
        import scheduler
        from concurrent.futures import ThreadPoolExecutor
        c = dict(self.c, rate_limit_pm=1)
        post.enqueue(self.db,mail(),c)
        sends=[]
        started, finish = threading.Event(), threading.Event()
        def slow(msg):
            sends.append(msg);started.set();finish.wait(3)
        def automatic():
            with closing(scheduler.connect(self.folder)) as db:
                post.enqueue(db,mail('2'),c,send_notice=slow)
        with ThreadPoolExecutor(1) as pool:
            future=pool.submit(automatic)
            try:
                self.assertTrue(started.wait(2))
                post.enqueue(self.db,mail('3'),c,send_notice=sends.append)
            finally:
                finish.set()
            future.result()
        self.assertEqual(len(sends),1)

    def test_smtp_per_session_order(self):
        import scheduler
        for n,sid in enumerate(('ses_a','ses_a','ses_b'),1):
            post.enqueue(self.db,mail(str(n)),self.c)
            with self.db:
                self.db.execute("UPDATE jobs SET state='已有答复',sid=?,result='ok',delivery='待投递' WHERE rowid=?",(sid,n))
        self.assertEqual(scheduler.claim(self.db,self.c,'send')['rowid'],1)
        self.assertEqual(scheduler.claim(self.db,self.c,'send')['rowid'],3)
        self.assertIsNone(scheduler.claim(self.db,self.c,'send'))

    def test_limits(self):
        for key, value in [('concurrency','9'), ('timeout_minutes','0'), ('timeout_minutes','241'), ('concurrency',True)]:
            with self.assertRaises(ValueError):
                post.validate(dict(C, **{key:value}))
        post.validate(self.c)
    def test_oldest_runnable(self):
        post.enqueue(self.db, mail(), self.c)
        post.step(self.db, self.c, lambda:'ses_a', lambda *_:'ok', lambda m:None)
        rid = self.db.execute('SELECT rid FROM jobs').fetchone()[0]
        for i, sender in enumerate([B, C['allow'][0], B], 2):
            post.enqueue(self.db, mail(str(i), sender=sender, parent=rid), self.c)
        for i in [5,6]:
            post.enqueue(self.db, mail(str(i), sender=B), self.c)
        import scheduler
        with closing(scheduler.connect(self.folder)) as other:
            claim = lambda db: scheduler.claim(db, self.c, 'model')
            self.assertEqual(claim(other)['rowid'], 2)
            self.assertEqual(claim(self.db)['rowid'], 5)
            self.assertIsNone(claim(other))
            info = scheduler.status(self.folder, self.c)
            self.assertEqual((info['running'], info['queued']), (2, 3))
            self.assertIn('会话', info['items'][1]['reason'])
            scheduler.release(other, 5)
            self.assertEqual(claim(self.db)['rowid'], 5)

    def test_cancel_isolated_and_plain(self):
        import scheduler
        post.enqueue(self.db, mail(text='private',subject='[OC] secret'), self.c)
        with self.db:
            self.db.execute('INSERT INTO envelopes(job,encrypted) VALUES(1,1)')
        entered, unblock = threading.Event(), threading.Event()
        sent = []
        def ask(*args):
            entered.set()
            unblock.wait(4)
            return 'private answer'
        def work():
            with closing(scheduler.connect(self.folder)) as db:
                post.step(db, self.c, lambda:'ses_a', ask, sent.append)
        worker = threading.Thread(target=work)
        with patch('sealed.forget'), patch('sealed.pack', side_effect=AssertionError()):
            worker.start()
            try:
                self.assertTrue(entered.wait(2))
                self.assertTrue(scheduler.cancel(self.folder, 1))
                self.assertFalse(scheduler.cancel(self.folder, 1))
                worker.join(2)
                self.assertFalse(worker.is_alive())
                self.assertEqual(scheduler.status(self.folder, self.c)['running'], 0)
            finally:
                unblock.set()
                worker.join(3)
        self.assertEqual(len(sent), 1)
        self.assertFalse(sent[0].is_multipart())
        self.assertNotIn('secret', str(sent[0]['Subject']))
        for value in ['#1','手动','停止等待','耗时','7 分钟','部分','核对','完整']:
            self.assertIn(value, sent[0].get_content())
        self.assertNotIn('private', sent[0].get_content())
        self.assertFalse(post.step(self.db, self.c, None, None, sent.append))

    def test_worker_keeps_polling(self):
        import desk
        from unittest.mock import Mock
        desk.save(self.folder/'settings.json', self.c)
        clock = Mock()
        clock.monotonic.return_value = 0
        def advance(seconds):
            # Advance the simulated poll interval only after the independent
            # delivery completes. Real SQLite commits vary across runners.
            if clock.monotonic.return_value == 0:
                for event in (long, smtp, short):
                    if not event.wait(8):
                        release.set()
                        break
            clock.monotonic.return_value += seconds
        clock.sleep.side_effect = advance
        long, short, smtp, release = (threading.Event() for _ in range(4))
        checks = []
        def poll(db, c, pw, emit):
            if not checks:
                for name in ['long','short','third']:
                    post.enqueue(db, mail(name,text=name), c)
                post.enqueue(db, mail('rate'), dict(c, rate_limit_pm=1), send_notice=send)
                checks.append('first')
            else:
                checks.append((long.is_set(), short.is_set(), smtp.is_set(), release.is_set()))
                release.set()
                (self.folder/'stop').touch()
            return '正常'
        def ask(sid, question):
            if 'long' in question:
                long.set()
                if not release.wait(15):
                    release.set()
            return 'answer'
        def send(msg):
            if 'rate@' in msg['In-Reply-To']:
                smtp.set()
                if not release.wait(15):
                    release.set()
            if 'short@' in msg['In-Reply-To']:
                short.set()
        api = Mock()
        api.tick.side_effect = lambda: release.wait(15) or release.set()
        api.create.side_effect = iter(['ses_a','ses_b','ses_c'])
        api.ask.side_effect = ask
        with patch.object(desk,'home',self.folder), patch.object(desk,'time',clock), patch.object(desk,'record'), \
             patch.object(desk,'snapshot'), patch.object(desk,'credential',return_value='pw'), \
             patch.object(desk,'service',return_value=api), patch('post.poll',side_effect=poll), \
             patch('post.smtp',side_effect=lambda c,pw,m,*args:send(m)):
            desk.worker()
        self.assertEqual(checks,['first',(True,True,True,False)])

    def test_later_batch_cancel_releases_only_one_slot(self):
        import scheduler
        from unittest.mock import Mock
        post.enqueue(self.db, mail(), self.c)
        post.step(self.db, self.c, lambda: 'ses_root', lambda *_: 'ok', lambda _: None)
        root = self.db.execute('SELECT rid FROM jobs').fetchone()[0]
        post.enqueue(self.db, mail('slow', parent=root, text='slow-work'), self.c)
        slow, other, short, release, follow = (threading.Event() for _ in range(5))
        seen, sent = [], []

        def ask(sid, question):
            seen.append(sid)
            if 'slow-work' in question:
                slow.set()
                release.wait(10)
            elif 'other-work' in question:
                other.set()
                release.wait(10)
            elif 'follow-work' in question:
                follow.set()
            return 'complete'

        def send(message):
            sent.append(message['In-Reply-To'])
            if 'short@' in sent[-1]:
                short.set()

        api = Mock()
        api.create.side_effect = iter(['ses_other', 'ses_short'])
        api.ask.side_effect = ask
        pool = scheduler.Pool(self.folder, self.c, api, send, lambda *_: None)
        pool.start(self.db)
        try:
            self.assertTrue(slow.wait(3))
            post.enqueue(self.db, mail('follow', sender=B, parent=root, text='follow-work'), self.c)
            post.enqueue(self.db, mail('other', text='other-work'), self.c)
            post.enqueue(self.db, mail('short', text='short-work'), self.c)
            pool.publish(self.db)
            self.assertTrue(other.wait(3))
            live = scheduler.status(self.folder, self.c)
            self.assertEqual((live['running'], live['queued']), (2, 2))
            self.assertEqual([(r['position'], r['reason']) for r in live['items'] if not r['running']],
                             [(1, '等待同会话前序任务'), (2, '并发已满')])
            self.assertTrue(scheduler.cancel(self.folder, 4))
            self.assertTrue(short.wait(4))
            self.assertFalse(follow.is_set())
            self.assertEqual(seen, ['ses_root', 'ses_other', 'ses_short'])
            release.set()
            self.assertTrue(follow.wait(4))
            self.assertEqual(seen[-1], 'ses_root')
        finally:
            release.set()
            pool.close()
        self.assertIsNone(pool.error)
        self.assertEqual(self.db.execute('SELECT state FROM jobs WHERE rowid=4').fetchone()[0], '处理未知')
        self.assertEqual(len(sent), len(set(sent)))
        self.assertEqual(len(seen), 4)

    def test_cli_and_http_deadlines(self):
        import adapter
        import scheduler
        channel = adapter.Channel(self.folder, lambda *_:None)
        channel.v2 = True
        execution = scheduler.Execution(1, 7, lambda *_:None)
        with patch('scheduler.current', return_value=execution), patch.object(channel, 'call') as call, \
             patch('adapter.parse_answer'), patch('http.client.HTTPConnection') as conn:
            channel.ask('ses_a','q')
            self.assertEqual(call.call_args.args[-1],420)
            api = post.API(self.c,'pw')
            conn.return_value.getresponse.return_value.status = 200
            conn.return_value.getresponse.return_value.read.return_value = b'{}'
            api.request('POST','/session/ses_a/message')
            self.assertEqual(conn.call_args.kwargs['timeout'],20)
            conn.return_value.sock.settimeout.assert_called_once_with(420)
            conn.reset_mock()
            api.request('GET','/global/health')
            conn.return_value.sock.settimeout.assert_not_called()

    def test_idle_tick_during_use(self):
        import managed
        from unittest.mock import Mock
        service = managed.Service(self.folder, lambda *_:None)
        service.proc = Mock()
        service.proc.poll.return_value = None
        service.api = Mock()
        service.api.ask.side_effect = lambda *_: service.tick(service.last+901)
        with patch.object(service,'close') as close, patch.object(service,'ready',return_value=service.api):
            service.ask('ses_a', 'q')
            close.assert_not_called()

    def test_timeout_kills_dedicated_cli_and_logs(self):
        import adapter
        import scheduler
        import sys
        api = adapter.Channel(self.folder, lambda *_:None, executable=sys.executable)
        post.enqueue(self.db, mail(), self.c)
        sent, events = [], []
        def ask(*args):
            return api.call('run', ['-c', 'import time;time.sleep(3)'], timeout=5)
        original = scheduler.Execution.elapsed
        def elapsed(obj):
            seconds = original(obj)
            return 421 if seconds > .65 else (61 if seconds > .25 else seconds)
        with patch.object(scheduler.Execution, 'elapsed', elapsed):
            post.step(self.db, self.c, lambda:'ses_t', ask, sent.append, lambda *a:events.append(a))
        self.assertIn('已终止专用进程', sent[0].get_content())
        self.assertIn('超时', sent[0].get_content())
        self.assertEqual(len([e for e in events if '运行中' in e[1]]), 1)
        self.assertEqual(self.db.execute('SELECT state FROM jobs').fetchone()[0], '处理未知')

    def test_fifo_until_final_commit(self):
        import scheduler
        post.enqueue(self.db, mail(), self.c)
        post.step(self.db, self.c, lambda:'ses_a', lambda *_:'ok', lambda m:None)
        rid = self.db.execute('SELECT rid FROM jobs').fetchone()[0]
        for i, sender in enumerate([B, C['allow'][0], B], 2):
            post.enqueue(self.db, mail(str(i), sender=sender, parent=rid), self.c)
        for i in (5,6):
            post.enqueue(self.db, mail(str(i), sender=B), self.c)
        locked, release = threading.Event(), threading.Event()
        seen = []
        def emit(area, text, level):
            if '#2 收到回答' in text:
                locked.set()
                release.wait(4)
        def work():
            with closing(scheduler.connect(self.folder)) as db:
                post.step(db,self.c,None,lambda sid,q:seen.append(sid) or 'answer',None,emit,lane='model')
        thread = threading.Thread(target=work)
        thread.start()
        try:
            self.assertTrue(locked.wait(2))
            for i in [5,6]:
                post.step(self.db,self.c,lambda:'ses_'+str(i),lambda sid,q:seen.append(sid) or 'answer',None,lane='model')
            self.assertEqual(seen,['ses_a','ses_5','ses_6'])
        finally:
            release.set()
            thread.join(3)
        for i in (3,4):
            job = scheduler.claim(self.db,self.c,'model')
            self.assertEqual(job['rowid'],i)
            with self.db:
                self.db.execute("UPDATE jobs SET state='已有答复' WHERE rowid=?",(i,))
            scheduler.release(self.db,i)

    def test_restart_after_cancel_before_submit(self):
        import scheduler
        post.enqueue(self.db, mail(), self.c)
        scheduler.claim(self.db, self.c, 'model')
        self.assertTrue(scheduler.cancel(self.folder,1))
        self.db.close()
        with closing(post.open_db(self.path)) as db:
            calls, sent = [], []
            post.step(db,self.c,lambda:'ses_x',lambda *_:calls.append('duplicate') or 'answer',sent.append)
            self.assertFalse(calls)
            self.assertIn('未提交',sent[0].get_content())
            self.assertIn('手动',sent[0].get_content())

    def test_restart_encrypted_recovery_and_delivery_unknown(self):
        import scheduler
        for i in range(1,4):
            post.enqueue(self.db, mail(str(i)), self.c)
        scheduler.claim(self.db, self.c, 'model')
        with self.db:
            self.db.execute("UPDATE jobs SET state='处理中',sid='ses_x' WHERE rowid=1")
            self.db.execute('INSERT INTO envelopes(job,encrypted) VALUES(1,1)')
            self.db.execute("UPDATE jobs SET state='已有答复',delivery='发送中' WHERE rowid=2")
        self.db.close()
        sent = []
        with closing(post.open_db(self.path)) as db, patch('sealed.forget'):
            self.assertTrue(post.step(db,self.c,None,None,sent.append,lane='send'))
            self.assertIn('服务曾中断',sent[0].get_content())
            self.assertIn('7 分钟',sent[0].get_content())
            self.assertFalse(sent[0].is_multipart())
            self.assertFalse(post.step(db,self.c,None,None,sent.append,lane='send'))
            self.assertFalse(post.retry(db,self.c,2))
            self.assertEqual(scheduler.claim(db,self.c,'model')['rowid'],3)

    def test_retry_fixed_template_and_account_guard(self):
        post.enqueue(self.db,mail(),self.c)
        def fail(*args):
            raise post.NotSent()
        def unknown(*args):
            raise RuntimeError('sensitive path')
        with self.db:
            self.db.execute('INSERT INTO envelopes(job,encrypted) VALUES(1,1)')
            self.db.execute('UPDATE jobs SET attempt=5')
        sent = []
        with patch('sealed.forget'):
            post.step(self.db,self.c,lambda:'ses_one',unknown,fail)
            with self.db:
                self.db.execute("UPDATE jobs SET result='private result'")
            self.assertFalse(post.retry(self.db,dict(self.c,allow=[B]),1))
            self.assertTrue(post.retry(self.db,self.c,1))
            self.assertFalse(post.retry(self.db,self.c,1))
            post.step(self.db,self.c,None,None,sent.append)
        self.assertEqual(len(sent),1)
        self.assertNotIn('private',sent[0].get_content())
        self.assertNotIn('sensitive',sent[0].get_content())
        self.assertIn('结果未知',sent[0].get_content())

    def test_manual_intake_holds_fifo_not_a_slot(self):
        import scheduler
        post.enqueue(self.db,mail(),self.c)
        post.step(self.db,self.c,lambda:'ses_x',lambda *_:'ok',lambda m:None)
        rid = self.db.execute('SELECT rid FROM jobs').fetchone()[0]
        post.enqueue(self.db,mail('2',parent=rid),self.c,meta={'manual':True})
        post.enqueue(self.db,mail('3',sender=B,parent=rid),self.c)
        post.enqueue(self.db,mail('4'),self.c)
        self.assertEqual(scheduler.claim(self.db,self.c,'model')['rowid'],4)
        # A partially admitted message still has the crash-safe placeholder.
        with self.db:
            self.db.execute("UPDATE jobs SET result='收件处理曾中断，未执行，请重发。' WHERE rowid=2")
        status = scheduler.status(self.folder, self.c)
        self.assertEqual(status['running'], 1)
        self.assertIn('同会话', status['items'][1]['reason'])
        with self.db:
            self.db.execute('UPDATE jobs SET result=NULL WHERE rowid=2')
        scheduler.release(self.db,2)
        self.assertEqual(scheduler.claim(self.db,self.c,'model')['rowid'],2)

    def test_fresh_console_connection(self):
        import scheduler
        with tempfile.TemporaryDirectory() as folder, closing(scheduler.connect(folder)) as db:
            self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name='claims'").fetchone())
            self.assertFalse(scheduler.cancel(folder,1))

    def test_encrypted_timeout_then_success(self):
        try:
            import pyzipper
        except ImportError:
            self.skipTest('optional AES ZIP provider')
        import io
        keys, sent = {}, []
        def credential(name, value=''):
            if value is None:
                return keys.pop(name,None)
            if value:
                keys[name] = value
            return keys[name]
        def timeout(*args):
            raise TimeoutError('/private/password')
        with patch('desk.credential',credential):
            for index, ask in enumerate((timeout,lambda *_:'business result'),1):
                post.enqueue(self.db,mail(str(index),text='加密，口令为 special-pass-123\nhello'),self.c)
                post.step(self.db,self.c,lambda:'ses_'+str(index),ask,sent.append)
        first, second = sent
        self.assertFalse(first.is_multipart())
        self.assertIn('超时',first.get_content())
        self.assertIn('停止等待',first.get_content())
        for token in ['private','password','hello','special-pass-123','ses_']:
            self.assertNotIn(token,first.get_content())
        self.assertNotIn('business result',second.get_body().get_content())
        attachment, = second.iter_attachments()
        with pyzipper.AESZipFile(io.BytesIO(attachment.get_payload(decode=True))) as archive:
            self.assertIn(b'business result',archive.read(archive.namelist()[0],pwd=b'special-pass-123'))
