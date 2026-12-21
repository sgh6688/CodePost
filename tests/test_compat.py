import os, tempfile, unittest
from unittest.mock import patch, MagicMock
from pathlib import Path
import post, desk, managed
from test_post import C

class Compatibility(unittest.TestCase):
    def test_desktop_bundle(self):
        with tempfile.TemporaryDirectory() as t, patch.dict(os.environ,LOCALAPPDATA=t,PATH=''):
            app = Path(t)/'Programs'/'ai.opencode.desktop'
            cli = app/'resources'/'opencode-cli.exe'
            cli.parent.mkdir(parents=True)
            gui = app/'OpenCode.exe'
            gui.touch()
            self.assertIsNone(managed.locate(str(gui),windows=True))
            cli.touch()
            for path in (str(gui),str(cli),''):
                self.assertEqual(managed.locate(path,windows=True),str(cli))
            self.assertIsNone(managed.locate(str(app/'missing.exe'),windows=True))
            self.assertIsNone(managed.locate(str(app),windows=True))

    def test_desktop_without_cli(self):
        import checks
        with tempfile.TemporaryDirectory() as t:
            app=Path(t)/'ai.opencode.desktop'
            app.mkdir()
            gui=app/'OpenCode.exe';gui.touch()
            with desk.service(dict(C,workspace=t,opencode_path=str(gui)),lambda *a:None) as channel, patch.object(channel,'call',return_value=b'') as call:
                with self.assertRaises(post.ChannelError) as cm: channel.check(lambda step:None)
                self.assertIn('opencode-cli.exe',checks.reason(cm.exception))
                call.assert_not_called()

    def test_exit_code(self):
        import checks
        with tempfile.TemporaryDirectory() as t, patch('managed.locate', return_value='opencode.cmd'), patch('managed.subprocess.Popen') as proc, patch('managed.windows_job'):
            proc.return_value.poll.return_value = 17
            events = []
            svc = managed.Service(Path(t), lambda *a: events.append(a))
            with self.assertRaises(RuntimeError) as caught:
                svc.start()
            self.assertIn('退出码 17',checks.reason(caught.exception))
            self.assertNotIn('secret',checks.reason(RuntimeError('secret')))

    def test_self(self):
        from test_post import mail
        c = dict(C, allow=[C['account']])
        post.validate(c)
        db = post.open_db(':memory:')
        post.enqueue(db, mail(sender=c['account']), c)
        j = dict(db.execute('select * from jobs').fetchone())
        j['result'] = 'answer'
        m = post.reply(j)
        del m['Auto-Submitted'], m['X-Auto-Response-Suppress']
        post.enqueue(db,m,c)
        self.assertEqual(db.execute('select count(*) from jobs').fetchone()[0],1)
        m.replace_header('Message-ID','<gateway@example.org>')
        post.enqueue(db,m,c)
        self.assertEqual(db.execute('select count(*) from jobs').fetchone()[0],1)
        post.enqueue(db,mail('2',sender=c['account'],parent=j['rid']),c)
        self.assertEqual(db.execute('select count(*) from jobs').fetchone()[0],2)
        db.close()

    def test_no_next(self):
        box = MagicMock()
        box.response.side_effect = lambda k: (k, [b'6' if k=='UIDVALIDITY' else None])
        box.status.return_value = ('OK',[b'INBOX (UIDVALIDITY 6)'])
        db = post.open_db(':memory:')
        with patch('post.inbox') as i:
            i.return_value.__enter__.return_value = box
            for bad in [('NO',[]), ('OK',[None]), ('OK',[b'9 bad'])]:
                box.uid.return_value = bad
                with self.assertRaises(post.UIDError): post.poll(db,C,'x')
                self.assertIsNone(db.execute('select * from cursor').fetchone())
            box.uid.return_value = ('OK',[b''])
            self.assertEqual(post.mailbox_ids(box),(6,1))
            box.uid.return_value = ('OK',[b'2 99 5'])
            post.poll(db,C,'x')
            self.assertEqual(db.execute('select uid from cursor').fetchone()[0],99)
            box.uid.return_value = ('OK',[b'99'])
            post.poll(db,C,'x')
            box.uid.assert_called_with('SEARCH',None,'UID','100:*')
        db.close()

    def test_status_missing_no_cursor(self):
        box=MagicMock()
        box.response.return_value=('UIDVALIDITY',[None])
        box.status.return_value=('NO',[None])
        db=post.open_db(':memory:')
        with patch('post.inbox') as i:
            i.return_value.__enter__.return_value=box
            with self.assertRaisesRegex(post.UIDError,'UIDVALIDITY'):
                post.poll(db,C,'x')
        self.assertIsNone(db.execute('select * from cursor').fetchone())
        db.close()

    def test_status_generation_change(self):
        box=MagicMock()
        box.response.side_effect=[('UIDVALIDITY',[b'6']),('UIDNEXT',[None])]
        box.status.return_value=('OK',[b'INBOX (UIDVALIDITY 7 UIDNEXT 80)'])
        with self.assertRaises(post.UIDError): post.mailbox_ids(box)

    def test_explicit(self):
        with tempfile.TemporaryDirectory() as t, patch.dict(os.environ,PATH=''):
            target=Path(t)/'my tools'/'opencode.exe'
            target.parent.mkdir();target.touch()
            cfg=Path(t)/'settings.json'
            desk.save(cfg,dict(C,opencode_path=str(target)))
            svc=desk.service(desk.load(cfg),print)
            self.assertEqual(svc.executable,str(target))
            self.assertEqual(managed.locate(svc.executable),str(target))
            self.assertIsNone(managed.locate(str(target.parent/'absent.exe')))

    def test_npm(self):
        with tempfile.TemporaryDirectory() as t, patch.dict(os.environ,APPDATA=t,PATH=''):
            target=Path(t)/'npm'/'opencode.cmd'
            target.parent.mkdir();target.touch()
            self.assertEqual(managed.locate('', windows=True),str(target))
