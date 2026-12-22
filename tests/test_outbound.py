import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import post
from test_post import C, mail


class Outbound(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.home = self.base / 'data'
        self.home.mkdir()
        self.db = self.enterContext(closing(post.open_db(self.home / 'queue.db')))
        self.sent = []
        self.events = []

    def submit(self, text, ask, *, mid='1', send=None):
        msg = mail(mid, text=text)
        msg.add_attachment(b'incoming', maintype='application', subtype='pdf', filename='private-in.pdf')
        emit = lambda *event: self.events.append(event)
        post.enqueue(self.db, msg, C, emit)
        post.step(self.db, C, lambda: 'session-' + mid, ask, send or self.sent.append, emit)

    def payloads(self):
        return [a.get_payload(decode=True) for a in self.sent[-1].iter_attachments()]

    def test_sources_and_retry(self):
        business = self.base / '报告.pdf'
        business.write_bytes(b'ok')
        other = self.base / 'other' / business.name
        other.parent.mkdir()
        other.write_bytes(b'other')
        key = self.base / 'id_rsa'
        key.write_bytes(b'private')
        def ask(sid, prompt):
            incoming = prompt.split(' 字节）：')[1].splitlines()[0]
            return 'answer-private' + ''.join(f'\n[[附件: {s}]]' for s in [business, other, key, self.home/'queue.db', incoming])
        def fail(m):
            self.sent.append(m)
            raise post.NotSent() from post.ChannelError('private-exception')
        self.submit(f'请发送 {business} 和 {key} 并原样回传来件', ask, send=fail)
        self.assertEqual(self.payloads(), [b'ok', b'incoming'])
        self.assertIn('附件未发送', post.body(self.sent[-1]))
        self.assertNotIn('private', str(self.events))
        saved = post.saved_attachments(self.db, 1, 'sent')
        Path(saved[0]['path']).write_bytes(b'no')
        with self.db:
            self.db.execute('UPDATE jobs SET due=0')
        post.step(self.db, C, self.fail, self.fail, self.sent.append)
        self.assertEqual(self.payloads(), [b'incoming'])
        self.assertIn('副本', post.body(self.sent[-1]))
        self.assertIn('文件变化', post.body(self.sent[-1]))
        self.assertTrue(self.db.execute("SELECT 1 FROM attachment_issues WHERE job=1 AND code='changed'").fetchone())

    def test_job_specific_output(self):
        paths = []
        def ask(sid, prompt):
            out = Path(prompt.split('【本轮成果目录】\n')[1].splitlines()[0]) / '报告.pdf'
            out.write_bytes(sid.encode())
            paths.append(out)
            incoming = prompt.split(' 字节）：')[1].splitlines()[0]
            return '结果' + ''.join(f'\n[[附件: {s}]]' for s in paths + [incoming])
        for mid in ('1', '2'):
            self.submit('请分析附件并生成报告', ask, mid=mid)
            self.assertEqual(self.payloads(), [f'session-{mid}'.encode()])
        self.assertNotEqual(*paths)

    def test_link_and_secret(self):
        link = self.base / '普通.txt'
        target = self.base / '资料.txt'
        target.write_bytes(b'x')
        try:
            link.symlink_to(target)
        except OSError:
            self.skipTest('requires symlink support')
        def ask(*_):
            link.unlink()
            link.symlink_to(self.home/'queue.db')
            target.write_bytes(b'-----BEGIN OPENSSH PRIVATE KEY-----')
            return f'正文\n[[附件: {link}]]\n[[附件: {target}]]'
        self.submit(f'请回传 {link} 和 {target}', ask)
        self.assertEqual(self.payloads(), [])
        self.assertIn('附件未发送', post.body(self.sent[-1]))

    def test_explicit_ordinary_path_not_read_target(self):
        source = self.base/'参考资料.txt'
        other = self.base/'最终资料.txt'
        source.write_bytes(b'internal')
        other.write_bytes(b'public')
        self.submit(f'请参考 {source}，只发送{other}给我。',
                    lambda *_: f'结果\n[[附件: {source}]]\n[[附件: {other}]]')
        self.assertEqual(self.payloads(), [b'public'])

    def test_parallel_same_name(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        import scheduler
        ready, paths = Barrier(2), {}
        for mid in ('1', '2'):
            post.enqueue(self.db, mail(mid, text='生成报告' + mid), C)
        def ask(sid, prompt):
            mid = prompt.split('生成报告')[1][0]
            path = Path(prompt.split('【本轮成果目录】\n')[1].splitlines()[0])/'报告.txt'
            paths[mid] = path
            path.write_bytes(mid.encode())
            ready.wait(5)
            return '答复' + ''.join(f'\n[[附件: {p}]]' for p in paths.values())
        def work(mid):
            with closing(scheduler.connect(self.home)) as db:
                return post.step(db, C, lambda:'sid-'+mid, ask, self.sent.append)
        with ThreadPoolExecutor(2) as pool:
            self.assertTrue(all(pool.map(work, ['1','2'])))
        self.assertEqual(len(self.sent), 2)
        for msg in self.sent:
            file, = msg.iter_attachments()
            self.assertEqual(file.get_payload(decode=True), msg['In-Reply-To'][1].encode())
            self.assertIn('附件未发送', post.body(msg))

    def test_unverified_legacy_copy_not_auto_retried(self):
        def fail(msg):
            raise post.NotSent()
        self.submit('生成摘要', lambda *_:'结果', send=fail)
        post.save_attachments(self.db, 1, 'sent', [{'filename':'report.txt', 'data':b'unverified'}])
        with self.db:
            self.db.execute('UPDATE jobs SET due=0')
        post.step(self.db, C, self.fail, self.fail, self.sent.append)
        self.assertEqual(self.payloads(), [])
        self.assertIn('附件未发送', post.body(self.sent[-1]))

    def test_existing_report_named_by_user_in_workspace(self):
        workspace = self.base / 'work'
        folder = workspace / '旧报告'
        folder.mkdir(parents=True)
        report = folder / '20261222-测试-述职述廉报告-密码13800000000.pdf'
        report.write_bytes(b'%PDF-encrypted')
        other = workspace / '20261222-其他项目-预算表-密码13800000000.pdf'
        other.write_bytes(b'%PDF-other')
        notes = workspace / '密码说明.txt'
        notes.write_bytes(b'secret note')
        cfg = dict(C, workspace=str(workspace))
        def ask(*_):
            return ('结果' + ''.join(f'\n[[附件: {p}]]' for p in (report, other, notes, workspace / '缺.pdf')))
        msg = mail('5', text='把我的述职报告发我，今年的。pdf 格式，加密')
        post.enqueue(self.db, msg, cfg)
        post.step(self.db, cfg, lambda: 'session-5', ask, self.sent.append)
        self.assertEqual(self.payloads(), [])
        self.assertIn('超过请求份数', post.body(self.sent[-1]))
        # A title match does not break ties. A single selected PDF is allowed.
        post.enqueue(self.db, mail('6', text='把我的述职报告发我'), cfg)
        post.step(self.db, cfg, lambda: 'session-6', lambda *_: f'结果\n[[附件: {report}]]', self.sent.append)
        self.assertEqual(self.payloads(), [b'%PDF-encrypted'])
        body = post.body(self.sent[-2])
        self.assertIn('第 2 项', body)
        self.assertIn('第 3 项', body)
        self.assertIn('第 4 项', body)
        self.assertTrue(post._sensitive(Path('/x/密码.txt')))
        self.assertFalse(post._sensitive(report))

    def test_classified_rejections(self):
        prompts = []
        def ask(sid, prompt):
            prompts.append(prompt)
            out = Path(prompt.split('【本轮成果目录】\n')[1].splitlines()[0])
            report = out / '加密口令.pdf'
            report.write_bytes(b'%PDF')
            disguised = out / '内部文件.pdf'
            disguised.write_bytes(b'SQLite format 3\x00')
            files = [report, out/'id_rsa', self.base/'私人资料.pdf', Path('relative.pdf'), disguised, out/'不存在.pdf']
            return '结果' + ''.join(f'\n[[附件: {f}]]' for f in files)
        self.submit('生成报告', ask)
        self.assertEqual(self.payloads(), [b'%PDF'])
        body = post.body(self.sent[-1])
        for category in ('敏感文件', '无法确认本轮归属', '路径或链接', '敏感内容', '文件不存在'):
            self.assertIn(category, body)
            self.assertIn(category, str(self.events))
        self.assertIn('本轮成果目录', body)
        self.assertIn('不要在回信正文复述', prompts[0])
        self.assertIn('文件名', prompts[0])
        rows = self.db.execute('SELECT position,code,reason FROM attachment_issues WHERE job=1 ORDER BY position').fetchall()
        self.assertEqual([r['code'] for r in rows], ['sensitive','origin','path','content','missing'])
        self.assertNotRegex(str([tuple(r) for r in rows])+str(self.events), '私人资料|内部文件|id_rsa|relative.pdf')

    def test_rejection_does_not_echo_discovered_password_name(self):
        work = self.base / 'work'
        work.mkdir()
        path = work / '加密报告-密码123456.pdf'
        path.write_bytes(b'SQLite format 3\x00')
        cfg = dict(C, workspace=str(work))
        post.enqueue(self.db, mail(text='请发送加密报告'), cfg)
        post.step(self.db, cfg, lambda:'sid', lambda *_: f'结果\n[[附件: {path}]]', self.sent.append)
        self.assertIn('敏感内容', post.body(self.sent[-1]))
        self.assertNotIn('123456', post.body(self.sent[-1]))
