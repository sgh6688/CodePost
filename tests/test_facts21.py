import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError

import audit
import inbox_console
import post
from test_post import C, mail


class Facts(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.db = self.enterContext(closing(post.open_db(self.home / 'queue.db')))
        self.console = inbox_console.Console(self.home)
        for i in range(3):
            post.enqueue(self.db, mail(f'facts-{i}', text='hello'), C)

    def facts(self):
        return self.console.dispatch('facts', {})

    def test_live_snapshot(self):
        with self.db as db:
            db.execute("UPDATE jobs SET state='处理未知',delivery='SMTP已接收' WHERE rowid=1")
            db.execute("INSERT INTO exceptions VALUES(1,'timeout',90,1)")
            db.execute("UPDATE jobs SET sid='s',state='已有答复',delivery='SMTP已接收' WHERE rowid=2")
            db.execute("INSERT INTO claims(job,phase) VALUES(3,'model')")
        audit.log(self.home, 'IMAP', '轮询完成 · 0')
        audit.log(self.home, 'OpenCode', '通过 · 10 ms')
        audit.log(self.home, 'SMTP', '登录 失败 · OSError · sensitive', 'ERROR')
        audit.log(self.home, '投递', '#1 回复失败 · 是否回复：否 · 原因：SMTPDataError · smtp_code=550 · sensitive', 'ERROR')
        with patch.object(audit, 'PAGE_JOBS', 1), audit.KeyViewer(self.home) as viewer:
            url = viewer.url.replace('records.html', 'facts')
            headers = {'Content-Type':'application/json'}
            with self.assertRaises(HTTPError) as caught:
                urlopen(Request(url, b'{}', headers), timeout=5)
            self.assertEqual(caught.exception.code, 403)
            headers['Origin'] = 'http://127.0.0.1:' + str(viewer.port)
            with urlopen(Request(url, b'{}', headers), timeout=5) as response:
                d = json.load(response)
        self.assertEqual([i['id'] for i in d['intakes']], [3, 2, 1])
        self.assertEqual(len(d['jobs']), 3)
        self.assertEqual(d['stats']['outcomes'], dict(tasks=3, success=1, business=1, sent=1, notices=1, notified=1))
        self.assertEqual(d['health']['imap']['text'], '轮询完成')
        self.assertIn('失败', d['health']['smtp']['text'])
        self.assertIn('通过', d['health']['opencode']['text'])
        self.assertNotIn('sensitive', json.dumps(d['health']))
        for row in (d['jobs'][-1], d['intakes'][-1], d['issues'][0]):
            self.assertEqual(row['exception']['code'], 'timeout')
            self.assertIn('超时', row['status'])
        diagnostic = d['intakes'][-1]['diagnostics']
        self.assertEqual(diagnostic[0]['context']['smtp_code'], 550)
        self.assertNotIn('sensitive', json.dumps(diagnostic))
        self.assertEqual(self.db.execute('SELECT job FROM claims').fetchone()[0], 3)
        self.assertEqual(self.db.execute('SELECT count(*) FROM ops').fetchone()[0], 3)

    def test_resolution(self):
        with self.db as db:
            db.execute("UPDATE jobs SET state='未提交',delivery='SMTP已接收' WHERE rowid=1")
        def mark(**kw):
            return self.console.dispatch('resolution', dict({'intake':1, 'status':'resolved', 'note':'已核对'}, **kw))
        for bad in [dict(intake=True), dict(intake=999), dict(status='bad'), dict(note=1),
                    dict(note='token=example'), dict(note='口令：secret'), dict(note='a'*1001)]:
            with self.assertRaises(ValueError):
                mark(**bad)
        for status in ['resolved', 'deferred', 'open']:
            for _ in range(2):
                self.assertEqual(mark(status=status), {'ok':True})
            flow = self.facts()['intakes'][-1]
            self.assertEqual(flow['resolution'], {'status':status, 'note':'已核对'})
            self.assertEqual(flow['state'], '未提交')
        data = json.loads(audit.publish_console(self.home).read_text('utf8').split('id=data>')[1].split('</script>')[0])
        self.assertEqual(data['intakes'][-1]['resolution'], flow['resolution'])
        events = [e for e in data['intake_events'] if e['stage']=='人工处置']
        self.assertEqual(len(events), 3)
        self.assertNotIn('已核对', str(events))

    def recover(self, **kw):
        data = dict({'intake':1, 'action':'resend', 'confirmed':True}, **kw)
        with patch.object(inbox_console.desk, 'load', return_value=self.config):
            return self.console.dispatch('recover', data)

    def test_resend(self):
        self.config = C
        with self.db as db:
            db.execute("UPDATE jobs SET state='已有答复',sid='s',result='done',delivery='投递失败',attempt=6 WHERE rowid=1")
        for bad in (dict(confirmed=1), dict(confirmed=False), dict(action='unsafe')):
            with self.assertRaises(ValueError):
                self.recover(**bad)
        self.config = dict(C, allow=C['allow'][1:])
        self.assertIn('error', self.recover())
        self.config = C
        self.assertEqual(self.recover(), {'ok':True})
        self.assertIn('error', self.recover())
        sent = []
        post.step(self.db, C, self.fail, self.fail, sent.append, lane='send')
        self.assertEqual(len(sent), 1)
        self.assertIn('done', sent[0].get_body().get_content())
        self.assertEqual(self.facts()['intakes'][-1]['delivery'], 'SMTP已接收')

    def test_unsafe_recovery(self):
        self.config = C
        for state, delivery, expected in [('处理未知','SMTP已接收','会话'), ('已有答复','投递未知','SMTP'),
                                          ('安全拦截','投递失败','安全'), ('等待口令','SMTP已接收','口令'),
                                          ('未提交','SMTP已接收','新建'), ('处理失败','SMTP已接收','核对')]:
            with self.db as db:
                db.execute('UPDATE jobs SET state=?,delivery=? WHERE rowid=1', (state, delivery))
            for action in ('fresh','retry','resend'):
                self.assertIn(expected, self.recover(action=action)['error'])
            self.assertEqual(self.db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0], 3)

    def test_premodel_notice_is_an_issue_not_a_success(self):
        with self.db as db:
            db.execute("UPDATE jobs SET result='压缩包异常' WHERE rowid=1")
        post.step(self.db, C, self.fail, self.fail, lambda msg: None)
        d = self.facts()
        self.assertEqual(d['stats']['outcomes']['success'], 0)
        self.assertEqual(d['stats']['outcomes']['notified'], 1)
        self.assertEqual(d['stats']['scopes']['all']['abnormal'], 1)
        for row in (d['intakes'][-1], d['jobs'][-1], d['issues'][0]):
            self.assertIn('未提交', row['categories'])
            self.assertEqual(row['reply_kind'], '处理提示')
            self.assertEqual(row['execution'], '未执行')
            self.assertIn('未提交', row['status'])

    def test_live_diagnostics_no_raw_log(self):
        audit.log(self.home, 'OpenCode', '#1 处理异常 · 原因：HttpFailure · code=503 · token=test-private', 'ERROR')
        audit.log(self.home, '限流', '流水 #2 提醒未发送，不重试 · SMTPDataError · smtp_code=550', 'ERROR')
        audit.log(self.home, 'OpenCode', '#1 运行中 · 已耗时 10 秒 · 上限 60 分钟')
        d = self.facts()
        self.assertNotIn('test-private', json.dumps(d))
        self.assertEqual(d['health']['opencode']['text'], '未知')
        rows = d['intakes'][-1]['diagnostics']
        self.assertIn(503, [x['context'].get('code') for x in rows])
        self.assertIn(550, [x['context'].get('smtp_code') for x in d['intakes'][-2]['diagnostics']])

    def test_large_snapshot_and_legacy_key_tickets(self):
        with self.db as db:
            db.executemany("INSERT INTO intake(stamp,disposition,reply) VALUES(?, '限流','未发送')",
                           [(post.stamp_now(),)] * 501)
            db.execute("UPDATE crypto_history SET protected=? WHERE job=1", (b'never-expose',))
        with audit.KeyViewer(self.home) as viewer:
            d = viewer.commands.dispatch('facts', {})
            self.assertEqual(len({i['id'] for i in d['intakes']}), 504)
            self.assertEqual(len(d['issues']), 501)
            self.assertEqual(len(d['events']), len({e['seq'] for e in d['events']}))
            self.assertNotIn('never-expose', json.dumps(d))
            self.assertEqual(d['jobs'][-1]['crypto']['ticket'], viewer.ticket(1, d['jobs'][-1]['rid']))
        with patch.object(audit, 'LIVE_BODY_LIMIT', 1, create=True):
            self.assertIn('error', self.facts())

    def test_consumed_challenge_is_not_pending(self):
        with self.db as db:
            db.execute("UPDATE jobs SET state='等待口令',delivery='投递失败',result='补充口令' WHERE rowid IN (1,2)")
            db.executemany('INSERT INTO envelopes VALUES(?,1,1,?)', [(1, 1), (2, 0)])
        self.config = C
        d = self.facts()
        self.assertEqual([i['id'] for i in d['intakes'] if i.get('waiting')], [2])
        self.assertIn('已响应', d['intakes'][-1]['status'])
        self.assertIn('error', self.recover())

    def test_cross_channel_resend_rechecks_permission(self):
        with self.db as db:
            db.execute("UPDATE jobs SET state='已有答复',sid='s',delivery='SMTP已接收' WHERE rowid=1")
            db.execute("UPDATE intake SET owner=? WHERE id=2", (C['allow'][1],))
            db.execute("""UPDATE jobs SET state='已有答复',sid='s',delivery='投递失败',result='existing',
                        owner=?,parent=(SELECT rid FROM jobs WHERE rowid=1) WHERE rowid=2""", (C['allow'][1],))
        self.config = C
        self.assertIn('error', self.recover(intake=2))
        self.config = dict(C, cross_mail='是')
        self.assertEqual(self.recover(intake=2), {'ok':True})

    def test_poll_is_not_replaced_by_self_check(self):
        audit.log(self.home, 'IMAP', '收信中断 · 阶段：读取 UID · OSError', 'ERROR')
        poll = self.facts()['health']['imap']
        audit.log(self.home, 'IMAP', '通过 · 10 ms')
        imap = self.facts()['health']['imap']
        self.assertEqual(imap['stamp'], poll['stamp'])
        self.assertIn('收信中断', imap['text'])
        self.assertIn('自检通过', imap['text'])







