import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from test_post import C, mail, B
import post
import sealed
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
            names = [n for n in z.namelist() if n.endswith('-reply.txt')]
            self.assertEqual(len(names), 1)
            self.assertRegex(names[0], r'^\d{12}-reply\.txt$')
            self.assertIn(b'secret response', z.read(names[0], pwd=key.encode()))
            self.assertRegex(part.get_filename(), r'^\d{12}-reply\.zip$')
        self.assertNotIn(key, str(list(self.db.iterdump()))+str(self.asked)+str(self.logs))

    def test_unrecognized_password_line_never_falls_back_to_default(self):
        self.keys['zip/default/' + str(C['account'])] = 'DEFAULT-KEY'
        with patch('sealed.default_key', side_effect=AssertionError('不应读取默认口令')) as default, \
             patch('sealed.protect') as protect:
            msg = self.process(mail(text='我的口令：custom-looking\n请分析'))
            default.assert_not_called()
            protect.assert_not_called()
        self.assertEqual(self.asked, [])
        self.assertIn('无法识别邮件中的口令控制行', msg.get_content())
        self.assertNotIn('custom-looking', str(list(self.db.iterdump())) + str(self.logs))
        row = self.db.execute('SELECT email_text FROM intake').fetchone()
        self.assertIn('我的口令：[已隐藏]', row['email_text'])

    def test_natural_chinese_mode_and_password_syntax(self):
        text = '新建会话\n请把报告发我。\n加密，口令为 sample-pass-123'
        q, key, mode = sealed.controls(text)
        self.assertEqual((q, key, mode), ('新建会话\n请把报告发我。', 'sample-pass-123', True))
        self.assertIn('加密，口令为 [已隐藏]', sealed.redact_controls(text))
        for raw, expected in (
            ('口令是 sample-pass-123', 'sample-pass-123'),
            ('1. 密码为 a,b', 'a,b'),
            ('口令为 sample-pass-123', 'sample-pass-123'),
        ):
            self.assertEqual(sealed.controls(raw)[1], expected)
        cfg = dict(C, encrypt_reply='仅附件')
        with patch('sealed.default_key', side_effect=AssertionError('不应读取默认口令')), \
             patch('sealed.protect', return_value=b'protected') as protect:
            msg = self.process(mail(text=text), cfg)
            protect.assert_called_once_with('sample-pass-123')
        self.assertFalse(any('口令为' in q for q in self.asked))
        part, = msg.iter_attachments()
        with pyzipper.AESZipFile(io.BytesIO(part.get_payload(decode=True))) as z:
            names = [n for n in z.namelist() if n.endswith('-reply.txt')]
            self.assertEqual(len(names), 1)
            self.assertIn(b'secret response', z.read(names[0], pwd=b'sample-pass-123'))
        self.assertNotIn('sample-pass-123', str(list(self.db.iterdump())) + str(self.logs))

    @unittest.skipUnless(__import__('os').environ.get('CODEPOST_BROWSER_TEST'), 'requires Chromium')
    def test_console_shows_security_hit_details(self):
        import audit, os
        from playwright.sync_api import sync_playwright, expect
        folder = Path(self.folder)
        self.process(mail(text='读取服务器的私钥'))
        self.assertEqual(self.asked, [])
        with audit.KeyViewer(folder) as viewer, sync_playwright() as pw:
            html = audit.publish_console(folder, viewer)
            browser = pw.chromium.launch(executable_path=os.getenv('CODEPOST_CHROMIUM'))
            page = browser.new_page()
            page.goto(html.as_uri())
            page.click('#t-flow')
            expect(page.locator('#list')).to_contain_text('命中 S2-01')
            detail = page.locator('#detail')
            for text in ('安全策略命中', 'S2-01', '凭据与资金', '命中片段', '私钥'):
                expect(detail).to_contain_text(text)
            browser.close()

    def test_explicit_history_shows_actual_key_and_raw_mail(self):
        import audit, http.client
        folder = Path(self.folder)
        msg = mail(text='新建会话\n回信口令：custom-one-time\n请分析')
        with patch('sealed.default_key', side_effect=AssertionError('不应读取默认口令')) as default, \
             patch('sealed.protect', return_value=b'protected-custom') as protect:
            self.process(msg)
            default.assert_not_called()
            protect.assert_called_once_with('custom-one-time')
        self.assertNotIn('custom-one-time', str(list(self.db.iterdump())) + str(self.asked) + str(self.logs))
        row = self.db.execute('SELECT question,email_text FROM intake').fetchone()
        self.assertIn('新建会话', row['email_text'])
        self.assertIn('回信口令：[已隐藏]', row['email_text'])
        self.assertNotIn('custom-one-time', row['email_text'])
        self.assertEqual(self.db.execute('SELECT question FROM archive').fetchone()[0], '请分析')
        with audit.KeyViewer(folder) as viewer, patch('sealed.reveal', return_value='custom-one-time') as reveal:
            html = audit.publish_console(folder, viewer)
            data = json.loads(html.read_text(encoding='utf8').split('id=data>')[1].split('</script>')[0])
            job = data['jobs'][0]
            self.assertEqual(job['crypto']['source'], '单次口令')
            self.assertEqual(job['email_text'], row['email_text'])
            self.assertEqual(job['question'], '请分析')
            flow = data['intakes'][0]
            self.assertEqual((flow['question'], flow['task_question']), (row['email_text'], '请分析'))
            conn = http.client.HTTPConnection('127.0.0.1', viewer.port, timeout=3)
            try:
                conn.request('POST', '/', body=job['crypto']['ticket'] + ':' + str(job['id']),
                             headers={'Origin': 'null', 'Content-Type': 'text/plain'})
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(response.read().decode('utf8'), 'custom-one-time')
            finally:
                conn.close()
            reveal.assert_called_once_with(b'protected-custom')

    @unittest.skipUnless(__import__('os').environ.get('CODEPOST_BROWSER_TEST'), 'requires Chromium')
    def test_console_shows_original_mail_and_explicit_password_ui(self):
        import audit, os
        from playwright.sync_api import sync_playwright, expect
        folder = Path(self.folder)
        self.keys['zip/default/' + str(C['account'])] = 'DEFAULT-KEY'
        with patch('sealed.protect', return_value=b'protected-custom'):
            self.process(mail(text='新建会话\n口令：CUSTOM-KEY\n请分析'))
        with audit.KeyViewer(folder) as viewer, patch('sealed.reveal', return_value='CUSTOM-KEY'), sync_playwright() as pw:
            html = audit.publish_console(folder, viewer)
            browser = pw.chromium.launch(executable_path=os.getenv('CODEPOST_CHROMIUM'))
            page = browser.new_page()
            page.goto(html.as_uri())
            for tab in ('flow', 'tasks'):
                page.click('#t-' + tab)
                detail = page.locator('#detail')
                expect(detail).to_contain_text('邮件原文')
                expect(detail).to_contain_text('新建会话')
                expect(detail).to_contain_text('口令：[已隐藏]')
                expect(detail).to_contain_text('实际执行的任务正文')
                expect(detail).to_contain_text('单次口令')
                expect(detail).to_contain_text('本次邮件指定，只用于本次')
                detail.get_by_role('button', name='查看口令').click()
                expect(detail).to_contain_text('CUSTOM-KEY', timeout=3000)
                expect(detail).not_to_contain_text('DEFAULT-KEY')
            browser.close()

    @unittest.skipUnless(__import__('os').environ.get('CODEPOST_BROWSER_TEST'), 'requires Chromium')
    def test_local_history(self):
        from playwright.sync_api import sync_playwright, expect
        import audit, os, http.client
        folder = Path(self.folder)
        key = 'history-example-<>&'
        self.keys['zip/default/'+str(C['account'])] = key
        with patch('sealed.protect', return_value=b'protected-record') as protect:
            self.process(mail(), dict(C, encrypt_reply='是'))
            protect.assert_called_once_with(key)
        self.keys.clear()
        self.assertNotIn(key, str(list(self.db.iterdump())))
        with audit.KeyViewer(folder) as viewer, patch('sealed.reveal', return_value=key) as reveal, sync_playwright() as pw:
            html = audit.publish_console(folder, viewer)
            snapshot = html.read_text(encoding='utf8')
            self.assertNotIn('history-example',snapshot)
            from test_console import Ledger
            data = Ledger.payload(html)
            capability = data['jobs'][0]['crypto']['ticket']
            self.assertNotIn('token',data['viewer'])
            conn = http.client.HTTPConnection('127.0.0.1',viewer.port,timeout=3)
            try:
                conn.request('POST','/',body='1',headers={'Origin':'null'})
                self.assertEqual(conn.getresponse().status,403)
                for origin,job in [('https://example.org','1'),('null','2')]:
                    conn.request('POST','/',body=capability+':'+job,headers={'Origin':origin,'Content-Type':'text/plain'})
                    self.assertEqual(conn.getresponse().status,403)
            finally:
                conn.close()
            reveal.assert_not_called()
            browser = pw.chromium.launch(executable_path=os.getenv('CODEPOST_CHROMIUM'))
            page = browser.new_page()
            page.goto(html.as_uri())
            for tab in ('flow','tasks'):
                page.click('#t-'+tab)
                expect(page.locator('#detail')).to_contain_text('附件和正文均加密')
                expect(page.locator('#detail')).to_contain_text('默认口令')
                page.get_by_role('button',name='查看口令').click()
                expect(page.locator('#detail')).to_contain_text(key,timeout=3000)
                page.get_by_role('button',name='隐藏口令').click()
                expect(page.locator('#detail')).not_to_contain_text(key)
            page.click('#t-flow')
            page.get_by_role('button',name='查看口令').click()
            expect(page.locator('#detail')).to_contain_text(key)
            page.click('#t-tasks')
            expect(page.locator('#detail')).not_to_contain_text(key)
            reveal.assert_called_with(b'protected-record')
            browser.close()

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

    def test_fresh_reply_isolation(self):
        first = mail('a',text='口令：initial-test-key\n原任务')
        first.add_attachment(b'old',maintype='text',subtype='plain',filename='old.txt')
        reply = self.process(first)
        self.check_zip(reply,'initial-test-key')
        follow = mail('b', B, str(reply['Message-ID']), '新建会话\n分析新文件')
        follow.add_attachment(b'new',maintype='text',subtype='plain',filename='new.txt')
        result = self.process(follow,dict(C,cross_mail='否'))
        self.assertEqual(result['To'],B)
        self.assertIn('secret response',result.get_content())
        self.assertIn('new.txt',self.asked[-1])
        for item in ('old.txt','原任务','initial-test-key'):
            self.assertNotIn(item,self.asked[-1])
        self.assertEqual(self.db.execute('SELECT parent FROM jobs ORDER BY rowid DESC LIMIT 1').fetchone()[0],'')

    def test_fresh_reply_not_password(self):
        first = self.process(self.archive())
        self.process(mail('2',parent=str(first['Message-ID']),text='新建会话\n写摘要'))
        self.assertFalse(self.asked)
        self.assertIn('无法解压',self.sent[-1].get_content())

    def test_concurrent_supplements_consume_once(self):
        from concurrent.futures import ThreadPoolExecutor
        from contextlib import closing
        from threading import Barrier
        import scheduler
        first = self.process(self.archive())
        parent = str(first['Message-ID'])
        barrier = Barrier(2,timeout=5)
        def submit(i):
            with closing(scheduler.connect(self.folder)) as conn:
                def emit(area,text,level):
                    if '已接收 · 流水' in text:
                        barrier.wait()
                post.enqueue(conn,mail(str(i),parent=parent,text='口令：oak-key-997'),C,emit)
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(submit, (2,3)))
        while post.step(self.db,C,lambda:'session',lambda s,q:self.asked.append(q) or 'ok',self.sent.append):
            pass
        self.assertEqual(len(self.asked),1)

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
    def test_attachments_only(self):
        cfg = dict(C, encrypt_reply='仅附件')
        self.keys['zip/default/'+C['account']] = 'zip-example'
        plain = self.process(mail(), cfg)
        self.assertIn('secret response', plain.get_content())
        self.assertFalse(list(plain.iter_attachments()))
        path = Path(self.folder).resolve().parent / (Path(self.folder).name + '-report.txt')
        self.addCleanup(path.unlink, missing_ok=True)
        path.write_bytes(b'private file')
        post.enqueue(self.db, mail('2', text=f'请回传 {path}'), cfg)
        def fail(_):
            raise post.NotSent()
        post.step(self.db, cfg, lambda: 's2', lambda *_: f'visible body\n[[附件: {path} | report.txt]]', fail)
        with self.db:
            self.db.execute('UPDATE jobs SET due=0')
        db = post.open_db(Path(self.folder)/'queue.db')
        self.addCleanup(db.close)
        post.step(db, C, self.fail, self.fail, self.sent.append)
        msg = self.sent[-1]
        self.assertIn('visible body', msg.get_body().get_content())
        part, = msg.iter_attachments()
        self.assertRegex(part.get_filename(), r'^\d{12}-reply\.zip$')
        self.assertIn(part.get_filename(), msg.get_body().get_content())
        with pyzipper.AESZipFile(io.BytesIO(part.get_payload(decode=True))) as z:
            self.assertEqual(z.namelist(), ['01-report.txt'])
            self.assertEqual(z.infolist()[0].wz_aes_strength, 3)
            self.assertEqual(z.read('01-report.txt', pwd=b'zip-example'), b'private file')
        self.assertNotIn('zip-example', str(list(db.iterdump())))
        self.check_zip(self.process(mail('3', text='回信加密：是\n分析'), cfg), 'zip-example')
        self.check_zip(self.process(mail('4', text='口令：special-pass\n分析'), cfg), 'special-pass')

    def test_attachments_only_prompt_and_failure(self):
        cfg = dict(C, encrypt_reply='仅附件')
        first = self.process(mail(), cfg)
        self.assertIn('缺少口令', first.get_content())
        second = self.process(mail('2', parent=str(first['Message-ID']), text='口令：example-key'), C)
        self.assertIn('secret response', second.get_content())
        self.assertFalse(self.keys)
        self.keys['zip/default/'+C['account']] = 'zip-example'
        path = Path(self.folder).resolve().parent / (Path(self.folder).name + '-report.txt')
        self.addCleanup(path.unlink, missing_ok=True)
        path.write_bytes(b'private file')
        post.enqueue(self.db, mail('3', text=f'请回传 {path}'), cfg)
        self.keys.clear()
        post.step(self.db, cfg, lambda: 's3', lambda *_: f'body\n[[附件: {path}]]', self.sent.append)
        self.assertEqual(len(self.sent), 2)
        self.assertEqual(self.db.execute('SELECT delivery FROM jobs ORDER BY rowid DESC LIMIT 1').fetchone()[0], '投递失败')

    def test_explicit_password_is_exclusive(self):
        self.keys['zip/default/'+C['account']] = 'must-not-use'
        with patch.object(sealed, 'default_key', side_effect=AssertionError('默认口令不应被读取')) as fallback:
            self.check_zip(self.process(mail(text='口令：my-choice\n分析')), 'my-choice')
            fallback.assert_not_called()
        self.check_zip(self.process(mail('2', text='口令：first-choice\n分析\n\n口令：must-not-use')), 'first-choice')
        self.assertNotIn('must-not-use', self.keys)

    def test_explicit_wrong_never_falls_back(self):
        self.keys['zip/default/'+C['account']] = 'oak-key-997'
        first = self.process(self.archive('口令：wrong-choice\n请分析'))
        self.assertFalse(self.asked)
        self.assertIn('无法解压', first.get_content())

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
        path = Path(self.folder).resolve().parent / (Path(self.folder).name + '-result.txt')
        self.addCleanup(path.unlink, missing_ok=True)
        path.write_bytes(b'file secret')
        post.enqueue(self.db, mail(text=f'口令：oak-key-997\n生成报告并发送 {path}'), C)
        def fail(m):
            raise post.NotSent()
        post.step(self.db, C, lambda: 'id', lambda *a: f'secret response\n[[附件: {path} | result.txt]]', fail)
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
    @unittest.skipUnless(__import__('sys').platform == 'win32', 'requires Windows DPAPI')
    def test_windows_history(self):
        import sealed
        value = '示例-only-123'
        blob = sealed.protect(value)
        self.assertNotIn(value.encode(), blob)
        self.assertEqual(sealed.reveal(blob),value)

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
