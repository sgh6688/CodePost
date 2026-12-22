import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import adapter
import audit
import desk
import inbox_console
import post
import scheduler
from test_post import C, mail


class Recovery(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(desk, 'home', self.home))
        self.path = self.home / 'queue.db'

    def health(self, key):
        return inbox_console.Console(self.home).dispatch('facts', {})['health'][key]['text']

    def test_wall_clock_jump_during_poll(self):
        desk.save(self.home/'settings.json', dict(C, poll_seconds=150))
        clock=Mock()
        clock.monotonic.return_value=0
        wall=[1000]
        calls=[]
        def advance(seconds):
            clock.monotonic.return_value+=seconds
            wall[0]+=seconds
            if clock.monotonic()>=9:
                (self.home/'stop').touch()
        def poll(*args):
            calls.append(clock.monotonic())
            if len(calls)==1:
                wall[0]+=600
            return '正常'
        clock.sleep.side_effect=advance
        with (patch.object(desk,'time',clock),patch.object(desk,'wall_clock',lambda:wall[0]),
              patch('desk.snapshot'),patch('desk.credential'),patch('desk.service'),
              patch('post.poll',poll),patch('scheduler.Pool') as pool):
            desk.worker()
        self.assertEqual(calls,[0,3])
        pool.return_value.recheck.assert_called_once()

    def test_wake_after_capped_backoff(self):
        desk.save(self.home/'settings.json', dict(C, poll_seconds=150))
        clock = Mock()
        clock.monotonic.return_value = 0
        calls = []

        def advance(seconds):
            clock.monotonic.return_value += 30 if clock.monotonic() == 1800 else seconds
            if clock.monotonic() > 2000:
                (self.home/'stop').touch()

        def poll(db, c, pw, emit):
            calls.append(clock.monotonic())
            if len(calls) <= 4:
                emit('IMAP', '收信中断 · 阶段：连接', 'ERROR')
                raise ConnectionError()
            emit('IMAP', '轮询完成 · 0', 'INFO')
            return '正常'

        clock.sleep.side_effect = advance
        with patch.object(desk, 'time', clock), patch('desk.snapshot'), patch('desk.credential'), \
                patch('desk.service'), patch('post.poll', poll), patch('scheduler.Pool') as pool:
            desk.worker()
        self.assertEqual(calls, [0, 300, 900, 1800, 1830, 1980])
        pool.return_value.recheck.assert_called()
        self.assertEqual(self.health('imap'), '轮询完成')
        with closing(scheduler.connect(self.home)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM ops WHERE level='ERROR'").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM ops WHERE detail LIKE '收信恢复%'").fetchone()[0], 1)
    def test_channel_outage_create_resume_and_independent_send(self):
        db = self.enterContext(closing(post.open_db(self.path)))
        api = Mock()
        api.create.side_effect = [ConnectionError(), TimeoutError(), 'ses_a']
        api.ask.return_value = 'answer'
        sent = []
        pool = scheduler.Pool(self.home, C, api, sent.append, desk.record)
        post.enqueue(db, mail(), C)
        pool.publish(db)
        for i in range(2):
            pool.recheck()
            self.assertFalse(pool.work(db, 'model'))
            self.assertFalse(pool.work(db, 'model'))
            self.assertEqual(api.create.call_count, i + 1)
            self.assertEqual(scheduler.status(self.home, C)['queued'], 1)
            self.assertIn('不可用', self.health('opencode'))
        self.assertEqual(db.execute("SELECT count(*) FROM ops WHERE area='OpenCode' AND level='ERROR'").fetchone()[0], 1)
        pool.recheck()
        self.assertTrue(pool.work(db, 'model'))
        self.assertIn('恢复', self.health('opencode'))
        root = db.execute('SELECT rid FROM jobs').fetchone()[0]
        post.enqueue(db, mail('2', parent=root), C)
        pool.publish(db)
        api.probe.side_effect = ConnectionError()
        self.assertFalse(pool.work(db, 'model'))
        self.assertTrue(pool.work(db, 'send'))
        self.assertEqual((api.ask.call_count, len(sent)), (1, 1))
        api.probe.side_effect = None
        pool.recheck()
        self.assertTrue(pool.work(db, 'model'))
        self.assertTrue(pool.work(db, 'send'))
        self.assertEqual([a.args[0] for a in api.ask.call_args_list], ['ses_a', 'ses_a'])
        self.assertEqual((api.create.call_count, len(sent)), (3, 2))
        self.assertIn('恢复', self.health('opencode'))

    def test_old_answer_cannot_clear_new_submit_outage(self):
        db = self.enterContext(closing(post.open_db(self.path)))
        api = Mock()
        pool = scheduler.Pool(self.home, C, api, Mock(), desk.record)
        api.create.return_value = 'ses_a'
        deadlines = []

        def answer(*args):
            pool.unavailable()
            deadlines.append(pool.retry_at)
            return 'answer'

        api.ask.side_effect = answer
        post.enqueue(db, mail(), C)
        pool.publish(db)
        self.assertTrue(pool.work(db, 'model'))
        self.assertEqual((pool.down, pool.retry_at), ('submit', deadlines[0]))
        self.assertIn('不可用', self.health('opencode'))

    def test_old_probe_cannot_clear_new_probe_outage(self):
        api = Mock()
        pool = scheduler.Pool(self.home, C, api, Mock(), Mock())
        pool.unavailable(probe=True)
        deadlines = []

        def delayed_probe():
            pool.unavailable(probe=True)
            deadlines.append(pool.retry_at)

        api.probe.side_effect = delayed_probe
        pool.probe()
        self.assertEqual((pool.down, pool.retry_at), ('probe', deadlines[0]))

    def test_direct_create_failure_releases_claim(self):
        db = self.enterContext(closing(post.open_db(self.path)))
        post.enqueue(db, mail(), C)
        ask, send = Mock(), Mock()
        self.assertFalse(post.step(db, C, Mock(side_effect=ConnectionError()), ask, send))
        self.assertEqual(scheduler.status(self.home, C)['queued'], 1)
        self.assertEqual((ask.call_count, send.call_count), (0, 0))
    def test_resume_launch_race_then_post_submit_disconnect(self):
        db = self.enterContext(closing(post.open_db(self.path)))
        sent = []
        post.enqueue(db, mail(), C)
        post.step(db, C, lambda: 'ses_root', lambda *_: 'answer', sent.append)
        parent = db.execute('SELECT rid FROM jobs').fetchone()[0]
        post.enqueue(db, mail('2', parent=parent), C)
        api = desk.service(dict(C, workspace=str(self.home)), desk.record)
        api.v2 = True
        api.executable = 'missing'
        api.probe = Mock()
        pool = scheduler.Pool(self.home, C, api, sent.append, desk.record)
        pool.publish(db)
        with patch('adapter.subprocess.Popen', side_effect=FileNotFoundError()) as launch:
            self.assertFalse(pool.work(db, 'model'))
            self.assertEqual(launch.call_count, 1)
        self.assertEqual(scheduler.status(self.home, C)['queued'], 1)
        pool.recheck()
        api.ask = Mock(side_effect=ConnectionResetError())
        self.assertTrue(pool.work(db, 'model'))
        self.assertFalse(pool.work(db, 'model'))
        self.assertEqual(api.ask.call_count, 1)
        self.assertEqual(db.execute('SELECT state FROM jobs WHERE rowid=2').fetchone()[0], '处理未知')

    def test_windows_gate_only_requeues_before_cli_launch(self):
        api = adapter.Channel(self.home, Mock())
        api.executable = str(self.home / 'missing.exe')
        # Exercise both real subprocesses even on non-Windows hosts.
        flags = getattr(adapter.subprocess, 'CREATE_NO_WINDOW', 0)
        gate = f'import subprocess; subprocess.CREATE_NO_WINDOW = {flags}\n' + adapter._GATE
        with patch('adapter.os') as platform, \
                patch('adapter.subprocess.CREATE_NO_WINDOW', flags, create=True), \
                patch('adapter._GATE', gate), patch('managed.windows_job'), \
                patch('scheduler.current', return_value=scheduler.Execution(1, 1, Mock())):
            platform.name = 'nt'
            with self.assertRaises(post.Unavailable):
                api.call('run', ['run'], b'question')
            api.executable = sys.executable
            echo = 'import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())'
            self.assertEqual(api.call('run', ['-c', echo], b'question'), b'question')
            script = "import sys; print('FileNotFoundError', file=sys.stderr); sys.exit(125)"
            with self.assertRaises(post.ChannelError):
                api.call('run', ['-c', script], b'question')

    def test_service_process_exit_and_connection_refused_before_request(self):
        db = self.enterContext(closing(post.open_db(self.path)))
        post.enqueue(db, mail(), C)
        api = desk.service(dict(C, workspace=str(self.home)), desk.record)
        local = post.API(C, 'test')
        local.create = Mock(return_value='ses_id')
        api.ready = Mock(side_effect=[local, local, post.ServiceExit(1)])
        pool = scheduler.Pool(self.home, C, api, Mock(), desk.record)
        pool.publish(db)
        self.assertFalse(pool.work(db, 'model'))
        pool.recheck()
        api.ready.side_effect = None
        api.ready.return_value = local
        with patch('http.client.HTTPConnection.connect', side_effect=ConnectionRefusedError()), \
                patch('http.client.HTTPConnection.request') as request:
            self.assertFalse(pool.work(db, 'model'))
            request.assert_not_called()
        pool.recheck()
        local.ask = Mock(return_value='answer')
        self.assertTrue(pool.work(db, 'model'))
        self.assertTrue(pool.work(db, 'send'))
        self.assertEqual((local.ask.call_count, pool.send.call_count), (1, 1))
        self.assertIn('恢复', self.health('opencode'))
    def test_restart_keeps_unknown_separate_from_retriable_failure(self):
        api, send = Mock(), Mock(side_effect=[post.NotSent(), ConnectionResetError(), None, None])
        api.create.side_effect = ['ses_a', 'ses_b']
        api.ask.return_value = 'answer'
        pool = scheduler.Pool(self.home, C, api, send, desk.record)
        with closing(post.open_db(self.path)) as db:
            for i in range(4):
                post.enqueue(db, mail(str(i)), C)
            pool.publish(db)
            for _ in range(2):
                self.assertTrue(pool.work(db, 'model'))
            self.assertTrue(pool.work(db, 'send'))
            self.assertIn('未发送', self.health('smtp'))
            self.assertTrue(pool.work(db, 'send'))
            self.assertIn('投递未知', self.health('smtp'))
            with db:
                db.execute("UPDATE jobs SET due=0 WHERE rowid=1")
                db.execute("UPDATE jobs SET state='处理中',sid='ses_c' WHERE rowid=3")
                db.execute("UPDATE jobs SET state='已有答复',delivery='发送中' WHERE rowid=4")
        with closing(post.open_db(self.path)) as db:
            self.assertFalse(pool.work(db, 'model'))
            self.assertTrue(pool.work(db, 'send'))  # definite rejection only
            self.assertTrue(pool.work(db, 'send'))  # restart notice
            self.assertFalse(pool.work(db, 'send'))
            self.assertEqual([r[0] for r in db.execute('SELECT delivery FROM jobs ORDER BY rowid')],
                             ['SMTP已接收', '投递未知', 'SMTP已接收', '投递未知'])
            self.assertEqual(db.execute('SELECT state FROM jobs WHERE rowid=3').fetchone()[0], '处理未知')
            self.assertEqual((api.ask.call_count, send.call_count), (2, 4))
            self.assertIn('已接收', self.health('smtp'))
    def test_idle_recheck_updates_dashboard_without_submitting(self):
        db = self.enterContext(closing(post.open_db(self.path)))
        api = Mock()
        api.probe.side_effect = [ConnectionError(), ConnectionError(), None]
        pool = scheduler.Pool(self.home, C, api, Mock(), desk.record)
        for _ in range(3):
            pool.recheck()
            with patch.object(pool.stop, 'wait', side_effect=lambda *_: pool.stop.set()):
                pool._run('idle')
            pool.stop.clear()
        self.assertEqual((api.probe.call_count, api.ask.call_count), (3, 0))
        self.assertIn('恢复', self.health('opencode'))
        self.assertEqual(db.execute("SELECT count(*) FROM ops WHERE area='OpenCode' AND level='ERROR'").fetchone()[0], 1)
    def test_managed_launch_errors_do_not_multiply_alerts(self):
        db = self.enterContext(closing(post.open_db(self.path)))
        api = desk.service(dict(C, workspace=str(self.home)), desk.record)
        api._launch = Mock(side_effect=post.ServiceExit(1))
        post.enqueue(db, mail(), C)
        pool = scheduler.Pool(self.home, C, api, Mock(), desk.record)
        pool.publish(db)
        for _ in range(2):
            pool.recheck()
            self.assertFalse(pool.work(db, 'model'))
        self.assertEqual(db.execute("SELECT count(*) FROM ops WHERE area='OpenCode' AND level='ERROR'").fetchone()[0], 1)
        self.assertIn('不可用', self.health('opencode'))
    def test_network_returns_without_wake(self):
        desk.save(self.home/'settings.json', dict(C, poll_seconds=12))
        clock = Mock()
        clock.monotonic.return_value = 0
        def advance(seconds):
            clock.monotonic.return_value += seconds
            if clock.monotonic() > 72:
                (self.home/'stop').touch()
        clock.sleep.side_effect = advance
        with patch.object(desk, 'time', clock), patch('desk.snapshot'), patch('desk.credential'), \
                patch('desk.service'), patch('post.poll', side_effect=[OSError(), OSError(), '正常']), \
                patch('scheduler.Pool') as pool:
            desk.worker()
        pool.return_value.recheck.assert_called_once()
        self.assertIn('恢复', self.health('imap'))
        with closing(scheduler.connect(self.home)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM ops WHERE area='IMAP' AND level='ERROR'").fetchone()[0], 1)
