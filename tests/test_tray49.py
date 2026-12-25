import os
import tempfile
import time
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

import desk
from test_post import C


def walk(parent):
    for child in parent.winfo_children():
        yield child
        yield from walk(child)


@unittest.skipUnless(os.getenv('CODEPOST_GUI_TEST'), 'requires graphical desktop')
class TrayConsole(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(desk, 'safety_notice',
                                       side_effect=lambda root, proceed, leave: proceed()))
        self.enterContext(patch.object(desk, 'confirm_authorization_change', return_value=True))

    def test_tray_menu_opens_console_without_restoring_window(self):
        import tkinter as tk
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'data'
            folder.mkdir()
            desk.save(folder / 'settings.json', dict(C, workspace=str(Path(tmp) / 'work')))
            tray = Mock(events=[], available=True, secondary=False)
            opened = []
            checked = {}

            def inspect(root):
                root.update()
                root.withdraw()
                menu = next(w for w in root.winfo_children() if isinstance(w, tk.Menu))
                entries = {}
                for i in range(menu.index('end') + 1):
                    if menu.type(i) == 'command':
                        entries[menu.entrycget(i, 'label')] = i
                self.assertIn('打开控制台', entries)
                menu.invoke(entries['打开控制台'])
                deadline = time.monotonic() + 4
                while not opened and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.02)
                self.assertEqual(len(opened), 1)
                self.assertEqual(root.state(), 'withdrawn')
                # Privacy mode blocks the same entry and records why.
                button = next(w for w in walk(root)
                              if 'text' in w.keys() and w.cget('text') == '隐私模式')
                button.invoke()
                root.update()
                menu.invoke(entries['打开控制台'])
                for _ in range(15):
                    root.update()
                    time.sleep(.02)
                self.assertEqual(len(opened), 1)
                checked['log'] = desk.log_text(folder, 'system')
                root.quit()

            with patch.dict(os.environ, {'CODEPOST_PROFILE_DIR': str(Path(tmp) / 'profile')}), \
                 patch.object(desk, 'home', folder), \
                 patch.object(desk, 'credential', return_value='saved'), \
                 patch.object(desk, 'open_console', side_effect=opened.append), \
                 patch('audit.KeyViewer', return_value=nullcontext(Mock(url='http://127.0.0.1/'))), \
                 patch('tray.Tray', return_value=tray), \
                 patch.object(tk.Tk, 'mainloop', inspect):
                desk.gui()
            self.assertIn('打开控制台', checked['log'])
            self.assertIn('隐私模式或正在退出，未打开', checked['log'])
