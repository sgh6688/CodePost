import os
import time
import unittest
from unittest.mock import patch
import test_manual
import test_panel21
import audit
import post


class Routes(unittest.TestCase):
    setUp = test_manual.Manual.setUp
    request = test_manual.Manual.request
    api = test_manual.Manual.api

    def test_search(self):
        with self.db:
            self.db.executemany("""INSERT INTO jobs(account,owner,mid,subject,question,sid,state,delivery)
                VALUES('local','sender',?,'共享','中文正文','long','已收到','待投递')""", [(str(n),) for n in range(65)])
            self.db.execute("UPDATE jobs SET state='已有答复',result='特定回答' WHERE rowid=1")
        hits = self.api('search', {'q':'中文'})
        self.assertEqual(len(hits['items']), 30)
        self.assertNotIn('question', hits['items'][0])
        self.assertEqual(self.api('search', {'q':'中文','before':hits['before']})['items'][0]['id'], 35)
        self.assertEqual(self.api('search', {'q':'特定回答'})['items'][0]['id'], 1)
        self.assertEqual([x['id'] for x in self.api('search', {'q':'#1'})['items']], [1])
        self.assertEqual(self.api('search', {'q':'不存在'})['items'], [])
        self.assertEqual(self.api('round', {'id':1})['job']['answer'], '特定回答')
        self.assertEqual(self.request(self.base+'search', {'q':'中文'}, Origin='null')[0], 403)
        self.assertEqual(self.api('search', {'q':'共享','owner':'sender'})['items'][0]['id'], 65)
        self.assertEqual(self.api('search', {'q':'sender','owner':'other'})['items'], [])
        self.assertEqual(self.request(self.base+'label', {'id':1,'field':'title','value':'口令：never'})[0],403)
        self.api('label', {'id':1,'field':'favorite','value':True})
        self.assertEqual(len(self.api('search', {'favorite':True})['items']),30)
        with self.db:
            self.db.execute("INSERT INTO jobs(account,owner,mid,subject,question,sid,state,delivery) VALUES('other','sender','m','共享','跨账号','long','已收到','待投递')")
        self.assertFalse(self.api('search', {'q':'跨账号','favorite':True})['items'])

    def test_stages(self):
        from datetime import datetime
        base = datetime(2022,1,1,12).timestamp()
        with self.db as db:
            audit.init(db)
            db.execute("""INSERT INTO jobs(account,owner,mid,subject,question,sid,state,delivery)
                VALUES('local','sender','m','主题','任务','sid','已有答复','SMTP已接收')""")
            db.execute("UPDATE archive SET received='2022-01-01 12:00:01'")
            db.execute("""INSERT INTO intake(stamp,account,owner,mid,disposition,job)
                VALUES('2022-01-01 12:00:00','local','sender','m','已建任务',1)""")
            db.executemany("INSERT INTO timeline VALUES(NULL,1,?,?,0)", [
                ('2022-01-01 12:00:04','处理中 / 待投递'),('2022-01-01 12:00:15','已有答复 / 待投递')])
            db.executemany('INSERT INTO delivery_times VALUES(1,?,?,?,?,?)', [
                (1,base+16,base+17,'business','未发送'), (2,base+30,base+34,'business','SMTP已接收')])
            db.executemany("INSERT INTO ops VALUES(NULL,?,'IMAP','轮询完成','INFO')", [
                ('2022-01-01 11:00:00',),('2022-01-01 12:00:00',)])
        scopes = self.api('facts')['stats']['scopes']
        stages = scopes['all']['stages']
        for name,ms in [('轮询间隔',3600000), ('排队',3000), ('模型执行',11000),
                        ('业务回信 · 首次投递',1000), ('业务回信 · 重试投递',4000), ('业务回信 · 端到端',34000)]:
            self.assertEqual(stages[name]['avg_ms'], ms)
        self.assertNotIn('业务回信 · 端到端', scopes['today']['stages'])
        self.assertEqual(stages['排队']['hours'], [0,0,1,0,0])
        self.assertEqual(stages['轮询间隔']['counts'][4], 1)
        self.assertEqual(stages['业务回信 · 重试投递']['samples'][0]['outcome'], 'SMTP已接收')
        with self.db:
            self.db.execute('DROP TABLE delivery_times')
        legacy = self.api('facts')['stats']['scopes']['all']['stages']
        self.assertIsNone(legacy['业务回信 · 投递次数未知']['avg_ms'])

    def test_attachment_warning(self):
        with self.db as db:
            audit.init(db)
            db.execute("INSERT INTO jobs(account,owner,mid,subject,question,sid,state,delivery) VALUES('local','sender','m','主题','任务','sid','已有答复','SMTP已接收')")
            db.execute("INSERT INTO intake(stamp,account,owner,mid,disposition,job) VALUES('2022-01-01 12:00:00','local','sender','m','已建任务',1)")
            db.execute("INSERT INTO attachment_issues VALUES(1,1,'origin','private/path')")
        facts = self.api('facts')
        for name in ('jobs','intakes','issues'):
            self.assertIn('附件未发送', facts[name][0]['categories'])
            self.assertIn('无法确认本轮归属', str(facts[name][0]['attachment_issues']))
            self.assertNotIn('private/path', str(facts[name]))
        self.assertFalse(facts['issues'][0]['retryable'])
        self.assertEqual([x['id'] for x in self.api('search', {'bad':True})['items']], [1])

    def test_progress(self):
        audit.settings(self.home, {}, dict(account='test',allow=[],progress_notice='是'), False, False)
        self.assertIn('progress_notice', self.db.execute('SELECT detail FROM changes').fetchone()[0])


