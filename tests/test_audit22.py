import unittest

import audit
import test_manual


class RemoteFacts(unittest.TestCase):
    setUp = test_manual.Manual.setUp
    request = test_manual.Manual.request
    api = test_manual.Manual.api

    def test_query_delivery(self):
        with self.db as db:
            audit.init(db)
            for mid, reply in enumerate(('SMTP已接收', '未知')):
                db.execute("""INSERT INTO intake(stamp,account,owner,mid,disposition,reply)
                    VALUES('2022-01-01 12:00:00','local','sender',?,'只读查询',?)""", (str(mid), reply))
        facts = self.api('facts')
        self.assertEqual(facts['intakes'][1]['status'], '只读查询 · SMTP已接收')
        self.assertEqual(facts['issues'][0]['categories'], ['查询回复未知'])
        stats = facts['stats']['scopes']['all']
        self.assertEqual((stats['replied'], stats['reply_rate'], stats['tasks']), (1, 50, 0))
        self.assertEqual(stats['by_disposition'], [dict(name='只读查询', n=2)])

    def test_timeout_sample(self):
        with self.db as db:
            audit.init(db)
            db.execute("""INSERT INTO jobs(account,owner,mid,subject,question,sid,state,delivery)
                VALUES('local','sender','m','主题','任务','sid','处理未知','SMTP已接收')""")
            db.execute("""INSERT INTO intake(stamp,account,owner,mid,disposition,job)
                VALUES('2022-01-01 12:00:00','local','sender','m','已建任务',1)""")
            db.execute("INSERT INTO exceptions VALUES(1,'timeout',60,1)")
        stats = self.api('facts')['stats']
        for name in ('模型执行', '处理提示 · 端到端'):
            sample = stats['scopes']['all']['stages'][name]['samples'][0]
            self.assertEqual(sample['outcome'], '执行超时 · 结果未知')
        self.assertEqual(stats['outcomes']['success'], 0)
        self.assertEqual(stats['outcomes']['notified'], 1)
