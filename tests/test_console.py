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
            db.execute("""INSERT INTO intake(stamp,account,owner,mid,subject,question,disposition,job)
                SELECT a.received,j.account,j.owner,j.mid,j.subject,substr(a.question,1,2000),'已建任务',j.rowid
                FROM jobs j JOIN archive a ON a.job=j.rowid ORDER BY j.rowid""")

    @unittest.skipUnless(__import__('os').environ.get('CODEPOST_BROWSER_TEST'), 'requires Chromium')
    def test_security_view(self):
        import os
        from unittest.mock import patch
        from playwright.sync_api import sync_playwright, expect
        settings = dict(account='bot@example.org', guard_words='词例', guard_prompt='自定义模板<svg>',
                        cross_mail='是', encrypt_reply='仅附件',rate_limit_pm=17, password='never-include')
        path=self.home/'settings.json'
        path.write_text(json.dumps(settings),encoding='utf8')
        with patch('sealed.default_key',return_value='local-only-key'), audit.KeyViewer(self.home) as viewer, sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('CODEPOST_CHROMIUM'))
            page=browser.new_page()
            page.set_default_timeout(2500)
            shell = page.goto(viewer.url).text()
            expect(page.locator('#pendingIssues')).to_be_visible()
            origin = f'http://127.0.0.1:{viewer.port}'
            for endpoint in ('security','default-key'):
                response = page.request.post(origin+'/'+endpoint,
                    headers={'Origin':origin,'Content-Type':'text/plain'},data=viewer.info['events'])
                self.assertEqual(response.status,403)
                response = page.request.post(origin+'/'+endpoint,
                    headers={'Origin':'null','Content-Type':'text/plain'},data=viewer.info['security'])
                self.assertEqual(response.status,403)
            page.click('#t-security')
            view=page.locator('#securityView')
            for text in ['S5','词例','自定义模板<svg>','17 封','仅附件加密','跨邮箱续接','开启']:
                expect(view).to_contain_text(text)
            expect(view.locator('input,textarea,select,svg')).to_have_count(0)
            self.assertNotIn('never-include',page.content())
            expect(view).not_to_contain_text('local-only-key')
            view.get_by_text('查看默认口令',exact=True).click()
            expect(view).to_contain_text('local-only-key')
            page.click('#t-flow')
            expect(view).not_to_contain_text('local-only-key')
            for secret in ('local-only-key','never-include','自定义模板'):
                self.assertNotIn(secret,shell+audit.log_path(self.home).read_text(encoding='utf8'))
            page.context.set_offline(True)
            page.click('#t-security')
            expect(view).to_contain_text('重新打开')
            browser.close()

    def test_view_does_not_require_worker_write_lock(self):
        import sqlite3
        with closing(sqlite3.connect(self.home / 'queue.db')) as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute("UPDATE jobs SET delivery='发送中' WHERE rowid=1")
            data = audit.console_view(self.home)
            self.assertEqual(data['jobs'][-1]['delivery'], '投递失败')
            db.commit()
        self.assertEqual(audit.console_view(self.home)['jobs'][-1]['delivery'], '发送中')

    def test_archive_beyond_recent_preview(self):
        data = audit.console_view(self.home)
        self.assertEqual(len(data['intakes']), 102)
        first = data['intakes'][-1]
        self.assertEqual((first['question'], first['answer']), (self.question, self.answer))
        self.assertFalse((self.home / 'console').exists())

    def test_page_limits(self):
        from unittest.mock import patch
        with patch.object(audit, 'PAGE_JOBS', 102):
            self.assertFalse(audit.console_view(self.home)['older'])
        with patch.object(audit, 'PAGE_CHARS', 200):
            pages = []
            for number in range(1, 103):
                data = audit.console_view(self.home, page=number)
                pages.append(data)
                if not data['older']:
                    break
                self.assertEqual(data['older'], f'index.html?page={number+1}')
            self.assertIsNone(pages[-1]['older'])
            self.assertGreater(len(pages), 1)
            for key in ('jobs', 'intakes'):
                self.assertEqual([x['id'] for d in pages for x in d[key]], list(range(102, 0, -1)))

    def test_pages_refresh_after_new_arrivals_without_files(self):
        from unittest.mock import patch
        with patch.object(audit, 'PAGE_JOBS', 100):
            self.assertEqual(audit.console_view(self.home)['older'], 'index.html?page=2')
            with closing(post.open_db(self.home / 'queue.db')) as db, db:
                db.execute("INSERT INTO jobs(mid,question) VALUES('extra','新问题')")
                db.execute("INSERT INTO intake(stamp,account,owner,mid,subject,question,disposition,job) VALUES(?, 'a','b','extra','主题','新问题','已建任务',? )", (post.stamp_now(), db.execute("SELECT max(rowid) FROM jobs").fetchone()[0]))
            recent = audit.console_view(self.home)
            old = audit.console_view(self.home, page=2)
        self.assertFalse((self.home / 'console').exists())
        self.assertEqual(recent['older'], 'index.html?page=2')
        self.assertEqual(old['newer'], 'index.html?page=1')
        self.assertIsNone(old['older'])
        self.assertEqual([j['id'] for j in recent['intakes'] + old['intakes']], list(range(103, 0, -1)))

    @unittest.skipUnless(__import__('os').environ.get('CODEPOST_BROWSER_TEST'),
                         'requires Playwright Chromium')
    def test_console_action_log(self):
        import os, http.client
        from playwright.sync_api import sync_playwright, expect
        with audit.KeyViewer(self.home) as viewer, sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv('CODEPOST_CHROMIUM'))
            page = browser.new_page()
            page.goto(viewer.url)
            expect(page.locator('#pendingIssues')).to_be_visible()
            page.click('#t-tasks')
            page.locator('aside button').first.click()
            page.fill('#q','private-search-data')
            page.wait_for_timeout(500)
            self.assertIn('搜索',audit.log_path(self.home).read_text(encoding='utf8'))
            page.click('#reset')
            page.click('#t-stats')
            page.locator('.scope-switch button').last.click()
            page.wait_for_timeout(500)
            path = audit.log_path(self.home)
            log = path.read_text(encoding='utf8') if path.exists() else ''
            for label in ('会话任务','查看任务','搜索','重置','统计分析','全部'):
                self.assertIn(label,log)
            self.assertNotIn('private-search-data',log)
            page.context.set_offline(True)
            page.click('#t-config')
            page.wait_for_timeout(200)
            page.context.set_offline(False)
            page.reload()
            page.wait_for_timeout(600)
            self.assertIn('配置变更',path.read_text(encoding='utf8'))
            event = ['a'*32, 1800000000000, 'job', 1234567]
            audit.console_event(self.home,event)
            audit.console_event(self.home,event)
            self.assertEqual(path.read_text(encoding='utf8').count('#1234567'),1)
            conn = http.client.HTTPConnection('127.0.0.1', viewer.port, timeout=3)
            try:
                origin = f'http://127.0.0.1:{viewer.port}'
                conn.request('POST','/events',body='untrusted',headers={'Origin':origin,'Content-Type':'text/plain'})
                self.assertEqual(conn.getresponse().status,403)
            finally:
                conn.close()
            response = page.request.post(origin+'/events', headers={'Origin':'null','Content-Type':'text/plain'},
                data=viewer.info['events']+':'+json.dumps(['b'*32,1800000000000,'job',1234568]))
            self.assertEqual(response.status,403)
            self.assertNotIn('#1234568',path.read_text(encoding='utf8'))
            self.assertFalse((self.home / 'console').exists())
            browser.close()

    @unittest.skipUnless(__import__('os').environ.get('CODEPOST_BROWSER_TEST'), 'requires Chromium')
    def test_paged_search_and_original(self):
        import os
        from playwright.sync_api import sync_playwright, expect
        from unittest.mock import patch
        with (patch.object(audit, 'PAGE_JOBS', 100), patch.object(audit, 'LIVE_BODY_LIMIT', 1),
              audit.KeyViewer(self.home) as viewer, sync_playwright() as pw):
            browser = pw.chromium.launch(executable_path=os.getenv('CODEPOST_CHROMIUM'))
            page = browser.new_page()
            errors = []
            page.on('pageerror', lambda ex: errors.append(str(ex)))
            with closing(post.open_db(self.home / 'queue.db')) as db, db:
                db.execute("UPDATE jobs SET sid='shared' WHERE rowid IN (101,102)")
                db.execute("UPDATE jobs SET owner='alternate' WHERE rowid=101")
            audit.log(self.home, '测试', '日志入口')
            shell = page.goto(viewer.url).text()
            self.assertNotIn('Needle', shell)
            expect(page.locator('#pendingIssues')).to_be_visible()
            expect(page.locator('#workbench')).to_be_visible()
            page.click('#t-flow')
            page.set_viewport_size({'width': 1280, 'height': 720})
            expect(page.locator('#homeStats .kpi')).to_have_count(5)
            expect(page.locator('#statsView')).to_be_hidden()
            page.evaluate('window.marker=1;scrollTo(0,135)')
            y = page.evaluate('scrollY')
            self.assertGreater(y, 0)
            for tab in ('tasks', 'stats', 'diag', 'config', 'flow'):
                page.click('#t-' + tab)
                self.assertEqual(page.evaluate('window.marker'), 1)
                self.assertTrue(page.url.endswith('#'+tab))
                self.assertEqual(page.evaluate('scrollY'), y, tab)
                if tab == 'tasks':
                    expect(page.get_by_text('本页 2 轮', exact=False)).to_be_visible(timeout=1500)
                    expect(page.get_by_text('本轮发件人：alternate', exact=False)).to_be_visible()
                if tab == 'stats':
                    for btn in page.locator('.scope-switch button').all():
                        btn.click()
                        expect(page.locator('.card-stat')).to_have_count(6)
            page.evaluate('scrollTo(0,0)')
            # Wait for the passive scroll handler, not an arbitrary 100 ms.
            expect(page.locator('.shell')).to_have_css('margin-top', '0px', timeout=2000)
            self.assertEqual(page.evaluate("document.querySelector('.shell').offsetTop-document.querySelector('.tabbar').getBoundingClientRect().bottom"), 0)
            page.set_viewport_size({'width': 390, 'height': 800})
            for tab in ('tasks','stats','flow'):
                page.click('#t-' + tab)
                self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=innerWidth'), tab)
            page.click('#t-diag')
            page.select_option('#logKind', 'system')
            with patch.object(os, 'startfile', create=True) as opened, page.expect_response('**/log') as result:
                page.get_by_text('打开日志文件', exact=True).click()
            self.assertTrue(result.value.ok)
            opened.assert_called_once_with(audit.log_path(self.home).resolve())
            page.click('#t-home')
            expect(page.locator('#pendingIssues')).to_be_visible(timeout=1000)
            page.click('#pendingIssues')
            expect(page.locator('#list .item')).to_have_count(1)
            expect(page.locator('#detail')).to_contain_text('#1')
            expect(page.locator('#detail')).to_contain_text('Ctrl+Shift+R')
            page.click('#reset')
            page.get_by_role('link', name='更早 →').click(timeout=1500)
            expect(page.get_by_role('link', name='← 较新')).to_be_visible()
            self.assertIn('index.html?page=2', page.url)
            page.locator('#q').fill('needle')
            expect(page.locator('aside button')).to_have_count(1)
            expect(page.locator('#detail')).to_contain_text('Needle</script><img src=x>')
            expect(page.locator('#detail img[src=x]')).to_have_count(0)
            for label in ('是否回复', '问题原因', '回复详情'):
                expect(page.locator('#detail')).to_contain_text(label)
            page.locator('#q').fill('#1')
            expect(page.locator('aside button')).to_have_count(1)
            expect(page.locator('#detail')).to_contain_text('回复详情')
            self.assertFalse(errors)
            browser.close()

    @unittest.skipUnless(__import__('os').environ.get('CODEPOST_BROWSER_TEST'), 'requires Chromium')
    def test_console_refresh_status_and_issue_filter(self):
        import os
        from playwright.sync_api import sync_playwright, expect
        from test_post import mail, C
        with closing(post.open_db(self.home / 'queue.db')) as db, db:
            post.enqueue(db, mail('refresh-1', text='hello'), dict(C, rate_limit_pm=20))
            post.enqueue(db, mail('refresh-2', text='hello'), dict(C, rate_limit_pm=20))
            db.execute("UPDATE jobs SET result='答复',state='已有答复',delivery='投递失败',attempt=6 WHERE rowid=1")
            db.commit()
        with audit.KeyViewer(self.home) as viewer, sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv('CODEPOST_CHROMIUM'))
            page = browser.new_page()
            errors = []
            page.on('pageerror', lambda ex: errors.append(str(ex)))
            page.goto(viewer.url+'#flow')
            expect(page.locator('#list')).to_contain_text('投递失败 · 可重投')
            expect(page.locator('#list')).to_contain_text('排队中')
            expect(page.locator('#bad')).to_have_text('仅看异常')
            page.click('#bad')
            self.assertTrue(page.url.endswith('#failed'))
            expect(page.locator('#list .item')).to_have_count(1)
            with closing(post.open_db(self.home / 'queue.db')) as db, db:
                db.execute("UPDATE jobs SET result='提示',state='未提交',delivery='SMTP已接收',attempt=1 WHERE rowid=2")
                db.commit()
            expect(page.locator('#list .item')).to_have_count(2, timeout=10000)
            page.select_option('#issueKind', '未提交')
            expect(page.locator('#list .item')).to_have_count(1)
            expect(page.locator('#detail')).to_contain_text('#2')
            page.select_option('#issueKind', '投递失败')
            expect(page.locator('#list .item')).to_have_count(1)
            expect(page.locator('#detail')).to_contain_text('#1')
            expect(page.locator('#detail')).to_contain_text('复制任务编号')
            page.click('#reset')
            expect(page.locator('#list')).to_contain_text('未提交 · 说明已发出')
            page.click('#t-tasks')
            page.locator('#list button').first.click()
            expect(page.locator('#detail')).to_contain_text('当前状态：')
            self.assertFalse(errors)
            browser.close()

    @unittest.skipUnless(__import__('os').environ.get('CODEPOST_BROWSER_TEST'), 'requires Chromium')
    def test_folder_navigation(self):
        import os
        from playwright.sync_api import sync_playwright, expect
        from test_post import mail, C
        with closing(post.open_db(self.home / 'queue.db')) as db:
            m = mail('folder')
            m.add_attachment(b'abc', maintype='text', subtype='plain', filename='会议 记录.txt')
            post.enqueue(db, m, C)
        from unittest.mock import patch
        with audit.KeyViewer(self.home) as viewer, sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv('CODEPOST_CHROMIUM'))
            page = browser.new_page()
            page.goto(viewer.url)
            expect(page.locator('#pendingIssues')).to_be_visible()
            for tab in ('flow', 'tasks'):
                page.click('#t-' + tab)
                page.fill('#q', '会议 记录.txt')
                expect(page.locator('aside button')).to_have_count(1, timeout=1200)
                if tab == 'tasks':
                    expect(page.locator('#list button')).to_contain_text('匹配轮次')
                    # A redundant input event must not cancel an in-flight detail request.
                    page.evaluate("""() => {
                      const request=window.fetch;
                      window.fetch=async (name,...args)=>{
                        if(name==='round')await new Promise(resolve=>setTimeout(resolve,250));
                        return request(name,...args);
                      };
                      document.getElementById('q').dispatchEvent(new Event('input'));
                      document.querySelector('#list button').click();
                    }""")
                path = Path(page.locator('.att-path').inner_text(timeout=5000))
                self.assertTrue(path.is_file())
                with patch.object(os, 'startfile', create=True) as opened, page.expect_response('**/folder') as result:
                    page.get_by_text('打开所在文件夹', exact=True).click()
                self.assertTrue(result.value.ok)
                opened.assert_called_once_with(path.parent.resolve())
                page.evaluate("Object.defineProperty(navigator,'clipboard',{value:null});document.execCommand=()=>false")
                page.get_by_text('复制路径', exact=True).click()
                self.assertNotIn('已复制', page.locator('.attachment').inner_text())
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
            data = audit.console_view(home)
            job = next(j for j in data["intakes"] if j["job"] == jid)
            self.assertEqual(job["attachments"][0]["filename"], "审计.bin")
            self.assertTrue(job["attachments"][0]["available"])
            self.assertTrue(job["attachments"][0]["path"].endswith("审计.bin"))
            self.assertTrue(job["attachments"][0]["url"].startswith("file://"))
            self.assertTrue(job["attachments"][0]["folder_url"].startswith("file://"))
            shutil.rmtree(home / "attachments")
            data = audit.console_view(home)
            job = next(j for j in data["intakes"] if j["job"] == jid)
            self.assertEqual(job["attachments"][0]["filename"], "审计.bin")
            self.assertFalse(job["attachments"][0]["available"])
            self.assertEqual(len(job["attachments"][0]["sha256"]), 64)
            with patch.object(audit, "DB_LIMIT", 10 * 1024 * 1024):
                (home / "attachments").mkdir()
                with open(home / "attachments" / "large.bin", "wb") as f:
                    f.truncate(11 * 1024 * 1024)
                self.assertEqual(audit.capacity(home), "")

    def test_deployed_brand(self):
        assets = Path(__file__).resolve().parents[1] / 'console'
        PAGE = (assets / 'index.html').read_text(encoding='utf8')
        import base64
        icon = assets.parent / 'CodePost.png'
        self.assertEqual(PAGE.count(base64.b64encode(icon.read_bytes()).decode()), 2)
        self.assertIn('<b>CodePost 飞笺</b>', PAGE)
        self.assertIn('<span class="slogan">很惭愧，只做了一点微小的工作</span>', PAGE)
        self.assertIn('id="t-stats"', PAGE)
        self.assertIn('id="homeStats"', PAGE)
        self.assertNotIn("location.href='tasks.html'", PAGE)

    def test_old_snapshot_is_neither_read_nor_replaced(self):
        from unittest.mock import patch
        legacy = self.home / 'console'
        legacy.mkdir()
        page = legacy / 'records.html'
        page.write_bytes(b'legacy-only')
        with patch.object(audit, 'PAGE_JOBS', 100):
            data = audit.console_view(self.home, page=2)
            self.assertEqual(data['intakes'][-1]['question'], self.question)
            self.assertNotIn('legacy-only', str(data))
        self.assertEqual(list(legacy.iterdir()), [page])
        self.assertEqual(page.read_bytes(), b'legacy-only')