@unittest.skipUnless(os.getenv('CODEPOST_BROWSER_TEST'), 'requires Chromium')
class Browser(unittest.TestCase):
    setUp = test_panel21.Panel21.setUp
    tearDown = test_panel21.Panel21.tearDown

    def wait_until(self, expression):
        # Playwright wait_for_function can require unsafe-eval under the console CSP.
        deadline = time.monotonic() + 10
        while not self.page.evaluate(expression):
            if time.monotonic() >= deadline:
                self.fail('控制台等待超时：' + expression)
            self.page.wait_for_timeout(30)

    @patch.object(audit, 'LIVE_BODY_LIMIT', 1)
    def test_filter_only_fallback(self):
        p = self.page
        with self.db as db:
            db.execute("UPDATE jobs SET owner='older@example.org' WHERE rowid=1")
            db.execute("UPDATE intake SET owner='older@example.org' WHERE job=1")
            db.execute("UPDATE archive SET received='2020-01-01 12:00:00' WHERE job=1")
            db.execute("UPDATE jobs SET state='已有答复' WHERE rowid=2")
        with patch.object(audit, 'PAGE_JOBS', 1):
            audit.publish_console(self.home, self.viewer)
        p.goto(self.viewer.url + '#tasks')
        self.expect(p.locator('#sync')).to_contain_text('历史数据')
        self.assertFalse(p.evaluate('complete || jobs.some(j=>j.id===1)'))
        self.expect(p.locator('#sender')).to_contain_text('older@example.org')
        for field, value in [('sender','older@example.org'), ('end','2020-01-01'), ('bad',True)]:
            p.click('#reset')
            if field == 'bad':
                p.click('#bad')
            elif field == 'sender':
                p.select_option('#sender', value)
            else:
                p.fill('#end', value)
            match = p.locator('#list .item')
            self.expect(match).to_have_count(1)
            self.expect(match).to_contain_text('匹配轮次 #1')
            match.click()
            self.expect(p.locator('#detail section[data-ref="1"]')).to_be_visible()
            p.click('#privacy')
            p.evaluate('refreshFacts()')
            self.assertNotIn('older@example.org', p.inner_text('body'))
            p.click('#privacy')
            p.get_by_text('返回原筛选', exact=True).click()
            self.expect(p.locator('#list .item:focus')).to_contain_text('匹配轮次 #1')
            self.assertEqual(p.evaluate('bad') if field=='bad' else p.input_value('#'+field), value)

    @patch.object(audit, 'LIVE_BODY_LIMIT', 1)
    def test_return_to_second_batch(self):
        p = self.page
        with self.db as db:
            db.executemany("""INSERT INTO jobs(account,owner,mid,subject,question,state,delivery,sid)
                VALUES('local','sender@example.org',?,'同一主题','正文','已收到','待投递','session1')""",
                           [(str(n),) for n in range(30)])
        p.goto(self.viewer.url + '#tasks')
        p.fill('#start', '2000-01-01')
        self.expect(p.locator('#list .item')).to_have_count(30)
        p.get_by_text('下一批', exact=True).click()
        self.expect(p.locator('#list .item')).to_have_count(2)
        p.locator('#list .item').last.click()
        p.get_by_text('返回原筛选', exact=True).click()
        self.expect(p.locator('#list .item:focus')).to_contain_text('匹配轮次 #1')
        p.evaluate('refreshFacts()')
        self.assertEqual(p.input_value('#start'), '2000-01-01')
        self.assertEqual(p.locator('#list .item').count(), 2)
        self.assertTrue(p.locator('#list .item').last.evaluate('b=>b===document.activeElement'))

    def test_search_and_pin(self):
        p = self.page
        with self.db:
            self.db.execute("UPDATE jobs SET state='已有答复',result='唯一回答' WHERE rowid=1")
        with patch.object(audit, 'LIVE_BODY_LIMIT', 1):
            p.goto(self.viewer.url + '#tasks')
            p.fill('#q', '唯一回答')
            self.expect(p.locator('#list')).to_contain_text('匹配轮次 #1')
            p.locator('#list .item').first.focus()
            p.evaluate('refreshFacts()')
            self.assertTrue(p.locator('#list .item:focus').count())
            p.locator('#list .item').first.click()
            self.expect(p.locator('#detail section[data-ref="1"]')).to_contain_text('唯一回答')
            self.assertNotIn('复制整段会话', p.inner_text('#detail'))
            p.get_by_text('返回原筛选', exact=True).click()
            self.assertEqual(p.input_value('#q'), '唯一回答')
        p.fill('#q', '未匹配词-7f99')
        self.expect(p.locator('#detail')).to_contain_text('暂无匹配')
        self.wait_until('!sending && !pending.length')
        self.assertNotIn('未匹配词-7f99', str([tuple(r) for r in self.db.execute('SELECT detail FROM ops')]))
        p.fill('#q', '')
        p.reload()
        self.wait_until('complete')
        for label in ['置顶', '收藏']:
            p.get_by_text(label, exact=True).click()
            self.expect(p.locator('#detail')).to_contain_text('取消'+label)
        p.once('dialog', lambda d: d.accept('专属名称'))
        p.get_by_text('改名', exact=True).click()
        self.expect(p.locator('#list')).to_contain_text('专属名称')
        p.reload()
        self.expect(p.locator('#list')).to_contain_text('专属名称')
        self.expect(p.locator('#detail')).to_contain_text('取消收藏')
        self.expect(p.locator('#detail')).to_contain_text('取消置顶')
        self.assertEqual(self.db.execute('SELECT subject FROM jobs WHERE rowid=1').fetchone()[0], '私有主题')

    def test_times(self):
        p = self.page
        with self.db:
            self.db.execute("INSERT INTO delivery_times VALUES(1,1,100,101.5,'notice','SMTP已接收')")
        p.goto(self.viewer.url + '#stats')
        self.wait_until('complete')
        self.expect(p.locator('#stages')).to_contain_text('处理提示 · 首次投递')
        p.locator('#stages details').filter(has_text='处理提示 · 首次投递').locator('summary').click()
        self.expect(p.locator('#stages')).to_contain_text('任务 #1')
        self.expect(p.locator('#stages')).to_contain_text('未知')
        self.expect(p.locator('#stages')).to_contain_text('12–18 时')
        audit.log(self.home, 'IMAP', '轮询完成')
        p.evaluate('refreshFacts()')
        self.assertTrue(p.locator('#stages details[open]').count())

    def test_queue_alignment(self):
        p = self.page
        p.goto(self.viewer.url + '#tasks')
        self.expect(p.locator('#waitingCount')).to_contain_text('等待补充')
        centers = p.evaluate("""['#queueCount','#liveQueue label','#queueFilter','#waitingCount'].map(s=>{
            const r=document.querySelector(s).getBoundingClientRect();return r.top+r.height/2})""")
        self.assertLessEqual(max(centers)-min(centers), 1, centers)
        if os.getenv('CP_QUEUE_SHOT'):
            p.locator('#liveQueue').screenshot(path=os.environ['CP_QUEUE_SHOT'])

    def test_requeue_links_survive_reload(self):
        p = self.page
        with self.db as db:
            db.execute("UPDATE jobs SET state='未提交',sid=NULL,result='已收到你的邮件，但本次任务未执行。飞笺找不到这封邮件对应的可用会话。',parent='<original@example.org>' WHERE rowid=1")
            post.intake_note(db, 1, '人工恢复', '任务 #2 · 原引用未匹配 · 重查原引用')
            post.intake_note(db, 2, '人工恢复', '重排自流水 #1')
        p.goto(self.viewer.url + '#flow')
        self.wait_until('live')
        p.reload()
        self.wait_until('live')
        detail = p.locator('#detail')
        detail.get_by_role('button',name='查看原流水 #1').click(timeout=2500)
        self.expect(detail).to_contain_text('已重新排队 · 新任务 #2')
        self.assertEqual(detail.get_by_text('重新排队',exact=True).count(), 0)
        self.assertFalse(detail.locator('.mail-ids').evaluate('d=>d.open'))
        detail.get_by_role('button',name='查看新任务 #2').click()
        self.expect(detail.locator('section[data-ref="2"]')).to_contain_text('重排自流水 #1')

    def test_retry_control(self):
        p = self.page
        with self.db as db:
            db.execute("UPDATE jobs SET state='未提交',sid=NULL,result='已收到你的邮件，但本次任务未执行。飞笺找不到这封邮件对应的可用会话。',parent='<original@example.org>' WHERE rowid=2")
        p.goto(self.viewer.url + '#flow')
        self.wait_until('live')
        button=p.get_by_role('button',name='重新排队',exact=True)
        self.expect(button).to_be_visible()
        sent=[]
        def on_retry(route):
            sent.append(route.request.post_data_json)
            route.fulfill(json={'ok':True,'job':3,'message':'已重新排队 · 任务 #3'})
        p.route('**/recover', on_retry)
        dialogs=[]
        p.on('dialog',lambda d:(dialogs.append(d.type),d.dismiss()))
        button.click()
        self.expect(p.locator('#detail')).to_contain_text('已重新排队 · 任务 #3')
        self.assertEqual(sent,[dict(action='retry',confirmed=True,intake=2)])
        self.assertEqual(dialogs,[])
        p.locator('#list .item').last.click()
        self.expect(button).not_to_be_visible()

    def test_retry_not_shown_for_terminal_notice(self):
        p = self.page
        with self.db as db:
            db.execute("UPDATE jobs SET state='未提交',sid=NULL,result='已收到你的邮件，但本次任务未执行。前序任务处理失败，本次任务未执行。' WHERE rowid=2")
        p.goto(self.viewer.url + '#flow')
        self.wait_until('live')
        self.assertEqual(p.get_by_role('button',name='重新排队',exact=True).count(), 0)

    def test_filter(self):
        p = self.page
        p.set_viewport_size(dict(width=375,height=800))
        p.goto(self.viewer.url + '#flow')
        self.wait_until('complete')
        box = p.get_by_label('处置结果')
        self.assertEqual(box.evaluate('s=>getComputedStyle(s).appearance'), 'none')
        self.assertEqual(p.evaluate("replyText({disposition:'只读查询',reply:'SMTP已接收'})"), '是')
        self.assertEqual(box.locator('option', has_text='只读查询').count(), 1)
        box.select_option(label='限流')
        box.focus()
        box.press('Tab')
        p.keyboard.press('Shift+Tab')
        p.evaluate('revision="";refreshFacts()')
        self.wait_until('revision.length>0')
        self.assertEqual(box.input_value(), '限流')
        self.assertTrue(box.evaluate('s=>s===document.activeElement && s.getBoundingClientRect().right<=innerWidth'))
        if os.getenv('CP_FILTER_SHOT'):
            p.locator('#filters').screenshot(path=os.environ['CP_FILTER_SHOT'])