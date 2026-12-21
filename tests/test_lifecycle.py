from unittest import TestCase
from unittest.mock import patch
from pathlib import Path
import tempfile
import desk
from test_post import C

class Lifecycle(TestCase):
    def test_preflight_blocks_poll(self):
        with tempfile.TemporaryDirectory() as t, patch.object(desk, 'home', Path(t)), patch.object(desk,'credential',return_value='pw'), patch('desk.checks.run') as check, patch('post.poll') as poll:
            desk.save(Path(t)/'settings.json',C)
            check.side_effect=lambda c,pw,api,emit:emit('OpenCode','服务提前退出 · 退出码 1','ERROR')
            desk.worker(preflight=True)
            poll.assert_not_called()
            status=(Path(t)/'status.txt').read_text(encoding='utf8')
            self.assertIn('启动失败',status)
            self.assertIn('退出码 1',status)
            self.assertNotIn('状态见下方',status)

    def test_logging_fallback(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as t, patch.object(desk,'home',Path(t)), patch('desk.audit.log',side_effect=sqlite3.OperationalError('locked')):
            desk.record('后台','收信失败','ERROR')
            self.assertIn('收信失败',desk.audit.log_path(Path(t)).read_text(encoding='utf8'))

    def test_poll_seconds(self):
        with tempfile.TemporaryDirectory() as t:
            cfg=Path(t)/'settings.json'
            desk.save(cfg,C)
            self.assertEqual(desk.load(cfg)['poll_seconds'],30)
            for n in (10,47,900):
                desk.save(cfg,dict(C,poll_seconds=n))
                self.assertEqual(desk.load(cfg)['poll_seconds'],n)
            for n in (True,9,901,'30',15.2):
                with self.assertRaisesRegex(ValueError,'收信间隔'):
                    desk.save(cfg,dict(C,poll_seconds=n))

    def test_worker_interval(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as t:
            folder=Path(t)
            desk.save(folder/'settings.json',dict(C,poll_seconds=47))
            clock=Mock();clock.monotonic.return_value=0
            ticks=[]
            def advance(seconds):
                clock.monotonic.return_value+=seconds
                if clock.monotonic.return_value>=200:(folder/'stop').touch()
            def receive(*args):
                ticks.append(clock.monotonic())
                if len(ticks)==2:raise TimeoutError()
                return '正常'
            clock.sleep.side_effect=advance
            with patch.object(desk,'home',folder),patch.object(desk,'time',clock),patch.object(desk,'snapshot'),patch.object(desk,'credential',return_value='pw'),patch.object(desk,'service'),patch('post.poll',side_effect=receive),patch('post.step',return_value=False):
                desk.worker()
            self.assertEqual(ticks,[0,48,144,192])

    def test_state_labels(self):
        for active,starting,stopping,status,expected in [
            (True,False,False,'收信：正常','运行中'),(True,False,False,'收信失败','重试中'),(True,False,False,'暂停收信 · 主库达到 512 MiB','收信暂停'),
            (True,False,True,'收信：正常','停止中'),(False,True,False,'已停止','启动中'),
            (False,False,False,'已停止','启动'),(False,False,False,'启动失败','重新启动')]:
            self.assertEqual(desk.start_label(active,starting,stopping,status),expected)