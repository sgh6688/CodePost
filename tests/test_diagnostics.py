import threading
import unittest
from unittest.mock import MagicMock, patch
from email.message import EmailMessage

import post
import diagnostics as d

ME = 'me@example.org'
A = 'a@example.org'
B = 'b@example.org'


class Diagnostics(unittest.TestCase):
    def test_no_business_replay(self):
        from contextlib import closing
        with closing(post.open_db(':memory:')) as db:
            for i, stripped in enumerate((False,True)):
                m=d._message(self.c,ME)
                m.replace_header('Subject',self.c['key']+' '+str(m['Subject']))
                if stripped: del m['X-CodePost-Diagnostic']
                post.enqueue(db,m,self.c)
            self.assertEqual(db.execute('SELECT count(*) FROM jobs').fetchone()[0],0)

    def setUp(self):
        self.c = dict(account=ME, allow=[ME, A, B], key='[问]',
                      imap='mail.example.org', imap_port=993, imap_mode='TLS',
                      smtp='mail.example.org', smtp_port=465, smtp_mode='TLS')
        import tempfile, pathlib
        self.store = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory())) / "diagnostics.db"
        self.sent, self.mail, self.logs = [], [], []
        self.cancel = threading.Event()
        self.factory = MagicMock()
        self.service = self.factory.return_value.__enter__.return_value
        self.smtp = self.enterContext(patch.object(post, 'smtp', side_effect=self.send))
        self.box = self.enterContext(patch.object(post, 'inbox')).return_value.__enter__.return_value
        self.box.uid.side_effect = self.uid

    def send(self, c, pw, m):
        self.sent.append(m)
        if str(m['To']) == ME:
            self.mail.append(m)

    def uid(self, op, *args):
        if op == 'SEARCH':
            return 'OK', [b' '.join(str(i).encode() for i, m in enumerate(self.mail, 1)
                                    if args[-1] in str(m['Subject']))]
        self.assertEqual(op, 'FETCH')
        return 'OK', [(b'', self.mail[int(args[0])-1].as_bytes())]

    def check(self, targets, full=False):
        d.run(self.c, 'private', targets, full, self.factory,
              lambda *row: self.logs.append(row), self.cancel, store=self.store)
        return str(self.logs)

    def verify(self, *targets):
        d.verify(self.c, 'private', targets, lambda *row:self.logs.append(row), self.cancel, self.store)
        return str(self.logs)

    def test_manual_repeat(self):
        self.check([A])
        self.box.uid.assert_not_called()
        self.assertEqual(d.pending_targets(self.c,self.store),{A})
        for n in (1,2):
            self.assertIn('待确认',self.verify(A))
            self.assertEqual(self.box.uid.call_count,n)
        self.smtp.assert_called_once()
        self.assertFalse(d.pending_targets(dict(self.c,account=B),self.store))
        self.c['allow'].remove(A)
        with self.assertRaises(ValueError):self.verify(A)
        self.assertEqual(self.box.uid.call_count,2)

    def test_replace_expire(self):
        self.check([A])
        self.check([A])
        self.verify(A)
        self.assertEqual(self.box.uid.call_args.args[-1],self.sent[-1]['Subject'])
        import time
        with patch('diagnostics.time.time',return_value=time.time()+8*86400):
            self.assertFalse(d.pending_targets(self.c,self.store))
            self.verify(A)
        self.box.uid.assert_called_once()
        self.assertEqual(self.smtp.call_count,2)

    def test_self(self):
        self.assertIn('通过', self.check([ME, ME]))
        self.assertEqual([m['To'] for m in self.sent], [ME])
        self.assertTrue(d.is_diagnostic(self.sent[0]))
        self.assertIn(post.SIGNATURE, self.sent[0].get_content().replace('\r\n', '\n'))
        self.factory.assert_not_called()

    @patch.object(d, '_ROUNDS', 1)
    def test_human(self):
        def deliver(c, pw, m):
            self.send(c, pw, m)
            r = EmailMessage()
            r['From'], r['To'] = m['To'], ME
            r['Subject'] = '回复: ' + str(m['Subject'])
            r['In-Reply-To'] = m['Message-ID']
            r['Message-ID'] = '<reply@example.org>'
            r.set_content('收到\n> 原文')
            self.assertTrue(d.is_diagnostic(r))
            self.mail.append(r)
        self.smtp.side_effect = deliver
        self.check([A, B])
        self.box.uid.assert_not_called()
        logs=self.verify(A,B)
        self.assertFalse(d.pending_targets(self.c,self.store))
        self.assertEqual([m['To'] for m in self.sent], [A, B])
        self.assertEqual(len({m['Subject'] for m in self.sent}), 2)
        for m in self.sent:
            self.assertIn(post.SIGNATURE, m.get_content().replace('\r\n', '\n'))
        self.assertEqual(logs.count('通过'), 2)
        for m in self.sent:
            self.assertNotIn(m['Subject'], logs)
            self.assertNotIn(self.c['key'], str(m))
        self.factory.assert_not_called()

    @patch.object(d, '_ROUNDS', 1)
    def test_invalid_receipts_pending(self):
        def deliver(c, pw, m):
            self.send(c, pw, m)
            for name, value in [('From', B), ('To', B), ('Auto-Submitted', 'auto-replied'),
                                ('In-Reply-To', '<other@example.org>'), ('Message-ID', 'bad'),
                                ('Subject', 'Re: unrelated'), ('body', '未收到'), ('body', '> 收到')]:
                r = EmailMessage()
                for h, v in [('From', A), ('To', ME), ('Subject', 'Re: ' + m['Subject']),
                             ('Message-ID', '<reply@example.org>')]:
                    r[h] = v
                if name != 'body':
                    del r[name]
                    r[name] = value
                r.set_content(value if name == 'body' else '收到')
                self.mail.append(r)
        self.smtp.side_effect = deliver
        self.check([A])
        logs=self.verify(A)
        self.assertIn('待确认', logs)
        self.assertNotIn('通过', logs)
        self.assertNotIn('ERROR', logs)

    def test_preflight(self):
        for target in [A.upper(), 'evil@example.org', ME + ', ' + B]:
            with self.assertRaises(ValueError):
                self.check([A, target])
        self.smtp.assert_not_called()

    def test_full_not_allowed(self):
        self.c['allow'] = [A]
        with self.assertRaises(ValueError):
            self.check([], True)
        self.smtp.assert_not_called()
        self.factory.assert_not_called()

    @patch.object(d, '_ROUNDS', 1)
    def test_full(self):
        self.service.create.return_value = 'ses_test'
        self.service.ask.return_value = '收到'
        with patch.object(post, 'admit', wraps=post.admit) as admit:
            logs = self.check([], True)
        question, answer = self.sent
        self.assertTrue(any(call.args[1] == self.c for call in admit.call_args_list))
        self.assertEqual(post.admit(question, self.c), ME)
        self.assertEqual(answer['In-Reply-To'], question['Message-ID'])
        self.assertEqual(post.body(answer), '收到')
        self.assertTrue(all(d.is_diagnostic(m) and m['To'] == ME for m in self.sent))
        for m in self.sent:
            self.assertIn(post.SIGNATURE, m.get_content().replace('\r\n', '\n'))
        self.assertEqual([x[0] for x in self.service.method_calls], ['check', 'create', 'ask'])
        self.service.ask.assert_called_once_with('ses_test', post.body(question))
        self.assertIn('全链路通过', logs)

    @patch.object(d, '_ROUNDS', 1)
    def test_missing_reply(self):
        self.service.ask.return_value = '收到'
        self.smtp.side_effect = lambda c, pw, m: self.send(c, pw, m) if 'In-Reply-To' not in m else None
        logs = self.check([], True)
        self.assertIn('待确认', logs)
        self.assertNotIn('通过', logs)
        self.assertEqual(self.smtp.call_count, 2)

    @patch.object(d, '_ROUNDS', 1)
    def test_changed_question(self):
        def inject(c, pw, m):
            self.send(c, pw, m)
            m.set_content('恶意替换')
        self.smtp.side_effect = inject
        logs = self.check([], True)
        self.assertIn('待确认', logs)
        self.factory.assert_not_called()

    def test_uncertain_no_replay(self):
        self.service.ask.side_effect = TimeoutError('private')
        logs = self.check([], True)
        self.assertNotIn('private', logs)
        self.assertIn('未知', logs)
        self.service.ask.assert_called_once()
        self.smtp.assert_called_once()

    def test_smtp_uncertain(self):
        self.smtp.side_effect = OSError('private')
        logs = self.check([ME])
        self.assertIn('OSError', logs)
        self.assertIn('开始提交', logs)
        self.assertIn('未知', logs)
        self.assertNotIn('private', logs)
        self.smtp.assert_called_once()

    def test_cancel(self):
        self.cancel.set()
        self.check([ME], True)
        self.smtp.assert_not_called()
        self.factory.assert_not_called()

    def test_not_explicit(self):
        with self.assertRaises(ValueError):
            self.check([], 'false')
        self.smtp.assert_not_called()

    def test_output_not_forwarded(self):
        self.service.ask.return_value = 'private'
        logs = self.check([], True)
        self.assertNotIn('private', logs)
        self.assertIn('ERROR', logs)
        self.smtp.assert_called_once()

    def test_full_gui_selection_is_not_a_second_loopback(self):
        self.service.ask.return_value = '收到'
        self.assertIn('全链路通过', self.check([ME], True))
        self.assertEqual(len(self.sent), 2)

    @patch.object(d, '_ROUNDS', 1)
    def test_full_never_sends_to_others(self):
        with self.assertRaises(ValueError):
            self.check([A], True)
        self.smtp.assert_not_called()

    def test_cancel_after_smtp(self):
        self.smtp.side_effect = lambda *args: self.cancel.set()
        self.check([A, B])
        self.smtp.assert_called_once()
        self.box.uid.assert_not_called()