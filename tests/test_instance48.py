import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import desk


class LockNote(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.profile = self.tmp / 'profile'
        self.profile.mkdir()

    def test_roundtrip_and_release(self):
        handle = desk.lock_open(self.profile, 'desktop.lock')
        self.assertIsNotNone(handle)
        desk.lock_note(handle)
        self.assertIsNone(desk.lock_open(self.profile, 'desktop.lock'))
        info = desk.lock_info(self.profile / 'desktop.lock')
        self.assertEqual(info['version'], desk.VERSION)
        self.assertEqual(info['dir'], str(Path(desk.__file__).resolve().parent))
        self.assertEqual(info['pid'], os.getpid())
        desk.lock_close(handle)
        self.assertEqual((self.profile / 'desktop.lock').read_bytes(), b'')
        self.assertIsNone(desk.lock_info(self.profile / 'desktop.lock'))

    def test_stale_note_is_overwritten_not_reported(self):
        (self.profile / 'desktop.lock').write_text(
            json.dumps({'version': '1.0.0', 'dir': r'D:\Gone'}), encoding='utf8')
        handle = desk.lock_open(self.profile, 'desktop.lock')
        self.assertIsNotNone(handle)
        desk.lock_note(handle)
        self.assertEqual(desk.lock_info(self.profile / 'desktop.lock')['version'], desk.VERSION)
        desk.lock_close(handle)

    def test_unknown_and_damaged(self):
        path = self.tmp / 'desktop.lock'
        for payload in (b'', b'garbage', b'\n{garbage', b'\n[]', b'\n{"version":1,"dir":"x"}',
                        b'\n{"version":"2.9.0"}', b'\n{"version":"2.9.0","dir":7}'):
            path.write_bytes(payload)
            self.assertIsNone(desk.lock_info(path), payload)
        title, body = desk.instance_notice(None)
        self.assertEqual(title, '飞笺已在运行')
        self.assertEqual(body, '已有一个飞笺在运行，版本未知（可能是较旧的版本）。'
                              '请先在托盘里退出它，再打开这一份。')
        self.assertEqual(desk.instance_notice(desk.lock_info(path))[1], body)

    def test_notice_matrix(self):
        current = desk.VERSION
        title, body = desk.instance_notice({'version': '2.8.4', 'dir': r'D:\Tools\CodePost-2.8.4'})
        self.assertEqual(title, '已有旧版本正在运行')
        for part in ('2.8.4', r'D:\Tools\CodePost-2.8.4', current, '请先退出旧版本'):
            self.assertIn(part, body)
        title, body = desk.instance_notice({'version': current, 'dir': r'D:\Tools\Now'})
        self.assertEqual(title, '飞笺已在运行')
        self.assertIn('托盘', body)
        self.assertIn(r'D:\Tools\Now', body)
        title, body = desk.instance_notice({'version': '99.0.0', 'dir': r'D:\Tools\New'})
        self.assertEqual(title, '已有更新的版本正在运行')
        for part in ('99.0.0', r'D:\Tools\New', current, '建议直接使用那一份'):
            self.assertIn(part, body)
        for text in (title, body):
            for word in ('注册表', 'HKCU', 'PID', 'Tcl', '进程号'):
                self.assertNotIn(word, text)


@unittest.skipUnless(os.getenv('CODEPOST_GUI_TEST'), 'requires graphical desktop')
class RunningInstanceDialog(unittest.TestCase):
    def test_dialog_reports_running_version_and_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp) / 'profile'
            profile.mkdir()
            holder = desk.lock_open(profile, 'desktop.lock')
            self.assertIsNotNone(holder)
            desk.lock_note(holder, version='2.8.4', dir=r'D:\Tools\CodePost-2.8.4')
            tray = Mock(events=[], available=True, secondary=False)
            shown = {}

            def info(title, body, **kwargs):
                shown.update(title=title, body=body)

            try:
                with patch.dict(os.environ, {'CODEPOST_PROFILE_DIR': str(profile)}), \
                     patch('tray.Tray', return_value=tray), \
                     patch('tkinter.messagebox.showinfo', side_effect=info) as dialog:
                    desk.gui()
                dialog.assert_called_once()
            finally:
                desk.lock_close(holder)
            self.assertEqual(shown['title'], '已有旧版本正在运行')
            self.assertIn('2.8.4', shown['body'])
            self.assertIn(r'D:\Tools\CodePost-2.8.4', shown['body'])
            self.assertIn('请先退出旧版本', shown['body'])
