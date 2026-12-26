import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from threading import Event
from unittest.mock import Mock

import post
import scheduler
from test_post import A, B, C, mail


class Remote(unittest.TestCase):
    def setUp(self):
        import gc
        # Release stale Tk objects on the main thread before worker-thread tests
        # run; otherwise gc may finalize a Tcl interpreter in the pool thread.
        gc.collect()
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = self.enterContext(closing(post.open_db(self.home / 'queue.db')))
        self.sent = []

    def submit(self, mid, text, sender=C['account'], cfg=C, **headers):
        post.enqueue(self.db, mail(mid, sender, text=text, **headers), cfg, send_notice=self.sent.append)

    def test_queries(self):
        # 3.0.0: only the channel mailbox owns tasks, so queries list every
        # task of this mailbox and never another channel's rows.
        self.submit('a', '业务秘密')
        self.submit('b', 'other')
        with self.db:
            self.db.execute("UPDATE jobs SET account='elsewhere' WHERE rowid=2")
        self.submit('c', 'other')
        self.submit('d', 'other')
        with self.db:
            self.db.execute("UPDATE jobs SET account='elsewhere' WHERE rowid=4")
        for i, cmd in enumerate(('最近', '队列', '状态 1', '状态 3', '状态 4', '状态 999')):
            self.submit(str(i), '飞笺 ' + cmd, cfg=dict(C, rate_limit_pm=20))
        self.assertEqual(len(self.sent), 6)
        answers = [m.get_content() for m in self.sent]
        for answer in answers[:3]:
            self.assertIn('#1', answer)
            self.assertNotRegex(answer, '业务秘密|other|#2|#4|@|文档')
        self.assertIn('#3', answers[0])
        self.assertIn('未找到可查询的任务', answers[4])
        self.assertEqual(answers[4], answers[5])
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0], 4)
        self.assertTrue(all(m['Auto-Submitted'] == 'auto-replied' for m in self.sent))

    def test_gate_and_quotes(self):
        cfg = dict(C, rate_limit_pm=1)
        for headers in ({'Auto-Submitted': 'auto-generated'}, {'subject':'wrong'}, {'sender':'no@example.org'}):
            self.submit('1', '飞笺 最近', **headers)
        self.assertFalse(self.sent)
        for mid in ['1','1','2']:
            self.submit(mid, '飞笺 最近', cfg=cfg)
        self.assertEqual([row[0] for row in self.db.execute('SELECT disposition FROM intake ORDER BY id')],
                         ['只读查询','限流'])
        self.assertEqual(len(self.sent), 2)
        for i, text in enumerate(('> 飞笺 最近', '说明\n飞笺 队列', '正文\n-----Original Message-----\n飞笺 最近')):
            self.submit('q'+str(i), text, B)
        self.assertEqual(len(self.sent), 2)

    def test_query_reference_access(self):
        # A read-only query still needs a usable reference; a broken or
        # self-referential original is ignored without a reply.
        self.submit('seed', '业务秘密')
        post.step(self.db, C, lambda: 'sid', lambda *_: 'answer', self.sent.append)
        rid = self.sent.pop()['Message-ID']
        unknown = '<missing@example.org>'
        for mid, headers in (
            ('conflict', {'parent': rid + ' ' + unknown}),
            ('malformed', {'parent': 'broken'}),
        ):
            with self.subTest(mid=mid):
                self.submit(mid, '飞笺 最近', **headers)
                row = self.db.execute('SELECT disposition,job,reply FROM intake ORDER BY id DESC').fetchone()
                self.assertEqual(tuple(row)[1:], (None, None))
                self.assertNotEqual(row['disposition'], '已建任务')
        self.assertFalse(self.sent)
        # Replying to one's own original mail is refused by the single-mailbox
        # anti-loop rule with a fixed notice, never as a query.
        self.submit('original', '飞笺 最近', parent='<seed@example.org>')
        self.assertEqual(len(self.sent), 1)
        self.assertNotIn('#1', self.sent[0].get_content())
        self.sent.clear()
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0], 1)
        self.submit('own', '飞笺 状态 1', parent=rid)
        self.assertEqual(len(self.sent), 1)
        self.assertIn('#1', self.sent[0].get_content())

    def test_query_example_in_password_reply_is_not_a_query(self):
        self.submit('seed', '原任务')
        with self.db:
            self.db.execute("UPDATE jobs SET state='等待口令',delivery='SMTP已接收' WHERE rowid=1")
            self.db.execute('INSERT OR REPLACE INTO envelopes(job,encrypted,waiting,consumed) VALUES(1,1,1,1)')
        rid = self.db.execute('SELECT rid FROM jobs WHERE rowid=1').fetchone()[0]
        self.submit('password', '飞笺 最近', parent=rid)
        row = self.db.execute('SELECT disposition,question,email_text FROM intake ORDER BY id DESC').fetchone()
        self.assertEqual(row['disposition'], '已忽略')
        self.assertFalse(row['question'])
        self.assertNotIn('飞笺 最近', row['email_text'])
        self.assertFalse(self.sent)

    def test_full_pool(self):
        cfg = dict(C, concurrency='1')
        ready, release, answered = Event(), Event(), Event()
        api = Mock()
        api.create.return_value = 'sid'
        def ask(*args):
            ready.set()
            release.wait(10)
            return 'answer'
        api.ask.side_effect = ask
        def send(m):
            if '只读查询' in m['Subject']:
                self.sent.append(m)
                answered.set()
        pool = scheduler.Pool(self.home, cfg, api, send, Mock())
        self.submit('task', 'do work')
        pool.start(self.db)
        try:
            self.assertTrue(ready.wait(5))
            self.submit('query', '飞笺 状态 1', cfg=cfg)
            self.assertTrue(answered.wait(5))
            self.assertIn('处理中', self.sent[0].get_content())
            api.ask.assert_called_once()
        finally:
            release.set()
            pool.close()

    def test_smtp_timing(self):
        self.submit('1', '处理')
        def fail(msg):
            raise post.NotSent()
        post.step(self.db, C, lambda:'sid', lambda *_:'ok', fail)
        with self.db:
            self.db.execute('UPDATE jobs SET due=0')
        post.step(self.db, C, self.fail, self.fail, self.sent.append)
        self.assertTrue(self.db.execute("PRAGMA table_info(delivery_times)").fetchall())
        rows = self.db.execute('SELECT * FROM delivery_times ORDER BY attempt').fetchall()
        self.assertEqual([(x['job'], x['attempt'], x['kind'], x['outcome']) for x in rows],
                         [(1,1,'business','未发送'), (1,2,'business','SMTP已接收')])
        self.assertTrue(all(0 < x['started'] <= x['finished'] <= time.time() for x in rows))

    def test_progress_pool(self):
        cfg = dict(C, progress_notice='5和30分钟')
        ready, release, notified, unblock, final = (Event() for _ in range(5))
        api = Mock()
        api.create.return_value = 'sid'
        def ask(*args):
            ready.set()
            release.wait(15)
            return 'answer'
        api.ask.side_effect = ask
        def send(m):
            self.sent.append(m)
            if m['Auto-Submitted'] == 'auto-generated':
                notified.set()
                unblock.wait(10)
                raise post.NotSent()
            final.set()
        pool = scheduler.Pool(self.home, cfg, api, send, Mock())
        self.submit('task', 'private')
        pool.start(self.db)
        try:
            self.assertTrue(ready.wait(5))
            with self.db:
                self.db.execute('UPDATE claims SET started=?', (time.time()-301,))
            self.assertTrue(notified.wait(4))
            message = self.sent[0]
            content = message.get_content()
            self.assertIn('仍在处理中（#1）', content)
            self.assertRegex(content, '30[1-5] 秒.*60 分钟')
            # Threaded under the original task mail and carrying context.
            self.assertEqual(message['Subject'], 'Re: [OC] 文档')
            self.assertEqual(message['In-Reply-To'], '<task@example.org>')
            self.assertEqual(message['References'], '<task@example.org>')
            self.assertIn('原邮件主题：[OC] 文档', content)
            self.assertIn('任务内容：private', content)
            self.assertNotIn('sid', content)
            self.assertFalse(post.resolve_parent(self.db, cfg, A, message['Message-ID'], '[OC]')[0])
            release.set()
            self.assertTrue(final.wait(5))
            self.assertIn('answer', self.sent[-1].get_content())
        finally:
            release.set()
            unblock.set()
            pool.close()
        self.assertEqual(len(self.sent), 2)
        self.assertEqual(self.db.execute('SELECT outcome FROM progress_notices').fetchone()[0], '未发送')

    def test_progress_thresholds_and_restart(self):
        self.submit('a','做事')
        scheduler.claim(self.db, C)
        with self.db:
            self.db.execute("UPDATE jobs SET state='处理中' WHERE rowid=1")
        def tick(seconds, mode='5和30分钟', send=None):
            with self.db:
                self.db.execute('UPDATE claims SET started=?', (time.time()-seconds,))
            cfg = C if mode is None else dict(C, progress_notice=mode)
            return scheduler._progress(self.db, cfg, send or self.sent.append, Mock(), Event())
        self.assertFalse(tick(301, None))
        self.assertFalse(tick(290))
        self.assertTrue(tick(301, '5分钟'))
        self.assertFalse(tick(302))
        self.assertFalse(tick(1801, '5分钟'))
        self.assertTrue(tick(1801))
        self.assertFalse(tick(1802))
        self.assertEqual(len(self.sent), 2)
        self.assertFalse(tick(3601))
        self.db.close()
        self.db = self.enterContext(closing(post.open_db(self.home / 'queue.db')))
        self.assertFalse(tick(1801))
        post.step(self.db, C, self.fail, self.fail, self.sent.append)
        self.assertIn('服务曾中断', self.sent[-1].get_content())
        self.assertEqual(self.db.execute('SELECT kind FROM delivery_times').fetchone()[0], 'notice')

    def test_progress_cancel_during_login(self):
        from unittest.mock import patch
        self.submit('a','做事')
        scheduler.claim(self.db, C)
        with self.db:
            self.db.execute("UPDATE jobs SET state='处理中' WHERE rowid=1")
            self.db.execute('UPDATE claims SET started=?', (time.time()-301,))
        cfg = dict(C, progress_notice='5分钟')
        with patch('post.smtplib.SMTP_SSL') as smtp:
            smtp.return_value.login.side_effect = lambda *_: scheduler.cancel(self.home, 1)
            self.assertTrue(scheduler._progress(self.db, cfg, lambda msg: post.smtp(cfg,'',msg), Mock(), Event()))
            smtp.return_value.login.assert_called_once()
            smtp.return_value.send_message.assert_not_called()
        self.assertEqual(self.db.execute('SELECT outcome FROM progress_notices').fetchone()[0], '未发送')

    def test_generated_id_cannot_reenter_without_auto_headers(self):
        self.submit('a','飞笺 最近')
        replay = mail('b', text='飞笺 最近')
        replay.replace_header('Message-ID', self.sent[0]['Message-ID'])
        post.enqueue(self.db, replay, C, send_notice=self.sent.append)
        self.assertEqual(len(self.sent), 1)
