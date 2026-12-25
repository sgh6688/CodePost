import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import desk
from test_post import C


def walk(parent):
    for child in parent.winfo_children():
        yield child
        yield from walk(child)


def make_copy(folder, version='2.8.0', *, desk_source=True):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'CodePost.pyw').write_text('from desk import gui\ngui()\n', encoding='utf8')
    if desk_source:
        (folder / 'desk.py').write_text(f"VERSION = '{version}'\n", encoding='utf8')
    return folder / 'CodePost.pyw'


class EntryModel(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.own = make_copy(self.tmp / 'new', desk.VERSION)
        self.old = make_copy(self.tmp / 'old', '2.8.0')

    @staticmethod
    def command(launcher):
        return subprocess.list2cmdline(['pythonw.exe', str(launcher), '--autostart'])

    def test_target_and_version_parsing(self):
        self.assertEqual(desk.autostart_target(self.command(self.old)), str(self.old))
        self.assertEqual(desk.autostart_target(''), '')
        self.assertEqual(desk.autostart_target('no launcher here'), '')
        self.assertEqual(desk.launcher_version(self.old), '2.8.0')
        self.assertEqual(desk.launcher_version(self.tmp / 'none' / 'CodePost.pyw'), '')
        self.assertEqual(desk.version_key('2.8.10'), (2, 8, 10))
        self.assertEqual(desk.version_key(''), ())

    def test_registry_value_read(self):
        class Key:
            def __enter__(self): return self
            def __exit__(self, *args): return False
        class Registry:
            HKEY_CURRENT_USER = 'HKCU'
            def __init__(self, values): self.values = values
            def OpenKey(self, root, path): return Key()
            def QueryValueEx(self, key, name): return self.values[name], 1
        class Missing(Registry):
            def QueryValueEx(self, key, name): raise FileNotFoundError(name)
        value = self.command(self.old)
        self.assertEqual(desk.autostart_value(platform='nt', registry=Registry({desk.AUTOSTART_VALUE: value})), value)
        self.assertEqual(desk.autostart_value(platform='nt', registry=Missing({})), '')
        self.assertEqual(desk.autostart_value(platform='posix'), '')

    def test_action_matrix(self):
        command = self.command(self.old)
        self.assertEqual(desk.autostart_action('active', command, '', self.own)[0], 'skip')
        self.assertEqual(desk.autostart_action('error', command, '', self.own)[0], 'skip')
        self.assertEqual(desk.autostart_action('missing', '', '', self.own)[0], 'fix')
        gone = self.tmp / 'gone' / 'CodePost.pyw'
        self.assertEqual(desk.autostart_action('stale', self.command(gone), '', self.own)[0], 'fix')
        self.assertEqual(desk.autostart_action('stale', self.command(self.own), '', self.own)[0], 'skip')
        action, info = desk.autostart_action('stale', command, '', self.own)
        self.assertEqual((action, info['older'], info['newer'], info['other'], info['dir']),
                         ('ask', True, False, '2.8.0', str(self.old.parent.resolve())))
        newer = make_copy(self.tmp / 'newer', '9.9.9')
        action, info = desk.autostart_action('stale', self.command(newer), '', self.own)
        self.assertEqual((action, info['older'], info['newer']), ('ask', False, True))
        pair = f'{self.old.resolve()}|{self.own.resolve()}'
        self.assertEqual(desk.autostart_action('stale', command, pair, self.own)[0], 'skip')
        unknown = make_copy(self.tmp / 'unknown', desk_source=False)
        action, info = desk.autostart_action('stale', self.command(unknown), '', self.own)
        self.assertEqual((action, info['other'], info['older']), ('ask', '', True))


@unittest.skipUnless(os.getenv('CODEPOST_GUI_TEST'), 'requires graphical desktop')
class CopyDialog(unittest.TestCase):
    def test_copy_and_buttons(self):
        import tkinter as tk
        root = tk.Tk()
        self.addCleanup(root.destroy)
        for older, newer, heading, back, count in (
                (True, False, '开机自启动指向旧版本', '保持原样', 2),
                (False, True, '这次打开的是旧版本', '知道了', 1),
                (False, False, '这次打开的不是开机自启动的版本', '知道了', 2)):
            def inspect():
                win = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
                text = '\n'.join(str(w.cget('text')) for w in walk(win) if w.winfo_class() == 'TLabel')
                self.assertIn(heading, text)
                self.assertIn('开机自启动打开的是：版本 2.8.0', text)
                self.assertIn('D:\\old', text)
                self.assertIn('这次打开的是：版本 ' + desk.VERSION, text)
                if newer:
                    self.assertIn('建议关闭窗口和当前程序，', text)
                    self.assertIn('双击 CodePost.pyw 重新打开。', text)
                for term in ('注册表', 'HKCU', 'Run', '键值', 'autostart'):
                    self.assertNotIn(term, text)
                buttons = [w for w in walk(win) if w.winfo_class() == 'TButton']
                self.assertEqual(len(buttons), count)
                if newer:
                    self.assertNotIn('改到当前版本', [b.cget('text') for b in buttons])
                next(w for w in walk(win) if w.winfo_class() == 'TButton' and w.cget('text') == back).invoke()
            root.after(50, inspect)
            self.assertFalse(desk.confirm_autostart_copy(root, older=older, newer=newer,
                                                         other_version='2.8.0', other_dir='D:\\old',
                                                         own_version=desk.VERSION, own_dir='D:\\new'))
        def switch():
            win = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
            next(w for w in walk(win) if w.winfo_class() == 'TButton' and w.cget('text') == '改到当前版本').invoke()
        root.after(50, switch)
        self.assertTrue(desk.confirm_autostart_copy(root, older=True, other_version='2.8.0',
                                                    other_dir='D:\\old', own_version=desk.VERSION,
                                                    own_dir='D:\\new'))


@unittest.skipUnless(os.getenv('CODEPOST_GUI_TEST'), 'requires graphical desktop')
class ManualLaunchReview(unittest.TestCase):
    def run_gui(self, inspect, *, command, keep=''):
        import sys
        import tkinter as tk
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'data'
            folder.mkdir()
            settings = dict(C, login='', encrypt_reply='否', cross_mail='否', autostart='是',
                            autostart_keep=keep, workspace=str(Path(tmp) / 'work'))
            settings.pop('api_port')
            desk.save(folder / 'settings.json', settings)
            tray = Mock(events=[], available=True, secondary=False)
            with patch.dict(os.environ, {'CODEPOST_PROFILE_DIR': str(Path(tmp) / 'profile')}), \
                 patch.object(desk, 'home', folder), patch('tray.Tray', return_value=tray), \
                 patch.object(desk, 'credential', return_value='saved'), \
                 patch.object(desk, 'safety_notice', side_effect=lambda root, proceed, leave: proceed()), \
                 patch.object(desk, 'autostart_platform', return_value=True), \
                 patch.object(desk, 'autostart_info', return_value=('stale', '')), \
                 patch.object(desk, 'autostart_value', return_value=command), \
                 patch.object(sys, 'argv', ['CodePost.pyw']), \
                 patch.object(tk.Tk, 'mainloop', lambda root: inspect(root, folder)):
                desk.gui()

    def wait(self, root, done):
        deadline = time.monotonic() + 2
        while not done() and time.monotonic() < deadline:
            root.update()
            time.sleep(.01)

    def test_missing_target_is_fixed_without_dialog(self):
        gone = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'gone' / 'CodePost.pyw'
        command = subprocess.list2cmdline(['pythonw.exe', str(gone), '--autostart'])
        def inspect(root, folder):
            with patch.object(desk, 'set_autostart') as registry, \
                 patch.object(desk, 'confirm_autostart_copy') as dialog:
                self.wait(root, lambda: registry.called)
                registry.assert_called_once_with(True)
                dialog.assert_not_called()
            self.assertIn('开机自启动已修正为当前版本', desk.log_text(folder, 'system'))
        self.run_gui(inspect, command=command)

    def test_other_copy_asks_and_switching_writes_entry(self):
        old = make_copy(Path(self.enterContext(tempfile.TemporaryDirectory())) / 'old', '2.8.0')
        def inspect(root, folder):
            with patch.object(desk, 'set_autostart') as registry, \
                 patch.object(desk, 'confirm_autostart_copy', return_value=True) as dialog:
                self.wait(root, lambda: registry.called)
                dialog.assert_called_once()
                self.assertTrue(dialog.call_args.kwargs['older'])
                self.assertEqual(dialog.call_args.kwargs['other_version'], '2.8.0')
                self.assertEqual(dialog.call_args.kwargs['other_dir'], str(old.parent.resolve()))
                registry.assert_called_once_with(True)
            self.assertIn('开机自启动已改为当前版本', desk.log_text(folder, 'system'))
        self.run_gui(inspect, command=self.command(old))

    @staticmethod
    def command(launcher):
        return subprocess.list2cmdline(['pythonw.exe', str(launcher), '--autostart'])

    def test_newer_entry_suggests_restarting_from_new_version(self):
        new = make_copy(Path(self.enterContext(tempfile.TemporaryDirectory())) / 'new', '9.9.9')
        def inspect(root, folder):
            with patch.object(desk, 'set_autostart') as registry, \
                 patch.object(desk, 'confirm_autostart_copy', return_value=False) as dialog:
                self.wait(root, lambda: dialog.called)
                dialog.assert_called_once()
                self.assertTrue(dialog.call_args.kwargs['newer'])
                self.assertFalse(dialog.call_args.kwargs['older'])
                registry.assert_not_called()
            self.assertIn('已提示从新版本打开', desk.log_text(folder, 'system'))
            self.assertEqual(desk.load(folder / 'settings.json')['autostart_keep'], '')
        self.run_gui(inspect, command=self.command(new))

    def test_keep_choice_is_remembered_and_skips_next_time(self):
        old = make_copy(Path(self.enterContext(tempfile.TemporaryDirectory())) / 'old', '2.8.0')
        own = Path(desk.__file__).resolve().with_name('CodePost.pyw')
        pair = f'{old.resolve()}|{own}'
        def inspect(root, folder):
            with patch.object(desk, 'set_autostart') as registry, \
                 patch.object(desk, 'confirm_autostart_copy', return_value=False) as dialog:
                self.wait(root, lambda: dialog.called)
                dialog.assert_called_once()
                registry.assert_not_called()
            self.assertIn('保留原来的开机自启动', desk.log_text(folder, 'system'))
            self.assertEqual(desk.load(folder / 'settings.json')['autostart_keep'], pair)
        self.run_gui(inspect, command=self.command(old))

        def inspect_again(root, folder):
            with patch.object(desk, 'set_autostart') as registry, \
                 patch.object(desk, 'confirm_autostart_copy') as dialog:
                for _ in range(40):
                    root.update()
                    time.sleep(.01)
                dialog.assert_not_called()
                registry.assert_not_called()
        self.run_gui(inspect_again, command=self.command(old), keep=pair)
