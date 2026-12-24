import tempfile
import unittest
from contextlib import closing
from email import message_from_bytes, policy
from pathlib import Path

import post
from test_post import C, mail


class Outbound(unittest.TestCase):
    def test_body_block_is_atomic_plain_notice_and_preserves_execution(self):
        with tempfile.TemporaryDirectory() as d, closing(post.open_db(Path(d) / 'queue.db')) as db:
            post.enqueue(db, mail(), C)
            sent, calls = [], []
            post.step(db, dict(C, guard_prompt=''), lambda: 'session',
                      lambda sid, text: calls.append(text) or '正常说明及商业秘密保护培训',
                      lambda m: sent.append(message_from_bytes(m.as_bytes(), policy=policy.default)))
            self.assertEqual(len(sent), 1)
            self.assertIn('业务结果未发送', sent[0].get_body(preferencelist=('plain',)).get_content())
            self.assertNotIn('商业秘密保护培训', sent[0].get_body(preferencelist=('plain',)).get_content())
            self.assertFalse(list(sent[0].iter_attachments()))
            self.assertIn('国密、机密、秘密、商密、绝密', calls[0])
            self.assertEqual(db.execute('SELECT state,delivery FROM jobs').fetchone()[:], ('已有答复', 'SMTP已接收'))
            self.assertEqual(db.execute('SELECT source,word FROM outbound_blocks').fetchone()[:], ('body', '秘密'))
            self.assertEqual(db.execute('SELECT kind FROM delivery_times').fetchone()[0], 'notice')

    def test_verified_attachment_bytes_and_names_all_words_encodings(self):
        for word in ('国密', '机密', '秘密', '商密', '绝密'):
            for target in ('name', 'utf-8', 'utf-16', 'gb18030', 'invalid'):
                with self.subTest(word=word, target=target), tempfile.TemporaryDirectory() as d, closing(post.open_db(Path(d) / 'queue.db')) as db:
                    post.enqueue(db, mail(text='请生成并回传文件'), C)
                    def ask(sid, text):
                        output = Path(text.split('【本轮成果目录】\n', 1)[1].splitlines()[0])
                        file = output / 'result.txt'
                        file.write_bytes(b'\x00\xff\x01' if target == 'invalid' else ('x' * 65535 + word).encode('utf-8' if target == 'name' else target))
                        name = word + '.txt' if target == 'name' else 'result.txt'
                        return f'normal body\n[[附件: {file} | {name}]]'
                    sent = []
                    post.step(db, C, lambda: 'session', ask,
                              lambda m: sent.append(message_from_bytes(m.as_bytes(), policy=policy.default)))
                    self.assertIn('业务结果未发送', sent[0].get_body(preferencelist=('plain',)).get_content())
                    self.assertFalse(list(sent[0].iter_attachments()))
                    hit = db.execute('SELECT source,reason FROM outbound_blocks').fetchone()
                    self.assertEqual(hit[0], 'filename' if target == 'name' else 'text')
                    self.assertEqual(hit[1], 'unreadable' if target == 'invalid' else 'keyword')

    def test_soft_block_and_notice_delivery_failures_resend_without_model(self):
        import audit
        for response in ('[[CODEPOST_OUTBOUND_BLOCK]]\nprivate model data',
                         'before [[codepost_outbound_block: changed]] after',
                         '本次结果触发外发安全限制，未提供相关内容，请在本机核对。'):
            for error in (post.NotSent(), RuntimeError()):
                with self.subTest(response=response, error=type(error)), tempfile.TemporaryDirectory() as d, closing(post.open_db(Path(d) / 'queue.db')) as db:
                    post.enqueue(db, mail(), C)
                    def fail(m):
                        parsed = message_from_bytes(m.as_bytes(), policy=policy.default)
                        self.assertIn('业务结果未发送', parsed.get_content())
                        raise error
                    post.step(db, C, lambda: 'session', lambda *_: response, fail)
                    row = db.execute('SELECT delivery FROM jobs').fetchone()
                    self.assertEqual(row[0], '待投递' if isinstance(error, post.NotSent) else '投递未知')
                    self.assertEqual(db.execute('SELECT source FROM outbound_blocks').fetchone()[0], 'agent')
                    view = audit.console_view(Path(d))
                    job = view['jobs'][0]
                    self.assertIn('外发安全拦截', job['status'])
                    self.assertEqual(job['reply_kind'], '外发拦截提示')
                    self.assertEqual(job['execution'], '执行成功')
                    self.assertIn('外发安全拦截', view['issues'][0]['categories'])
                    self.assertEqual(view['intakes'][0]['outbound']['source'], 'agent')
                    if isinstance(error, post.NotSent):
                        db.execute('UPDATE jobs SET due=0')
                        post.step(db, C, lambda: self.fail('create on resend'), lambda *_: self.fail('ask on resend'), lambda m: None)
                        self.assertEqual(db.execute('SELECT delivery FROM jobs').fetchone()[0], 'SMTP已接收')

    def test_trim_keeps_blocked_job_evidence(self):
        import storage
        with tempfile.TemporaryDirectory() as d, closing(post.open_db(Path(d) / 'queue.db')) as db:
            root = Path(d)
            post.enqueue(db, mail(), C)
            with db:
                db.execute("UPDATE jobs SET state='已有答复', delivery='SMTP已接收', question=NULL, result=NULL")
                db.execute('UPDATE archive SET question=?, answer=?', ('q' * 100000, 'blocked' + 'a' * 800000))
                db.execute("INSERT INTO outbound_blocks VALUES(1,'body',0,'秘密','keyword')")
            with self.assertRaisesRegex(ValueError, '没有可释放'):
                storage._trim_copy(root)
            self.assertEqual(db.execute('SELECT length(answer) FROM archive').fetchone()[0], 800007)
            self.assertEqual(db.execute('SELECT count(*) FROM outbound_blocks').fetchone()[0], 1)

    def test_trim_legacy_db_without_outbound_table(self):
        import storage
        with tempfile.TemporaryDirectory() as d, closing(post.open_db(Path(d) / 'queue.db')) as db:
            root = Path(d)
            post.enqueue(db, mail(), C)
            with db:
                db.execute("UPDATE jobs SET state='已有答复', delivery='SMTP已接收', question=NULL, result=NULL")
                db.execute('UPDATE archive SET question=?, answer=?', ('q' * 100000, 'a' * 800000))
                db.execute('DROP TABLE outbound_blocks')
            storage._trim_copy(root)
            self.assertEqual(db.execute('SELECT answer FROM archive').fetchone()[0], '[正文已清理]')

    def test_plaintext_disguised_as_binary_suffix_is_still_scanned(self):
        import outbound
        for name in ('result.pdf', 'result.docx', 'result.zip', 'result.png'):
            with self.subTest(name=name):
                hit = outbound.check('ok', [dict(filename=name, data='业务秘密'.encode(), content_type='application/octet-stream')])
                self.assertIsNotNone(hit)
                self.assertEqual(hit['source'], 'text')

    def test_plaintext_sniff_renamed_and_binary_scope(self):
        import outbound
        for name in ('result.dat', 'result', 'result.unusual'):
            self.assertEqual(outbound.check('ok', [dict(filename=name, data='秘密'.encode(), content_type='application/octet-stream')])['source'], 'text')
        for name in ('result.pdf', 'result.docx', 'result.zip', 'result.png'):
            self.assertIsNone(outbound.check('ok', [dict(filename=name, data=b'%PDF-1.7\xff\x00' + '秘密'.encode(), content_type='application/octet-stream')]))
        for encoding in ('utf-8', 'utf-16', 'gb18030'):
            self.assertIsNone(outbound.check('普通结果', [dict(filename='result.txt', data='正常资料'.encode(encoding))]))

    @unittest.skipUnless(__import__('os').environ.get('CODEPOST_BROWSER_TEST'), 'requires Chromium')
    def test_loopback_blocked_state_detail_and_policy(self):
        import audit, os
        from playwright.sync_api import sync_playwright, expect
        with tempfile.TemporaryDirectory() as d, closing(post.open_db(Path(d) / 'queue.db')) as db:
            post.enqueue(db, mail(), C)
            post.step(db, C, lambda: 'session', lambda *_: '秘密', lambda m: None)
            __import__('json')
            (Path(d) / 'settings.json').write_text(__import__('json').dumps(C), encoding='utf8')
            with audit.KeyViewer(Path(d)) as viewer, sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=os.getenv('CODEPOST_CHROMIUM'))
                page = browser.new_page()
                page.set_default_timeout(4000)
                errors = []
                page.on('pageerror', lambda ex: errors.append(str(ex)))
                page.goto(viewer.url)
                expect(page.locator('#pendingIssues')).to_contain_text('待处理异常 · 1')
                page.click('#t-flow')
                page.locator('aside button').first.click()
                expect(page.locator('#detail')).to_contain_text('后续处理已暂停')
                expect(page.locator('#detail')).to_contain_text('命中来源：正文')
                expect(page.locator('#detail')).to_contain_text('固定命中词：秘密')
                expect(page.locator('#detail')).to_contain_text('提示SMTP已接收')
                page.click('#t-security')
                expect(page.locator('#securityView')).to_contain_text('国密、机密、秘密、商密、绝密')
                self.assertEqual(errors, [])
                browser.close()

    def test_soft_block_skips_attachments_and_encryption(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d, closing(post.open_db(Path(d) / 'queue.db')) as db:
            post.enqueue(db, mail(), C)
            with db:
                db.execute('INSERT INTO envelopes(job,encrypted) VALUES(1,1)')
            response = '[[CODEPOST_OUTBOUND_BLOCK]]\n[[附件: /missing/result.txt | result.txt]]'
            sent = []
            with patch.object(post, 'prepare_outgoing', side_effect=AssertionError('must stop attachment processing')), patch('sealed.pack', side_effect=AssertionError('must not encrypt notice')):
                post.step(db, C, lambda: 'session', lambda *_: response, lambda m: sent.append(message_from_bytes(m.as_bytes(), policy=policy.default)))
            self.assertEqual(db.execute('SELECT state FROM jobs').fetchone()[0], '已有答复')
            self.assertIn('业务结果未发送', sent[0].get_content())
            self.assertFalse(list(sent[0].iter_attachments()))
            self.assertEqual(db.execute('SELECT answer FROM archive').fetchone()[0], '[[CODEPOST_OUTBOUND_BLOCK]]')

    def test_saved_result_rechecked_with_verified_bytes_and_stats(self):
        import audit
        with tempfile.TemporaryDirectory() as d, closing(post.open_db(Path(d) / 'queue.db')) as db:
            post.enqueue(db, mail(), C)
            post.step(db, C, lambda: 'session', lambda *_: 'saved business 秘密', lambda m: self.fail('model lane must not send'), lane='model')
            # Simulate a saved answer produced before this policy existed.
            with db:
                db.execute('DELETE FROM outbound_blocks')
            sent = []
            post.step(db, C, lambda: self.fail('create'), lambda *_: self.fail('ask'),
                      lambda m: sent.append(message_from_bytes(m.as_bytes(), policy=policy.default)))
            self.assertIn('业务结果未发送', sent[0].get_content())
            self.assertEqual(db.execute('SELECT answer FROM archive').fetchone()[0], 'saved business 秘密')
            stats = audit.console_view(Path(d))['stats']
            self.assertEqual(stats['outcomes']['business'], 0)
            self.assertEqual(stats['outcomes']['notices'], 1)
            self.assertEqual(stats['scopes']['all']['abnormal'], 1)


if __name__ == '__main__':
    unittest.main()
