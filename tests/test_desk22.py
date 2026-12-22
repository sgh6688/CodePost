import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import desk
import post
from test_post import C


@unittest.skipUnless(os.environ.get('CODEPOST_GUI_TEST'), 'requires Tk')
class StoragePage(unittest.TestCase):
    def test_migrate_after_worker_stops(self):
        import tkinter as tk
        from tkinter import ttk

        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        profile, target = base / 'profile', base / '新目录'
        source = profile / 'data'
        source.mkdir(parents=True)
        target.mkdir()
        self.enterContext(patch.dict(os.environ, CODEPOST_PROFILE_DIR=str(profile)))
        self.enterContext(patch.object(desk, 'home', source))
        self.enterContext(patch.object(desk, 'credential', return_value='test'))
        self.enterContext(patch.object(desk, 'snapshot', return_value=True))
        self.enterContext(patch('tray.Tray', return_value=Mock(events=[], secondary=False), create=True))
        cfg = dict(C, workspace=str(base / 'work'), data_dir=str(source), progress_notice='5分钟')
        desk.save_profile(cfg)
        desk.save(source / 'settings.json', cfg)
        post.open_db(source / 'queue.db').close()

        def inspect(root):
            root.update()
            def walk(w):
                for child in w.winfo_children():
                    yield child
                    yield from walk(child)
            button = next(w for w in walk(root) if isinstance(w, ttk.Button) and w['text'] == '迁移数据')
            page = button.master
            while not isinstance(page.master, ttk.Notebook):
                page = page.master
            page.master.select(page)
            root.update()
            def text():
                return '\n'.join(str(x['text']) for x in walk(page) if isinstance(x, ttk.Label))
            def tick():
                root.after(800, root.quit)
                root.tk.mainloop()
            for hint in (r'%APPDATA%\CodePost\settings.json', 'data_dir', '首次', '只填表', '停止后台',
                         '本机空目录', '主库满', '保留原目录', '重新打开控制台', '默认目录'):
                self.assertIn(hint, text())
            worker = desk.lock_open(source)
            self.assertIsNotNone(worker)
            try:
                tick()
                self.assertTrue(button.instate(['disabled']))
                self.assertIn('不可迁移', text())
            finally:
                desk.lock_close(worker)
            tick()
            self.assertFalse(button.instate(['disabled']))
            self.assertIn('可迁移', text())
            with patch('tkinter.filedialog.askdirectory', return_value=str(target)), \
                 patch('tkinter.messagebox.askyesno', return_value=True), \
                 patch('tkinter.messagebox.showerror') as error:
                button.invoke()
                root.update()
                error.assert_not_called()
            self.assertIn('自定义目录', text())
            self.assertEqual(next(x for x in walk(page) if isinstance(x, ttk.Entry)).get(), str(target))
            self.assertTrue((source / 'queue.db').exists())
            self.assertEqual(desk.startup_home(), target)
            self.assertEqual(desk.load(target / 'settings.json')['progress_notice'], '5分钟')

        with patch.object(tk.Tk, 'mainloop', inspect):
            desk.gui()
