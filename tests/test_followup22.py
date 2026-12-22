import threading
import unittest
from contextlib import closing
from pathlib import Path
import tempfile

import post
from test_post import A, B, C, mail


class FollowupTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.folder / 'queue.db'
        self.db = self.enterContext(closing(post.open_db(self.path)))
        self.c = dict(C, concurrency='2', timeout_minutes='7', cross_mail='是')

    def connect(self):
        import scheduler
        return self.enterContext(closing(scheduler.connect(self.folder)))

    def test_processing_predecessor_waits_without_model_slot(self):
        import scheduler
        post.enqueue(self.db, mail('1'), self.c)
        entered, release = threading.Event(), threading.Event()
        calls, sent, errors = [], [], []

        def create():
            return 'ses_1'

        def ask(sid, text):
            calls.append((sid, text))
            entered.set()
            if not release.wait(5):
                errors.append('block timeout')
            return 'first answer'

        def answer():
            try:
                with closing(scheduler.connect(self.folder)) as db:
                    post.step(db, self.c, create, ask, sent.append, lane='model')
            except BaseException as exc:
                errors.append(exc)

        thread = threading.Thread(target=answer)
        thread.start()
        self.assertTrue(entered.wait(5), errors)
        post.enqueue(self.db, mail('2', parent='<1@example.org>', text=' follow up'), self.c)
        self.assertIsNone(scheduler.claim(self.db, self.c, 'model'))
        info = scheduler.status(self.folder, self.c)
        self.assertEqual((info['running'], info['queued']), (1, 1))
        self.assertIn('等待同会话前序任务', info['items'][1]['reason'])
        self.assertIn('处理中', info['items'][1]['reason'])
        # An unrelated short task uses the remaining slot and completes meanwhile.
        post.enqueue(self.db, mail('3'), self.c)
        short = scheduler.claim(self.db, self.c, 'model')
        self.assertIsNotNone(short)
        self.assertEqual(short['rowid'], 3)
        scheduler.release(self.db, short['rowid'])
        post.step(self.db, self.c, lambda: 'ses_short',
                  lambda *_: 'short answer', sent.append)
        self.assertEqual(self.db.execute(
            'SELECT state FROM jobs WHERE rowid=3').fetchone()[0], '已有答复')
        self.assertEqual(scheduler.claim(self.db, self.c, 'model'), None)
        release.set()
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        # Deliver A's answer, then B continues its session (not a fresh task or notice).
        post.step(self.db, self.c, lambda: self.fail('no model'), lambda *_: self.fail('no ask'),
                  sent.append, lane='send')
        post.step(self.db, self.c, lambda: self.fail('must continue'),
                  lambda sid, text: (calls.append((sid, text)), 'second answer')[1],
                  sent.append)
        self.assertEqual([sid for sid, _ in calls], ['ses_1', 'ses_1'])
        self.assertEqual(self.db.execute(
            "SELECT state FROM jobs WHERE rowid=2").fetchone()[0], '已有答复')

    def new_queue(self, name):
        folder = self.folder / name
        folder.mkdir()
        return folder, self.enterContext(closing(post.open_db(folder / 'queue.db')))

    def test_manual_intake_placeholder_and_tail_chain(self):
        import scheduler
        # A manual intake owns an intake claim but no model slot yet.
        post.enqueue(self.db, mail('1'), self.c)
        with self.db:
            self.db.execute("INSERT INTO claims(job,phase) VALUES(1,'intake')")
        post.enqueue(self.db, mail('2', parent='<1@example.org>', text=' B'), self.c)
        self.assertIsNone(scheduler.claim(self.db, self.c, 'model'))
        info = scheduler.status(self.folder, self.c)
        self.assertEqual((info['running'], info['queued']), (0, 2))
        self.assertIn('等待同会话前序任务', info['items'][1]['reason'])
        self.assertIn('收件检查中', info['items'][1]['reason'])
        scheduler.release(self.db, 1)
        # A, then B, then C replying to B's original message.
        post.enqueue(self.db, mail('3', parent='<2@example.org>', text=' C'), self.c)
        calls = []
        create = lambda: 'ses_a'
        ask = lambda sid, text: (calls.append((sid, text)), 'answer')[1]
        post.step(self.db, self.c, create, ask, lambda m: None)
        self.assertEqual(len(calls), 1)
        post.step(self.db, self.c, lambda: self.fail('create twice'), ask, lambda m: None)
        self.assertEqual(len(calls), 2)
        post.step(self.db, self.c, lambda: self.fail('create twice'), ask, lambda m: None)
        self.assertEqual([sid for sid, _ in calls], ['ses_a'] * 3)
        self.assertIn('hello', calls[0][1])
        self.assertIn('B', calls[1][1])
        self.assertIn('C', calls[2][1])
        self.assertEqual(self.db.execute(
            'SELECT group_concat(question) FROM archive ORDER BY job').fetchone()[0],
            '  hello, B, C')

    def test_multiple_replies_same_original_are_ordered(self):
        import scheduler
        post.enqueue(self.db, mail('1'), self.c)
        post.step(self.db, self.c, lambda: 'ses_a', lambda *_: 'ok', lambda m: None)
        post.enqueue(self.db, mail('2', parent='<1@example.org>', text=' B'), self.c)
        post.enqueue(self.db, mail('3', parent='<1@example.org>', text=' C'), self.c)
        entered, release = threading.Event(), threading.Event()
        calls, errors = [], []

        def ask(sid, text):
            calls.append((sid, text))
            entered.set()
            if not release.wait(5):
                errors.append('timeout')
            return 'done'

        def run():
            try:
                with closing(scheduler.connect(self.folder)) as db:
                    post.step(db, self.c, lambda: self.fail('no create'), ask, lambda m: None, lane='model')
                    post.step(db, self.c, lambda: self.fail('no create'), ask, lambda m: None, lane='model')
            except BaseException as exc:
                errors.append(exc)

        thread = threading.Thread(target=run)
        thread.start()
        self.assertTrue(entered.wait(5), errors)
        self.assertEqual(calls[-1][0], 'ses_a')
        self.assertIsNone(scheduler.claim(self.db, self.c, 'model'))
        info = scheduler.status(self.folder, self.c)
        self.assertEqual((info['running'], info['queued']), (1, 1))
        self.assertIn('等待同会话前序任务', info['items'][1]['reason'])
        release.set()
        thread.join(5)
        self.assertEqual(errors, [])
        self.assertEqual([sid for sid, _ in calls], ['ses_a', 'ses_a'])

    def test_waiting_does_not_consume_slots_at_concurrency_one_and_three(self):
        import scheduler
        for limit in (1, 3):
            with self.subTest(limit=limit):
                folder, db = self.new_queue(f'c{limit}')
                c = dict(self.c, concurrency=str(limit))
                post.enqueue(db, mail('1'), c)
                first = scheduler.claim(db, c, 'model')
                self.assertEqual(first['rowid'], 1)
                with db:
                    db.execute("UPDATE jobs SET state='处理中',sid='ses_a' WHERE rowid=1")
                post.enqueue(db, mail('2', parent='<1@example.org>', text=' follow'), c)
                post.enqueue(db, mail('3', sender=A, text=' independent short'), c)
                if limit == 1:
                    self.assertIsNone(scheduler.claim(db, c, 'model'))
                    info = scheduler.status(folder, c)
                    self.assertIn('等待同会话前序任务', info['items'][1]['reason'])
                    self.assertIn('并发已满', info['items'][2]['reason'])
                else:
                    short = scheduler.claim(db, c, 'model')
                    self.assertEqual(short['rowid'], 3)
                    scheduler.release(db, short['rowid'])
                    post.step(db, c, lambda: 'ses_short',
                              lambda *_: 'short done', lambda m: None)
                    self.assertEqual(db.execute('SELECT state FROM jobs WHERE rowid=3').fetchone()[0], '已有答复')
                    self.assertIsNone(scheduler.claim(db, c, 'model'))
                    info = scheduler.status(folder, c)
                    self.assertIn('等待同会话前序任务', info['items'][1]['reason'])
                with db:
                    db.execute("UPDATE jobs SET state='已有答复',result='done',delivery='SMTP已接收' WHERE rowid=1")
                scheduler.release(db, 1)
                calls = []
                post.step(db, c, lambda: self.fail('no create'),
                          lambda sid, text: (calls.append(sid), 'follow done')[1], lambda m: None)
                self.assertEqual(calls, ['ses_a'])
                self.assertEqual(db.execute('SELECT state FROM jobs WHERE rowid=2').fetchone()[0], '已有答复')

    def follow_notice(self, db, c, expected, forbidden=()):
        logs, calls, sent = [], [], []
        # Flush any earlier failure notice so only the follower's mail is observed.
        for _ in range(10):
            if not post.step(db, c, lambda: self.fail('no create'),
                             lambda *_: self.fail('no ask'), lambda m: None, lane='send'):
                break
        post.enqueue(db, mail('2', parent='<1@example.org>', text=' follow'), c)
        post.step(db, c, lambda: calls.append('create'),
                  lambda *args: calls.append('ask'), sent.append,
                  lambda *args: logs.append(args[1]))
        self.assertEqual(calls, [])
        self.assertEqual(len(sent), 1)
        text = post.body(sent[0])
        self.assertIn('本次任务未执行', text)
        self.assertIn(post.FOLLOWUP_NOTICES[expected], text)
        self.assertNotIn('升级后未迁移', text)
        for value in forbidden:
            self.assertNotIn(value, text)
        self.assertNotIn('找不到这封邮件', text)
        label = post.FOLLOWUP_REASONS[expected]
        self.assertTrue(any(label in line for line in logs), logs)
        job = db.execute('SELECT state,sid FROM jobs WHERE rowid=2').fetchone()
        self.assertEqual(tuple(job), ('未提交', None))
        saved = db.execute('SELECT answer FROM archive WHERE job=2').fetchone()[0]
        self.assertIn(post.FOLLOWUP_NOTICES[expected], saved)
        note = db.execute("SELECT detail FROM intake_events WHERE intake=2 AND stage='会话'").fetchone()
        self.assertIsNotNone(note)
        self.assertIn(label, note[0])
        self.assertEqual(note[0], f'未续接 · {label}')
        return logs

    def test_failed_predecessor_notice_and_no_blind_execution(self):
        post.enqueue(self.db, mail('1'), self.c)
        sent = []
        post.step(self.db, self.c, lambda: (_ for _ in ()).throw(ValueError('secret create detail')),
                  lambda *_: self.fail('ask'), sent.append)
        self.assertEqual(self.db.execute('SELECT state FROM jobs WHERE rowid=1').fetchone()[0], '未提交')
        self.follow_notice(self.db, self.c, 'failed', forbidden=('secret create detail',))

    def test_processing_error_predecessor_is_unknown_and_not_rerun(self):
        post.enqueue(self.db, mail('1'), self.c)
        def bad_ask(*_):
            raise RuntimeError('secret model detail')
        post.step(self.db, self.c, lambda: 'ses_a', bad_ask, lambda m: None)
        self.assertEqual(self.db.execute('SELECT state FROM jobs WHERE rowid=1').fetchone()[0], '处理未知')
        self.follow_notice(self.db, self.c, 'unknown', forbidden=('secret model detail',))

    def test_cancel_before_submit_predecessor_is_distinct(self):
        import scheduler
        post.enqueue(self.db, mail('1'), self.c)
        entered, release = threading.Event(), threading.Event()
        errors = []

        def create():
            entered.set()
            release.wait(5)
            return 'ses_a'

        def run():
            try:
                with closing(scheduler.connect(self.folder)) as db:
                    post.step(db, self.c, create, lambda *_: self.fail('ask'), lambda m: None, lane='model')
            except BaseException as exc:
                errors.append(exc)

        thread = threading.Thread(target=run)
        thread.start()
        self.assertTrue(entered.wait(5))
        self.assertTrue(scheduler.cancel(self.folder, 1))
        thread.join(5)
        release.set()
        self.assertEqual(errors, [])
        self.assertEqual(self.db.execute('SELECT state FROM jobs WHERE rowid=1').fetchone()[0], '未提交')
        self.follow_notice(self.db, self.c, 'cancelled')

    def test_restart_unknown_predecessor_notice(self):
        folder, db = self.new_queue('restart')
        import scheduler
        post.enqueue(db, mail('1'), self.c)
        claimed = scheduler.claim(db, self.c, 'model')
        self.assertEqual(claimed['rowid'], 1)
        with db:
            db.execute("UPDATE jobs SET state='处理中',sid='ses_a',delivery='发送中' WHERE rowid=1")
        db.close()
        with closing(post.open_db(folder / 'queue.db')) as recovered:
            self.assertEqual(recovered.execute(
                'SELECT state FROM jobs WHERE rowid=1').fetchone()[0], '处理未知')
            self.follow_notice(recovered, self.c, 'unknown')

    def test_admission_notice_predecessor_has_unusable_reason(self):
        post.enqueue(self.db, mail('1'), self.c, problem='邮件未处理：测试过大。')
        post.step(self.db, self.c, lambda: self.fail('create'), lambda *_: self.fail('ask'), lambda m: None)
        self.assertEqual(self.db.execute('SELECT state,sid FROM jobs WHERE rowid=1').fetchone()[:],
                         ('已有答复', None))
        self.follow_notice(self.db, self.c, 'unusable')

    def test_waiting_password_predecessor_does_not_wait_or_take_secret(self):
        post.enqueue(self.db, mail('1'), self.c)
        with self.db:
            self.db.execute("UPDATE jobs SET state='等待口令',result='口令提示',delivery='SMTP已接收' WHERE rowid=1")
            self.db.execute('INSERT INTO envelopes(job,encrypted,waiting) VALUES(1,1,1)')
        import scheduler
        # A same-sender reply to the original does not release the challenge and must not wait.
        post.enqueue(self.db, mail('2', parent='<1@example.org>', text='follow'), self.c)
        self.assertIsNotNone(scheduler.claim(self.db, self.c, 'model'))
        scheduler.release(self.db, 2)
        self.follow_notice(self.db, self.c, 'incomplete')
        # A cross-mail reply to the challenge is refused before consuming the password.
        c = dict(self.c, allow=[A, B])
        post.enqueue(self.db, mail('3', sender=B, parent=self.db.execute(
            'SELECT rid FROM jobs WHERE rowid=1').fetchone()[0], text='口令：secret-new'), c)
        sent, calls = [], []
        post.step(self.db, c, lambda: calls.append('create'), lambda *_: calls.append('ask'), sent.append)
        # Job 1 is waiting password and job 2 has state 未提交; job 3 carries the refusal.
        self.assertEqual(calls, [])
        self.assertTrue(any('不允许跨邮箱' in post.body(m) for m in sent))
        dump = '\n'.join(str(tuple(row)) for row in self.db.execute(
            'SELECT result,question FROM jobs UNION ALL SELECT question,email_text FROM intake'))
        self.assertNotIn('secret-new', dump)
        self.assertEqual(self.db.execute(
            'SELECT waiting,consumed FROM envelopes WHERE job=1').fetchone()[:], (1, 0))

    def test_fresh_instruction_runs_while_original_is_processing(self):
        import scheduler
        post.enqueue(self.db, mail('1'), self.c)
        entered, release = threading.Event(), threading.Event()
        errors, calls = [], []

        def create():
            return 'ses_a'

        def old_ask(sid, text):
            entered.set()
            if not release.wait(5):
                errors.append('timeout')
            return 'old'

        def run():
            try:
                with closing(scheduler.connect(self.folder)) as db:
                    post.step(db, self.c, create, old_ask, lambda m: None, lane='model')
            except BaseException as exc:
                errors.append(exc)

        thread = threading.Thread(target=run)
        thread.start()
        self.assertTrue(entered.wait(5))
        post.enqueue(self.db, mail('2', parent='<1@example.org>',
                                   text='新建会话\n独立任务'), self.c)
        self.assertEqual(self.db.execute('SELECT parent FROM jobs WHERE rowid=2').fetchone()[0], '')
        post.step(self.db, self.c, lambda: 'ses_fresh',
                  lambda sid, text: (calls.append((sid, text)), 'fresh answer')[1], lambda m: None)
        self.assertEqual([sid for sid, _ in calls], ['ses_fresh'])
        self.assertIn('独立任务', calls[0][1])
        release.set()
        thread.join(5)
        self.assertEqual(errors, [])

    def test_delivery_failure_does_not_break_successful_session(self):
        post.enqueue(self.db, mail('1'), self.c)
        post.step(self.db, self.c, lambda: 'ses_a', lambda *_: 'done', lambda m: None)
        with self.db:
            self.db.execute("UPDATE jobs SET delivery='投递失败' WHERE rowid=1")
        post.enqueue(self.db, mail('2', parent='<1@example.org>', text='follow'), self.c)
        calls = []
        post.step(self.db, self.c, lambda: self.fail('no create'),
                  lambda sid, text: (calls.append(sid), 'continued')[1], lambda m: None)
        self.assertEqual(calls, ['ses_a'])
        self.assertEqual(self.db.execute(
            'SELECT state,delivery FROM jobs WHERE rowid=2').fetchone()[:],
            ('已有答复', 'SMTP已接收'))

    def test_cross_mail_boundaries_pending_and_authorized(self):
        import scheduler
        post.enqueue(self.db, mail('1'), self.c)
        entered, release = threading.Event(), threading.Event()
        errors = []
        calls = []
        # While A is still processing, an authorized other sender must not wait
        # on A's session or continue it.
        def run():
            try:
                with closing(scheduler.connect(self.folder)) as db:
                    post.step(db, self.c, lambda: 'ses_a', lambda sid, text: (
                        entered.set(), release.wait(5), 'done')[2], lambda m: None, lane='model')
            except BaseException as exc:
                errors.append(exc)
        thread = threading.Thread(target=run)
        thread.start()
        self.assertTrue(entered.wait(5))
        post.enqueue(self.db, mail('2', sender=B, parent='<1@example.org>', text='other'), self.c)
        # The cross-mail reference is refused immediately, not queued behind A.
        self.assertIsNone(scheduler.claim(self.db, self.c, 'model'))
        self.assertEqual(self.db.execute(
            'SELECT state,delivery FROM jobs WHERE rowid=2').fetchone()[:],
            ('未提交', '待投递'))
        self.assertIn(post.CROSS_INVALID, self.db.execute(
            'SELECT result FROM jobs WHERE rowid=2').fetchone()[0])
        release.set()
        thread.join(5)
        self.assertEqual(errors, [])
        self.assertEqual(self.db.execute('SELECT sid FROM jobs WHERE rowid=1').fetchone()[0], 'ses_a')
        # Finish A's delivery, then cross-mail continuation is limited to an
        # authorized reply to the outgoing answer, not the original mail.
        post.step(self.db, self.c, lambda: self.fail('no model'), lambda *_: self.fail('no ask'),
                  lambda m: None, lane='send')
        post.step(self.db, self.c, lambda: self.fail('no create'), lambda sid, text: (
            calls.append(sid), 'continued')[1], lambda m: None)
        self.assertEqual(calls, [])
        rid = self.db.execute('SELECT rid FROM jobs WHERE rowid=1').fetchone()[0]
        post.enqueue(self.db, mail('3', sender=B, parent=rid, text='跨邮箱继续'), self.c)
        post.step(self.db, self.c, lambda: self.fail('no create'), lambda sid, text: (
            calls.append(sid), 'cross continued')[1], lambda m: None)
        self.assertEqual(calls, ['ses_a'])
        # With the switch off, no cross-mail continuation.
        node = dict(self.c, cross_mail='否')
        post.enqueue(self.db, mail('4', sender=B, parent='<1@example.org>', text='cross off'), node)
        calls.clear()
        post.step(self.db, node, lambda: self.fail('no create'), lambda *_: calls.append('ask'),
                  lambda m: None)
        self.assertEqual(calls, [])

    def test_self_mail_original_is_still_rejected(self):
        c = dict(self.c, allow=self.c['allow'] + [self.c['account']])
        post.enqueue(self.db, mail('1'), c)
        before = self.db.execute('SELECT count(*) FROM jobs').fetchone()[0]
        logs = []
        post.enqueue(self.db, mail('loop', sender=self.c['account'], parent='<1@example.org>'), c,
                     lambda *args: logs.append(args[1]))
        self.assertEqual(self.db.execute('SELECT count(*) FROM jobs').fetchone()[0], before)
        self.assertTrue(any('防回环' in line for line in logs))

    def test_missing_claim_or_conflicting_reference_never_waits(self):
        import scheduler
        # A claimed execution with no durable claim cannot finish: treat as unknown.
        post.enqueue(self.db, mail('1'), self.c)
        with self.db:
            self.db.execute("UPDATE jobs SET state='处理中',sid='ses_a' WHERE rowid=1")
        post.enqueue(self.db, mail('2', parent='<1@example.org>'), self.c)
        self.assertIsNotNone(scheduler.claim(self.db, self.c, 'model'))
        scheduler.release(self.db, 2)
        logs, sent = [], []
        post.step(self.db, self.c, lambda: self.fail('no create'), lambda *_: self.fail('no ask'),
                  sent.append, lambda *args: logs.append(args[1]))
        self.assertEqual(len(sent), 1)
        self.assertIn(post.FOLLOWUP_NOTICES['unknown'], post.body(sent[0]))
        self.assertTrue(any(post.FOLLOWUP_REASONS['unknown'] in line for line in logs))
        # Unknown and ambiguous references do not become waiters and do not hang.
        folder, db = self.new_queue('unknown')
        post.enqueue(db, mail('1', sender=A), self.c)
        post.enqueue(db, mail('1', sender=B), self.c)
        post.enqueue(db, mail('2', sender=B, parent='<1@example.org>'), self.c)
        self.assertIsNone(post.reference_state(db, self.c, B, '<1@example.org>'))
        with db:
            db.execute("UPDATE jobs SET state='已有答复',sid='ses_root',result='ok',"
                       "delivery='SMTP已接收' WHERE rowid IN (1,2)")
        claimed = scheduler.claim(db, self.c, 'model')
        self.assertIsNotNone(claimed)
        self.assertEqual(claimed['rowid'], 3)
        scheduler.release(db, 3)
        post.enqueue(db, mail('4', sender=A, parent='<missing@example.org>'), self.c)
        self.assertIsNone(post.reference_state(db, self.c, A, '<missing@example.org>'))
        info = scheduler.status(folder, self.c)
        self.assertNotIn('等待同会话前序任务', info['items'][-1]['reason'])



    def test_self_and_mutual_references_never_deadlock(self):
        import scheduler
        post.enqueue(self.db, mail('1', parent='<1@example.org>', text='self'), self.c)
        claimed = scheduler.claim(self.db, self.c, 'model')
        self.assertEqual(claimed['rowid'], 1)
        with self.db:
            self.db.execute("UPDATE jobs SET state='未提交' WHERE rowid=1")
        scheduler.release(self.db, 1)
        folder, db = self.new_queue('mutual')
        post.enqueue(db, mail('1', parent='<2@example.org>', text='one'), self.c)
        post.enqueue(db, mail('2', parent='<1@example.org>', text='two'), self.c)
        first = scheduler.claim(db, self.c, 'model')
        self.assertEqual(first['rowid'], 1)
        with db:
            db.execute("UPDATE jobs SET state='未提交' WHERE rowid=1")
        scheduler.release(db, 1)
        second = scheduler.claim(db, self.c, 'model')
        self.assertEqual(second['rowid'], 2)
        scheduler.release(db, 2)

    def test_consumed_password_prompt_is_not_reported_waiting(self):
        post.enqueue(self.db, mail('1'), self.c)
        with self.db:
            self.db.execute("UPDATE jobs SET state='等待口令',result='口令提示',delivery='SMTP已接收' WHERE rowid=1")
            self.db.execute('INSERT INTO envelopes(job,encrypted,waiting,consumed) VALUES(1,1,1,1)')
        rid = self.db.execute('SELECT rid FROM jobs WHERE rowid=1').fetchone()[0]
        ref = post.reference_state(self.db, self.c, A, rid, 2)
        self.assertEqual(ref, ('unusable', 1, '口令请求已响应'))
