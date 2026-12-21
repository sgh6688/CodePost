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
            files=list((folder.parent/'log').glob('*'))
            self.assertEqual(len(files),3)
            self.assertTrue(all(f.stat().st_size<=256 for f in files))
            self.assertIn('21x',(folder.parent/'log/CodePost.log').read_text(encoding='utf8'))
            self.assertEqual({x.name for x in Path(t).iterdir()},{'data','log'})

    def test_bounded(self):
        with tempfile.TemporaryDirectory() as t:
            f=Path(t)/'data';f.mkdir();db=post.open_db(f/'queue.db')
            db.executemany("insert into jobs(mid,state,delivery,question) values(?,'已有答复','SMTP已接收',?)",[(i,'q'*3200) for i in range(800)])
            db.commit();db.close();audit.publish(f)
            def payload(name):
                html=(f.parent/'console'/name).read_text(encoding='utf8')
                return json.loads(html.split('id=data>')[1].split('</script>')[0])
            self.assertEqual(len(payload('dashboard.html')['jobs']),100)
            self.assertLess((f.parent/'console/dashboard.html').stat().st_size,500000)
            audit.publish(f,50);old=payload('history.html')['jobs'];self.assertEqual(old[0]['id'],50)
            self.assertEqual(payload('dashboard.html')['jobs'][0]['id'],800)
            self.assertFalse(list(f.glob('*.html')))
            self.assertEqual({i.name for i in (f.parent/'console').iterdir()},{'dashboard.html','history.html'})
            msg=audit.capacity(f)
            with patch.object(audit,'DB_LIMIT',1):msg=audit.capacity(f)
            self.assertIn('暂停',msg);self.assertIn('queue.db',msg);self.assertIn('备份',msg);self.assertIn('不要删除',msg)
            with closing(sqlite3.connect(f/'queue.db')) as db:self.assertEqual(db.execute('select count(*) from archive').fetchone()[0],800)