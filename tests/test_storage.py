import unittest, tempfile, sqlite3, json, re
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import audit, post

class Storage(unittest.TestCase):
    def test_rotate_and_contain(self):
        with tempfile.TemporaryDirectory() as t:
            folder=Path(t)/'data';folder.mkdir()
            with patch.object(audit,'LOG_LIMIT',256,create=True):
                for n in range(22):audit.log(folder,'日志',str(n)+'x'*90)
            files=list((folder/'log').glob('*'))
            self.assertEqual(len(files),3)
            self.assertTrue(all(f.stat().st_size<=256 for f in files))
            self.assertIn('21x',(folder/'log/CodePost.log').read_text(encoding='utf8'))
            self.assertEqual({x.name for x in Path(t).iterdir()},{'data'})

    def test_both_capacity_reasons(self):
        with tempfile.TemporaryDirectory() as t:
            folder=Path(t)
            (folder/'queue.db').write_bytes(b'x')
            with patch('shutil.disk_usage') as usage, patch.object(audit,'DB_LIMIT',1):
                usage.return_value.free=256*1048576-1
                msg=audit.capacity(folder)
                self.assertIn('数据盘',msg)
                self.assertIn('清理主库',msg)
                self.assertIn('位置不变',msg)
                self.assertNotIn('停止后台后',msg)
                usage.return_value.free+=1
                self.assertNotIn('可用空间',audit.capacity(folder))

    def test_bounded(self):
        with tempfile.TemporaryDirectory() as t:
            f=Path(t)/'data';f.mkdir();db=post.open_db(f/'queue.db')
            db.executemany("insert into jobs(mid,state,delivery,question) values(?,'已有答复','SMTP已接收',?)",[(i,'q'*3200) for i in range(800)])
            db.commit();db.close()
            with patch.object(audit,'PAGE_JOBS',100):
                current=audit.console_view(f)
                self.assertEqual(len(current['jobs']),100)
                self.assertLess(len(json.dumps(current,ensure_ascii=False)),1000000)
                self.assertEqual(current['jobs'][0]['id'],800)
                old=audit.console_view(f,page=8)
                self.assertEqual(old['jobs'][0]['id'],100)
                self.assertEqual(old['jobs'][-1]['id'],1)
                self.assertFalse(old.get('older'))
                self.assertEqual(audit.console_view(f)['jobs'][0]['id'],800)
            self.assertFalse(list(f.rglob('*.html')))
            self.assertFalse((f/'console').exists())
            msg=audit.capacity(f)
            with patch.object(audit,'DB_LIMIT',1):msg=audit.capacity(f)
            self.assertIn('暂停',msg);self.assertIn('queue.db',msg);self.assertIn('清理主库',msg);self.assertIn('不要删除',msg)
            with closing(sqlite3.connect(f/'queue.db')) as db:self.assertEqual(db.execute('select count(*) from archive').fetchone()[0],800)


    def test_old_db_upgrade_adds_intake_without_renumbering(self):
        with tempfile.TemporaryDirectory() as t:
            path = Path(t) / 'queue.db'
            with closing(sqlite3.connect(path)) as db:
                db.executescript("""
                    CREATE TABLE jobs(account,owner,mid,parent,subject,question,sid,result,state,delivery,rid,attempt DEFAULT 0,due DEFAULT 0, UNIQUE(account,owner,mid));
                    CREATE TABLE archive(job INTEGER PRIMARY KEY,question TEXT,answer TEXT,received TEXT);
                    CREATE TABLE timeline(seq INTEGER PRIMARY KEY,job INTEGER,stamp TEXT,stage TEXT,attempt INTEGER);
                    CREATE TABLE migrations(name TEXT PRIMARY KEY);
                    INSERT INTO jobs(account,owner,mid,subject,question,state,delivery)
                        VALUES('a','b','<old@x>','主题','旧问题','已有答复','SMTP已接收');
                    INSERT INTO archive VALUES(1,'旧问题','旧回答','2026-01-01 10:00:00.000');
                    INSERT INTO timeline VALUES(NULL,1,'2026-01-01 10:00:00.000','已收到',0);
                    INSERT INTO migrations VALUES('archive_v1');
                """)
                db.commit()
            db = post.open_db(path)
            row = db.execute('select * from intake').fetchone()
            self.assertEqual((row['job'], row['disposition'], row['question']), (1, '已建任务', '旧问题'))
            self.assertEqual(db.execute('select rowid from jobs').fetchone()[0], 1)
            self.assertEqual(db.execute('select answer from archive').fetchone()[0], '旧回答')
            self.assertIsNotNone(db.execute("select 1 from migrations where name='intake_v1'").fetchone())
            db.close()
