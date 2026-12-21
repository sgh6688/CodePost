import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import audit
import post


class Console(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / 'data'
        self.home.mkdir()
        self.question = '甲' * 1800 + 'Needle</script><img src=x>'
        self.answer = '乙' * 3500 + '尾部答案'
        with closing(post.open_db(self.home / 'queue.db')) as db, db:
            db.executemany("""INSERT INTO jobs(account,owner,mid,subject,question,state,delivery)
                VALUES('a','b',?,'主题',?,'已收到','等待')""",
                [(i, self.question if i == 1 else '其它问题') for i in range(1, 103)])
            db.execute("UPDATE jobs SET result=?,state='已有答复',delivery='投递失败' WHERE rowid=1",
                       (self.answer,))

    def test_render_does_not_lock_worker(self):
        from unittest.mock import patch
        real = audit.atomic
        def render(page, content):
            with closing(__import__('sqlite3').connect(self.home/'queue.db', timeout=.05)) as db, db:
                db.execute("UPDATE jobs SET due=10 WHERE rowid=1")
            real(page,content)
        with patch.object(audit,'atomic',render):
            audit.publish_console(self.home)

    def test_archive_beyond_recent_preview(self):
        page = audit.publish_console(self.home)
        html = page.read_text(encoding='utf8')
        self.assertNotIn('</script><img', html)
        data = json.loads(html.split('id=data>')[1].split('</script>')[0])
        self.assertEqual(len(data['jobs']), 102)
        first = data['jobs'][-1]
        self.assertEqual((first['question'], first['answer']), (self.question, self.answer))
        self.assertIn('是否回复', html)
        self.assertIn('问题原因', html)
        self.assertIn('回复详情', html)
        self.assertNotEqual(audit.publish(self.home), page)
        self.assertEqual(page.read_text(encoding='utf8'), html)

    def test_pages_reused_after_new_arrivals(self):
        from unittest.mock import patch
        with patch.object(audit, 'PAGE_JOBS', 100):
            path = audit.publish_console(self.home)
            with closing(post.open_db(self.home / 'queue.db')) as db, db:
                db.execute("INSERT INTO jobs(mid,question) VALUES('extra','新问题')")
            audit.publish_console(self.home)
        self.assertEqual(len(list(path.parent.glob('records*.html'))), 2)
        def payload(page):
            return json.loads(page.read_text(encoding='utf8').split('id=data>')[1].split('</script>')[0])
        recent = payload(path)
        old = payload(path.with_name(recent['older']))
        self.assertEqual(old['newer'], path.name)
        self.assertIsNone(old['older'])
        self.assertEqual([j['id'] for j in recent['jobs'] + old['jobs']], list(range(103, 0, -1)))

    @unittest.skipUnless(__import__('os').environ.get('CODEPOST_BROWSER_TEST'),
                         'requires Playwright Chromium')
    def test_offline_search_and_original(self):
        from playwright.sync_api import sync_playwright, expect
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=__import__('os').getenv('CODEPOST_CHROMIUM'))
            page = browser.new_page(offline=True)
            errors = []
            page.on('pageerror', lambda ex: errors.append(str(ex)))
            from unittest.mock import patch
            with patch.object(audit, 'PAGE_JOBS', 100):
                page.goto(audit.publish_console(self.home).as_uri())
            page.get_by_role('link', name='更早记录').click(timeout=1500)
            expect(page.get_by_role('link', name='较新记录')).to_be_visible()
            expect(page.locator('#q')).to_be_focused(timeout=1200)
            page.locator('#q').fill('needle')
            expect(page.locator('aside button')).to_have_count(1)
            page.get_by_text('查看原文', exact=True).click()
            expect(page.locator('dialog')).to_contain_text(self.question)
            expect(page.locator('dialog')).to_contain_text(self.answer)
            expect(page.locator('dialog img')).to_have_count(0)
            page.keyboard.press('Escape')
            page.locator('#q').fill('尾部答案')
            expect(page.locator('aside button')).to_have_count(1)
            page.locator('#q').fill('#1')
            expect(page.locator('aside button')).to_have_count(1)
            retry = page.get_by_role('button', name='如何重投')
            expect(retry).to_have_count(1, timeout=1200)
            retry.click()
            expect(page.locator('dialog')).to_contain_text('不会重新调用模型')
            page.keyboard.press('Escape')
            page.locator('#q').fill('#2')
            expect(page.locator('#detail')).to_contain_text('#2 ')
            expect(retry).to_have_count(0)
            self.assertFalse(errors)
            browser.close()

    def test_attachment_audit_survives_removal(self):
        import shutil
        from unittest.mock import patch
        from email.message import EmailMessage
        from test_post import C
        with tempfile.TemporaryDirectory() as t:
            home = Path(t) / "data"
            home.mkdir()
            db = post.open_db(home / "queue.db")
            m = EmailMessage()
            m["From"] = C["allow"][0]
            m["To"] = C["account"]
            m["Subject"] = "[OC] 附件审计"
            m["Message-ID"] = "<att@example.org>"
            m.set_content("请查看附件")
            m.add_attachment(b"audit-data", maintype="application", subtype="octet-stream", filename="审计.bin")
            post.enqueue(db, m, C)
            jid = db.execute("select rowid from jobs").fetchone()[0]
            db.close()
            page = audit.publish_console(home)
            data = json.loads(page.read_text(encoding="utf8").split("id=data>")[1].split("</script>")[0])
            job = next(j for j in data["jobs"] if j["id"] == jid)
            self.assertEqual(job["attachments"][0]["filename"], "审计.bin")
            self.assertTrue(job["attachments"][0]["available"])
            shutil.rmtree(home / "attachments")
            page = audit.publish_console(home)
            data = json.loads(page.read_text(encoding="utf8").split("id=data>")[1].split("</script>")[0])
            job = next(j for j in data["jobs"] if j["id"] == jid)
            self.assertEqual(job["attachments"][0]["filename"], "审计.bin")
            self.assertFalse(job["attachments"][0]["available"])
            self.assertEqual(len(job["attachments"][0]["sha256"]), 64)
            with patch.object(audit, "DB_LIMIT", 10 * 1024 * 1024):
                (home / "attachments").mkdir()
                with open(home / "attachments" / "large.bin", "wb") as f:
                    f.truncate(11 * 1024 * 1024)
                self.assertEqual(audit.capacity(home), "")

    def test_offline_brand(self):
        import base64
        from panel import PAGE
        icon = Path(__file__).resolve().parents[1] / 'CodePost.png'
        self.assertEqual(PAGE.count(base64.b64encode(icon.read_bytes()).decode()), 2)
        self.assertIn('<b>CodePost 飞笺</b>', PAGE)
        self.assertIn('<span class="slogan">很惭愧，只做了一点微小的工作</span>', PAGE)

    def test_render_failure_preserves_previous_snapshot(self):
        from unittest.mock import patch
        page = audit.publish_console(self.home)
        before = page.read_bytes()
        write = audit.atomic

        def fail_second(path, content):
            if path.name == 'records-2.html':
                raise OSError('disk full')
            write(path, content)

        with patch.object(audit, 'PAGE_JOBS', 100), patch.object(audit, 'atomic', fail_second):
            with self.assertRaises(OSError):
                audit.publish_console(self.home)
        self.assertEqual(page.read_bytes(), before)