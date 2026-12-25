import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import audit
import post


@unittest.skipUnless(os.getenv('CODEPOST_BROWSER_TEST'), 'requires Playwright Chromium')
class Panel21(unittest.TestCase):
    def setUp(self):
        from playwright.sync_api import expect, sync_playwright
        self.expect = expect
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = db = self.enterContext(closing(post.open_db(self.home / 'queue.db')))
        with db:
            for mid in ('one', 'two'):
                db.execute("""INSERT INTO jobs(account,owner,mid,subject,question,state,delivery,sid)
                    VALUES('local','sender@example.org',?,'私有主题','正文内容','处理未知','SMTP已接收','session1')""", (mid,))
            db.execute("UPDATE jobs SET result='任务 #1 · 执行超时。实际耗时：60 秒；上限：1 分钟。' WHERE rowid=1")
            db.execute("""INSERT INTO intake(stamp,account,owner,mid,subject,question,disposition,job)
                SELECT a.received,j.account,j.owner,j.mid,j.subject,a.question,'已建任务',j.rowid
                FROM jobs j JOIN archive a ON a.job=j.rowid ORDER BY j.rowid""")
        self.viewer = self.enterContext(audit.KeyViewer(self.home))
        self.enterContext(patch.object(audit, 'PAGE_JOBS', 1))
        pw = self.enterContext(sync_playwright())
        browser = pw.chromium.launch(executable_path=os.getenv('CODEPOST_CHROMIUM'))
        self.addCleanup(browser.close)
        self.page = browser.new_page(permissions=['clipboard-read', 'clipboard-write'])
        self.page.set_default_timeout(3500)
        self.errors = []
        self.page.on('pageerror', lambda e: self.errors.append(str(e)))

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def test_workbench_and_legacy(self):
        p = self.page
        p.goto(self.viewer.url)
        self.expect(p.locator('#pageTitle')).to_have_text('工作台')
        self.assertNotIn('异常件', p.inner_text('#nav'))
        self.assertIn('待处理异常', p.inner_text('#workbench'))
        self.assertIn('未知', p.inner_text('#workbench'))
        p.click('#today')
        self.assertTrue(p.input_value('#start'))
        p.goto(self.viewer.url + '#failed')
        p.reload()
        self.expect(p.locator('#pageTitle')).to_have_text('收件流水')
        self.expect(p.locator('#list .item')).to_have_count(2)
        self.assertIn('正文内容', p.inner_text('#detail'))

    def test_live_history_and_diagnostic(self):
        p = self.page
        with self.db:
            self.db.execute("INSERT INTO exceptions VALUES(1,'timeout',60,1)")
        audit.log(self.home, 'SMTP', '#1 回复失败 · 是否回复：否 · 原因：TimeoutError · errno=60 · token=hidden', 'ERROR')
        p.goto(self.viewer.url + '#flow')
        self.expect(p.locator('#list .item')).to_have_count(2)
        p.fill('#q', '#1')
        self.expect(p.locator('#list .item')).to_have_count(1)
        detail = p.locator('#detail')
        for text in ('执行超时', '处理提示', 'SMTP已接收', '结果未知'):
            self.expect(detail).to_contain_text(text)
        detail.get_by_text('复制异常原因', exact=True).click()
        self.expect(detail).to_contain_text('已复制')
        copied = p.evaluate('navigator.clipboard.readText()')
        for text in ('执行超时', '60 秒', '1 分钟', 'TimeoutError', 'errno=60', 'SMTP已接收', '2.10.0'):
            self.assertIn(text, copied)
        for text in ('私有主题', '@', '正文内容', 'token', 'hidden'):
            self.assertNotIn(text, copied)
        detail.get_by_text('定位会话轮次').click()
        self.assertEqual(detail.locator('section[data-ref]').evaluate_all('(els)=>els.map(x=>x.dataset.ref)'), ['1','2'])
        p.get_by_text('返回原筛选').click()
        self.assertEqual(p.input_value('#q'), '#1')
        p.click('#t-stats')
        self.assertIn('任务成功', p.inner_text('#statsView'))
        self.assertIn('异常通知', p.inner_text('#statsView'))

    def test_live_resolution_and_reconnect(self):
        p = self.page
        p.goto(self.viewer.url + '#failed')
        self.expect(p.locator('#sync')).to_contain_text('实时')
        self.assertNotIn('数据时间', p.inner_text('#sync'))
        self.assertNotIn('数据时间', p.inner_text('header'))
        detail = p.locator('#detail')
        self.assertIn('标记已处理', detail.inner_text())
        self.assertNotIn('重发已有结果', detail.inner_text())
        detail.locator('textarea').fill('已人工核对')
        detail.get_by_text('标记已处理').click()
        self.expect(detail).to_contain_text('异常详情 · 已处理')
        self.assertEqual(self.db.execute('select status,note from resolutions where intake=2').fetchone()[:], ('resolved','已人工核对'))
        p.click('#t-home')
        self.expect(p.locator('#pendingIssues')).to_contain_text('1')
        p.click('#pendingIssues')
        self.assertEqual(p.locator('#list .item').count(), 1)
        p.click('#reset')
        p.fill('#q', '私有主题')
        self.expect(p.locator('#list .item')).to_have_count(2)
        diagnosis = detail.locator('.incident details').first
        self.assertFalse(diagnosis.evaluate('e=>e.open'))
        diagnosis.locator('summary').click()
        self.assertTrue(diagnosis.evaluate('e=>e.open'))
        p.focus('#q')
        p.context.set_offline(True)
        self.expect(p.locator('#sync')).to_contain_text('重连', timeout=8000)
        with self.db:
            self.db.execute("UPDATE jobs SET state='处理失败' WHERE rowid=1")
            self.db.execute("INSERT INTO intake(stamp,subject,disposition) VALUES('2025-01-01','私有主题','限流')")
        p.context.set_offline(False)
        self.expect(p.locator('#sync')).to_contain_text('新增 1 条', timeout=8000)
        self.assertEqual(p.locator('#list .item').count(), 3)
        self.assertEqual(detail.get_attribute('data-ref'), '1')
        self.assertTrue(diagnosis.evaluate('e=>e.open'))
        self.assertFalse(detail.locator('.mail-ids').evaluate('e=>e.open'))
        self.assertEqual(p.evaluate('document.activeElement.id'), 'q')
        self.assertIn('执行失败', detail.inner_text())

    def test_chat_and_projection(self):
        p = self.page
        with self.db:
            self.db.execute("""UPDATE jobs SET state='已有答复',result='**答复** <img src=x>
```py
print(1)
```
口令：NOT-FOR-COPY' WHERE rowid=2""")
        p.goto(self.viewer.url + '#tasks')
        self.expect(p.locator('#sync')).to_contain_text('实时')
        self.assertEqual(p.locator('#detail .answer strong').count(), 1)
        self.assertEqual(p.locator('#detail img').count(), 0)
        p.get_by_text('复制代码', exact=True).click()
        self.expect(p.locator('#detail')).to_contain_text('已复制')
        self.assertEqual(p.evaluate('navigator.clipboard.readText()'), 'print(1)')
        p.get_by_text('复制整段会话', exact=True).click()
        self.expect(p.locator('#detail .chat-tools')).to_contain_text('已复制')
        text = p.evaluate('navigator.clipboard.readText()')
        self.assertIn('正文内容', text)
        self.assertIn('答复', text)
        self.assertNotIn('NOT-FOR-COPY', text)
        p.fill('#q', '私有主题')
        p.click('#privacy')
        p.reload()
        for tab in ('home','flow','tasks','stats','diag','config','security'):
            p.click('#t-' + tab)
            self.assertIn('投屏保护', p.inner_text('body'))
            for private in ('私有主题','sender@','正文内容','NOT-FOR-COPY'):
                self.assertNotIn(private, p.inner_text('body'))
            self.assertFalse(p.locator('#detail').is_visible())
        p.click('#t-tasks')
        p.click('#privacy')
        self.expect(p.locator('#detail')).to_contain_text('正文内容')

    def test_queue_waiting_and_links(self):
        p = self.page
        with self.db:
            self.db.execute("UPDATE jobs SET state='等待口令'")
            self.db.executemany('INSERT INTO envelopes VALUES(?,1,1,?)', [(1,1),(2,0)])
        p.goto(self.viewer.url)
        self.expect(p.locator('#sync')).to_contain_text('实时')
        self.expect(p.locator('#queueCount')).to_contain_text('运行')
        self.assertIn('等待补充', p.inner_text('#liveQueue'))
        self.assertIn('补口令', p.inner_text('#queueItems'))
        self.assertNotIn('#1', p.inner_text('#queueItems'))
        p.click('#running')
        self.assertNotIn('补口令', p.inner_text('#queueItems'))
        p.select_option('#queueFilter', 'waiting')
        p.locator('#queueItems').get_by_text('查看会话').click()
        self.assertEqual(p.inner_text('#pageTitle'), '会话任务')
        self.assertIn('补口令', p.inner_text('#detail'))

    def test_resend_once_and_shared_timeline(self):
        from test_post import C
        import inbox_console
        p = self.page
        with self.db:
            for table in ('jobs', 'intake'):
                self.db.execute(f"UPDATE {table} SET account=?,owner=?,subject='[OC] 测试' WHERE rowid=2",
                                (C['account'], C['allow'][0]))
            self.db.execute("UPDATE jobs SET state='已有答复',delivery='投递失败',result='原答复',attempt=6 WHERE rowid=2")
            self.db.execute("INSERT INTO intake_events VALUES(NULL,2,?,'附件检查','已读取')", (post.stamp_now(),))
        p.goto(self.viewer.url + '#flow')
        self.expect(p.locator('#sync')).to_contain_text('实时')
        p.get_by_text('定位会话轮次').click()
        detail = p.locator('#detail section[data-ref="2"]')
        self.assertIn('附件检查', detail.text_content())
        p.on('dialog', lambda d: d.accept())
        requests = []
        p.on('request', lambda r: requests.append(r.post_data_json) if r.url.endswith('/recover') else None)
        with patch.object(inbox_console.desk, 'load', return_value=C):
            detail.get_by_text('重发已有结果').evaluate('b=>{b.click();b.click()}')
            self.expect(detail).to_contain_text('待投递')
            self.expect(detail).to_contain_text('重投已有结果 · 原任务 #2')
            self.assertNotIn('重发已有结果', detail.inner_text())
        self.assertEqual(requests, [dict(intake=2,action='resend',confirmed=True)])
        self.assertEqual(self.db.execute('SELECT result FROM jobs WHERE rowid=2').fetchone()[0], '原答复')