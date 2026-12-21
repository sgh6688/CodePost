import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import checks
import managed
import post


class Startup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.events = []
        self.service = managed.Service(Path(tmp.name) / '工作 空间', lambda *a: self.events.append(a))

    def test_real_child_exits_with_large_private_output_twice(self):
        popen = subprocess.Popen
        script = """
import os, sys
print('x' * 200000 + ' private@example.com Subject: private-mail')
print(os.environ['OPENCODE_SERVER_PASSWORD'], 'Bearer private-token EADDRINUSE', file=sys.stderr)
sys.exit(17)
"""
        def child(args, **kwargs):
            if os.name == 'nt':
                return popen([*args[:4], sys.executable, '-c', script], **kwargs)
            return popen([sys.executable, '-c', script], **kwargs)

        with patch('managed.locate', return_value='opencode.exe'), patch('managed.subprocess.Popen', child), \
                patch('managed.secrets.token_urlsafe', return_value='private-password'), \
                patch('post.API.check', side_effect=ConnectionRefusedError):
            with self.assertRaises(post.ServiceExit) as caught:
                self.service.ready()
        log = str(self.events)
        self.assertEqual(log.count('退出码 17'), 2)
        for text in ['stderr', 'stdout', 'EADDRINUSE', '端口', 'opencode.exe', '工作 空间', 'ms']:
            self.assertIn(text, log)
        self.assertIn('端口', checks.reason(caught.exception))
        self.assertNotIn('private', log + checks.reason(caught.exception))
        self.assertIsNone(self.service.proc)

    def test_v1_waits_for_health_then_checks_status(self):
        replies = [{'healthy': False}, {'healthy': True}, {}]
        with patch('managed.locate', return_value='opencode.exe'), patch('managed.subprocess.Popen') as proc, \
                patch('managed.windows_job'), patch('post.API.request', side_effect=replies) as request:
            proc.return_value.poll.return_value = None
            api = self.service.start()
            self.assertIs(api, self.service.api)
            self.assertEqual([call.args[1] for call in request.call_args_list],
                             ['/global/health', '/global/health', '/session/status'])
        self.assertIn('就绪', str(self.events))
        self.assertNotIn(api.auth, str(self.events))

    def test_timeout_and_redacted_paths(self):
        self.service.directory /= 'private@example.com'
        with patch('managed.locate', return_value='opencode.exe'), patch('managed.subprocess.Popen') as proc, \
                patch('managed.windows_job'), patch('managed.time.monotonic', side_effect=[0, 0, 31, 31]):
            proc.return_value.poll.return_value = None
            with self.assertRaises(TimeoutError):
                self.service.start()
        log = str(self.events)
        self.assertIn('31000 ms', log)
        self.assertIn('超时', log)
        self.assertNotIn('private', log)

    def test_known_error_categories(self):
        import io
        for data, label in [(b'Unknown flag: --pure', 'CLI'), (b'ConfigInvalidError', 'config'),
                            ('拒绝访问'.encode('gbk'), 'permission'), (b'Cannot find module', 'runtime')]:
            output = {'stderr': '无输出'}
            managed._drain(io.BytesIO(data), output, 'stderr')
            self.assertEqual(output['stderr'], label)

    def test_windows_command(self):
        exe = r'C:\Program Files\工具\opencode.cmd'
        with patch.dict(os.environ, SystemRoot=r'C:\Windows'):
            self.assertEqual(managed._windows_args([exe, 'serve', '--port', '4166']), [
                r'"C:\Windows\System32\cmd.exe" /d /v:off /s /c ""C:\Program Files\工具\opencode.cmd" serve --port 4166"'])
            args = ['opencode.exe', 'serve']
            self.assertEqual(managed._windows_args(args), args)
            with self.assertRaises(ValueError):
                managed._windows_args([r'C:\%TEMP%\opencode.cmd', 'serve'])

    def test_stage_and_auth_failure(self):
        def check(mark=lambda step: None):
            mark('服务健康及认证')
            mark('健康通过，检查会话 API')
            raise post.HttpFailure(401)
        with patch('managed.locate', return_value='opencode.exe'), patch('managed.subprocess.Popen') as proc, \
                patch('managed.windows_job'), patch('post.API.check', side_effect=check):
            proc.return_value.poll.return_value = None
            with self.assertRaises(post.HttpFailure):
                self.service.start()
        for text in ['会话 API', '401', 'ms']:
            self.assertIn(text, str(self.events))

    def test_spawn_error(self):
        with patch('managed.locate', return_value='opencode.exe'), \
                patch('managed.subprocess.Popen', side_effect=PermissionError(13, 'private-mail')):
            with self.assertRaises(PermissionError):
                self.service.start()
        self.assertIn('创建进程', str(self.events))
        self.assertIn('权限', str(self.events))
        self.assertNotIn('private-mail', str(self.events))