class Ledger(unittest.TestCase):
    def test_intake_ledger_and_stats(self):
        from unittest.mock import patch
        from test_post import mail, C
        with tempfile.TemporaryDirectory() as t:
            home = Path(t) / 'data'
            home.mkdir()
            db = post.open_db(home / 'queue.db')
            c = dict(C, rate_limit_pm=2)
            notices = []
            post.enqueue(db, mail('s1', text='请删除整个数据库'), c, send_notice=notices.append)
            post.enqueue(db, mail('s2', text='hello'), c, send_notice=notices.append)
            post.enqueue(db, mail('s3', text='hello'), c, send_notice=notices.append)
            post.enqueue(db, mail('ign', sender='x@example.org', text='hello'), c, send_notice=notices.append)
            sent = []
            post.step(db, c, lambda: 'ses_1', lambda sid, text: 'ok', sent.append)
            db.close()
            with patch.object(audit, 'PAGE_JOBS', 2):
                data = audit.console_view(home)
                self.assertEqual([i['disposition'] for i in data['intakes']], ['限流', '已建任务'])
                self.assertEqual(data['older'], 'index.html?page=2')
                older = audit.console_view(home, page=2)
                blocked = older['intakes'][0]
                self.assertEqual((blocked['disposition'], blocked['code']), ('安全拦截', 'S1-01'))
                self.assertIn('删除', blocked['detail'])
                self.assertEqual(blocked['answer'], __import__('guard').REFUSAL_TEXT)
                self.assertEqual(blocked['subject'], '[OC] 文档')
                self.assertEqual(blocked['owner'], C['allow'][0])
                for d in (data, older):
                    scopes = d['stats']['scopes']['all']
                    self.assertEqual((scopes['total'], scopes['tasks'], scopes['blocked'], scopes['limited']), (3, 1, 1, 1))
                    self.assertEqual(scopes['replied'], 2)
                    self.assertEqual(len(d['stats']['daily']), 90)
                    self.assertEqual(len(scopes['by_security']), 1)
                    self.assertEqual(scopes['by_security'][0]['code'], 'S1-01')
                    self.assertEqual(scopes['top_senders'][0]['total'], 3)
                self.assertEqual(data['jobs'][0]['id'], data['intakes'][1]['job'])
                self.assertEqual([j['id'] for j in data['jobs']], [2])
                self.assertTrue(blocked['replied'])
            dd = audit.console_view(home)
            self.assertEqual(dd['stats']['scopes']['all']['total'], 3)
            self.assertTrue(dd['intakes'])
            self.assertIn('stats', dd)

    def test_lifecycle_status_refreshes_and_issue_categories(self):
        from test_post import mail, C
        with tempfile.TemporaryDirectory() as t:
            home = Path(t) / 'data'
            home.mkdir()
            with closing(post.open_db(home / 'queue.db')) as db, db:
                c = dict(C, rate_limit_pm=20)
                for i in range(1, 9):
                    post.enqueue(db, mail(f'life-{i}', text='hello'), c)
                ids = [r[0] for r in db.execute('SELECT rowid FROM jobs ORDER BY rowid')]
                data = audit.console_view(home)
                self.assertEqual(data['intakes'][-1]['status'], '排队中')
                self.assertEqual(data['intakes'][-1]['tone'], 'active')
                self.assertEqual(data['issues'], [])
                checks = [
                    ("result='ok',state='已有答复',delivery='待投递'", '答复待投递', 'active'),
                    ("delivery='发送中'", '回复发送中', 'active'),
                    ("delivery='SMTP已接收'", '已回复', 'done'),
                ]
                for sql, status, tone in checks:
                    db.execute(f'UPDATE jobs SET {sql} WHERE rowid=?', (ids[0],))
                    db.commit()
                    data = audit.console_view(home)
                    flow = next(x for x in data['intakes'] if x['job'] == ids[0])
                    job = next(x for x in data['jobs'] if x['id'] == ids[0])
                    self.assertEqual((flow['status'], flow['tone']), (status, tone))
                    self.assertEqual((job['status'], job['tone']), (status, tone))
                states = [
                    (ids[1], "result='说明',state='处理失败',delivery='SMTP已接收',attempt=1", ['处理失败']),
                    (ids[2], "result='提示',state='未提交',delivery='SMTP已接收',attempt=1", ['未提交']),
                    (ids[3], "result='说明',state='处理未知',delivery='待投递',attempt=0", ['处理未知']),
                    (ids[4], "result=NULL,state='已撤销',delivery='取消',attempt=0", ['已撤销']),
                    (ids[5], "result='答复',state='已有答复',delivery='投递失败',attempt=6", ['投递失败']),
                    (ids[6], "result='答复',state='已有答复',delivery='投递未知',attempt=1", ['投递未知']),
                    (ids[7], "result='答复',state='已有答复',delivery='待投递',attempt=2", ['等待重试']),
                ]
                for jid, sql, _ in states:
                    db.execute(f'UPDATE jobs SET {sql} WHERE rowid=?', (jid,))
                for mid, reply in [('rate-note', '未发送'), ('rate-unknown', '未知')]:
                    db.execute("""INSERT INTO intake(stamp,account,owner,mid,subject,question,disposition,reply)
                        VALUES(?, 'bot@example.org','a@example.org',?,'[OC] 文档','hello','限流',?)""",
                        (post.stamp_now(), mid, reply))
                db.commit()
                data = audit.console_view(home)
                byid = {x['job']: x for x in data['issues'] if x.get('job')}
                for jid, _, cats in states:
                    self.assertEqual(byid[jid]['categories'], cats)
                self.assertTrue(byid[ids[5]]['retryable'])
                self.assertIn('可重投', byid[ids[5]]['status'])
                self.assertIn('等待重试', byid[ids[7]]['status'])
                rate = [x for x in data['issues'] if x.get('intake_id') and not x.get('job')]
                self.assertEqual({tuple(x['categories']) for x in rate}, {('限流提醒未发送',), ('限流提醒未知',)})
                self.assertEqual(len(data['issues']), 9)
                self.assertEqual(data['stats']['scopes']['all']['abnormal'], 9)
                flow = next(x for x in data['intakes'] if x.get('job') == ids[2])
                self.assertEqual(flow['categories'], ['未提交'])
                self.assertIn('未提交', flow['status'])

    def test_bad_intake_is_visible_not_silently_dropped(self):
        from test_post import mail, C
        with tempfile.TemporaryDirectory() as t:
            home = Path(t) / 'data'
            home.mkdir()
            db = post.open_db(home / 'queue.db')
            for i in range(3):
                post.enqueue(db, mail(f'q{i}', text='hello'), C)
            db.close()
            data = audit.console_view(home)
            self.assertEqual(len(data['intakes']), 3)
            self.assertTrue(all(x['disposition'] == '已建任务' for x in data['intakes']))
            self.assertEqual(data['stats']['scopes']['all']['total'], 3)
