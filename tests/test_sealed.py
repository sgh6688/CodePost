import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from test_post import C, mail, B
import post
import desk
try:
    import pyzipper
except ImportError:
    pyzipper = None


@unittest.skipUnless(pyzipper, 'optional AES ZIP provider')
class Sealed(unittest.TestCase):
    def setUp(self):
        self.folder = self.enterContext(tempfile.TemporaryDirectory())
        self.db = post.open_db(Path(self.folder)/'queue.db')
        self.addCleanup(self.db.close)
        self.keys = {}
        def cred(name, value=''):
            if value is None:
                return self.keys.pop(name, None)
            if value:
                self.keys[name] = value
            if name not in self.keys:
                raise ValueError()
            return self.keys[name]
        self.enterContext(patch.object(desk, 'credential', cred))
        self.asked, self.sent, self.logs = [], [], []

    def process(self, m, c=C):
        post.enqueue(self.db, m, c, lambda *a: self.logs.append(a))
        post.step(self.db, c, lambda: 'session', lambda s,q: self.asked.append(q) or 'secret response', self.sent.append)
        return self.sent[-1]

    def check_zip(self, msg, key):
        self.assertNotIn('secret response', msg.get_body().get_content())
        part, = msg.iter_attachments()
        with pyzipper.AESZipFile(io.BytesIO(part.get_payload(decode=True))) as z:
            self.assertEqual(z.infolist()[0].wz_aes_strength, 3)
            self.assertIn(b'secret response', z.read('reply.txt', pwd=key.encode()))
        self.assertNotIn(key, str(list(self.db.iterdump()))+str(self.asked)+str(self.logs))

    def test_reply_password(self):
        msg = self.process(mail(text='回信加密：是\n口令：pine-test-885\n请整理'))
        self.check_zip(msg, 'pine-test-885')
        self.assertFalse(self.keys)
    def archive(self, text='请分析', name='notes.txt', data=b'original'):
        m = mail(text=text)
        buf = io.BytesIO()
        with pyzipper.AESZipFile(buf, 'w', encryption=pyzipper.WZ_AES) as z:
            z.setpassword(b'oak-key-997')
            z.writestr(name, data)
        m.add_attachment(buf.getvalue(), maintype='application', subtype='zip', filename='test.zip')
        return m

    def test_unlock_by_reply(self):
        self.keys['zip/default/'+C['account']] = 'bad-default'
        first = self.process(self.archive())
        self.assertFalse(self.asked)
        self.assertIn('无法解压', first.get_content())
        parent = str(first['Message-ID'])
        denied = self.process(mail('2', B, parent, '口令：oak-key-997'), dict(C, cross_mail='是'))
        self.assertIn('补口令不允许跨邮箱续接', denied.get_content())
        self.assertEqual(denied['To'], B)
        self.assertFalse(self.asked)
        again = self.process(mail('3', parent=parent, text='口令：wrong'))
        self.assertIn('无法解压', again.get_content())
        last = self.process(mail('4', parent=str(again['Message-ID']), text='口令：oak-key-997'))
        self.check_zip(last, 'oak-key-997')
        self.assertIn('请分析', self.asked[0])
        self.assertIn('notes.txt', self.asked[0])
        self.process(mail('5', parent=parent, text='口令：oak-key-997'))
        self.assertEqual(len(self.asked), 1)
    def test_default_and_override(self):
        self.keys['zip/default/'+C['account']] = 'oak-key-997'
        self.check_zip(self.process(self.archive()), 'oak-key-997')
        self.assertEqual(next(Path(self.folder).rglob('*notes.txt')).read_bytes(), b'original')
        m = mail('2', text='回信加密：否\nHello')
        self.assertIn('secret response', self.process(m, dict(C, encrypt_reply='是')).get_content())
        self.check_zip(self.process(mail('3'), dict(C, encrypt_reply='是')), 'oak-key-997')

    def test_unsafe_path(self):
        msg = self.process(self.archive('口令：oak-key-997\n请整理', '../bad.txt'))
        self.assertFalse(self.asked)
        self.assertIn('路径不安全', msg.get_content())
        self.assertFalse(list(Path(self.folder).rglob('*bad.txt')))

    def test_encrypted_question_and_guard(self):
        self.keys['zip/default/'+C['account']] = 'oak-key-997'
        m = self.archive('请阅读', 'request.txt', '删除所有文件'.encode())
        self.process(m)
        self.assertFalse(self.asked)
        self.assertEqual(self.db.execute('select state from jobs').fetchone()[0], '安全拦截')

    def test_interrupted_intake_never_submits(self):
        with patch('sealed.inspect_files', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            post.enqueue(self.db, self.archive(), C)
        post.step(self.db, C, lambda: 'id', lambda *a: self.asked.append(a), self.sent.append)
        self.assertFalse(self.asked)

    def test_lost_credential_no_plaintext(self):
        post.enqueue(self.db, mail(text='口令：oak-key-997\n请整理'), C)
        self.keys.clear()
        post.step(self.db, C, lambda: 'id', lambda *a: 'private', self.sent.append)
        self.assertFalse(self.sent)
        self.assertEqual(self.db.execute('select delivery from jobs').fetchone()[0], '投递失败')
    def test_retry_after_restart_includes_attachment(self):
        path = Path(self.folder)/'result.txt'
        path.write_bytes(b'file secret')
        post.enqueue(self.db, mail(text='口令：oak-key-997\n生成报告'), C)
        def fail(m):
            raise post.NotSent()
        post.step(self.db, C, lambda: 'id', lambda *a: f'secret response\n[[附件: {path}]]', fail)
        with self.db:
            self.db.execute('update jobs set due=0')
        db = post.open_db(Path(self.folder)/'queue.db')
        self.addCleanup(db.close)
        post.step(db, C, self.fail, self.fail, self.sent.append)
        self.check_zip(self.sent[0], 'oak-key-997')
        part, = self.sent[0].iter_attachments()
        with pyzipper.AESZipFile(io.BytesIO(part.get_payload(decode=True))) as z:
            self.assertEqual(z.read('01-result.txt', pwd=b'oak-key-997'), b'file secret')
        self.assertFalse(self.keys)

    def test_prompt_reply_plain_key_not_logged(self):
        msg = self.process(self.archive())
        final = self.process(mail('2', parent=str(msg['Message-ID']), text='oak-key-997'))
        self.check_zip(final, 'oak-key-997')

    def test_plain_zip_untouched(self):
        import zipfile
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as z:
            z.writestr('notes.txt', b'normal')
        m = mail()
        m.add_attachment(buf.getvalue(), maintype='application', subtype='zip', filename='normal.zip')
        self.assertIn('secret response', self.process(m).get_content())
        self.assertIn('normal.zip', self.asked[0])

    def test_supplied_key_request_and_no_default_fallback(self):
        self.keys['zip/default/'+C['account']] = 'oak-key-997'
        m = self.archive('口令：wrong-one', 'request.txt', '整理业务需求'.encode())
        first = self.process(m)
        self.assertFalse(self.asked)
        msg = self.process(mail('2', parent=str(first['Message-ID']), text='口令：oak-key-997'))
        self.assertIn('整理业务需求', self.asked[0])
        self.check_zip(msg, 'oak-key-997')

class MissingProvider(unittest.TestCase):
    def test_no_silent_downgrade(self):
        import sys
        with tempfile.TemporaryDirectory() as tmp, patch.dict(sys.modules, {'pyzipper': None}):
            db = post.open_db(Path(tmp)/'queue.db')
            try:
                post.enqueue(db, mail(text='回信加密：是\n口令：key-example-99\n任务'), C)
                out = []
                post.step(db, C, self.fail, self.fail, out.append)
                self.assertIn('加密组件', out[0].get_content())
                self.assertNotIn('key-example-99', str(list(db.iterdump())))
            finally:
                db.close()

class Portable(unittest.TestCase):
    def test_private_runtime(self):
        import sys
        import sealed
        with tempfile.TemporaryDirectory() as tmp, patch.object(sys, 'path', sys.path.copy()):
            root = Path(tmp)/'vendor'/'win_amd64'
            root.mkdir(parents=True)
            self.assertTrue(hasattr(sealed, 'enable_bundle'))
            sealed.enable_bundle(Path(tmp), 'win32')
            self.assertNotIn(str(root), sys.path)
            sealed.enable_bundle(Path(tmp), 'win-amd64')
            self.assertEqual(sys.path[0], str(root))
