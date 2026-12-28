"""Cold/warm desktop entry checks against a real local console server."""
import json
import os
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from queue import Queue
from unittest.mock import Mock, patch
from urllib.request import build_opener, ProxyHandler

import desk
import post
from test_post import C


def children(root):
    for child in root.winfo_children():
        yield child
        yield from children(child)


@unittest.skipUnless(os.getenv('CODEPOST_GUI_TEST'), 'requires graphical desktop')
class ColdConsoleEntries(unittest.TestCase):
    def exercise(self, first):
        import tkinter as tk
        from tkinter import ttk
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary) / 'data'
            folder.mkdir()
            desk.save(folder / 'settings.json', dict(C, workspace=str(Path(temporary) / 'work')))
            with closing(post.open_db(folder / 'queue.db')):
                pass
            opened = Queue()
            http = build_opener(ProxyHandler({}))

            def launch(viewer):
                started = time.monotonic()
                with http.open(viewer.url, timeout=4) as response:
                    self.assertEqual(response.status, 200)
                with http.open(viewer.url.replace('index.html', 'view?page=1'), timeout=4) as response:
                    payload = json.load(response)
                opened.put((viewer.url, payload, time.monotonic() - started))

            def inspect(root):
                root.update()
                button = next(w for w in children(root) if isinstance(w, ttk.Button)
                              and w.cget('text') == '控制台')
                menu = next(w for w in root.winfo_children() if isinstance(w, tk.Menu))
                index = next(i for i in range(menu.index('end') + 1)
                             if menu.type(i) == 'command'
                             and menu.entrycget(i, 'label') == '打开控制台')
                trigger = {'desktop': button.invoke, 'tray': lambda: menu.invoke(index)}
                urls = []
                try:
                    for entry in (first, 'tray' if first == 'desktop' else 'desktop'):
                        if entry == 'tray':
                            root.withdraw()
                        else:
                            root.deiconify()
                        trigger[entry]()
                        deadline = time.monotonic() + 6
                        while opened.empty() and time.monotonic() < deadline:
                            root.update()
                            time.sleep(.01)
                        self.assertFalse(opened.empty(), f'{entry} did not reach a ready HTTP console')
                        url, payload, elapsed = opened.get_nowait()
                        urls.append(url)
                        self.assertTrue(payload['full'])
                        self.assertIsInstance(payload.get('revision'), str)
                        self.assertLess(elapsed, 4)
                        deadline = time.monotonic() + 2
                        while button.instate(['disabled']) and time.monotonic() < deadline:
                            root.update()
                            time.sleep(.01)
                        self.assertFalse(button.instate(['disabled']))
                        if entry == 'tray':
                            self.assertEqual(root.state(), 'withdrawn')
                    self.assertEqual(urls[0], urls[1], 'warm opening should reuse the viewer')
                finally:
                    root.quit()

            with patch.dict(os.environ, {'CODEPOST_PROFILE_DIR': str(Path(temporary) / 'profile')}), \
                 patch.object(desk, 'home', folder), \
                 patch.object(desk, 'credential', return_value='saved'), \
                 patch.object(desk, 'safety_notice', side_effect=lambda root, proceed, leave: proceed()), \
                 patch.object(desk, 'open_console', side_effect=launch), \
                 patch('socket.getfqdn', side_effect=AssertionError('loopback must not resolve names')), \
                 patch('tray.Tray', return_value=Mock(events=[], available=True, secondary=False)), \
                 patch.object(tk.Tk, 'mainloop', inspect):
                desk.gui()

    def test_desktop_cold_then_tray_warm(self):
        self.exercise('desktop')

    def test_tray_cold_then_desktop_warm(self):
        self.exercise('tray')
