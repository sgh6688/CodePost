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
    def setUp(self):
        self.enterContext(patch.object(desk, 'safety_notice', side_effect=lambda root, proceed, leave: proceed()))
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        profile, target = base / 'profile', base / '新目录'
        source = profile / 'data'
        source.mkdir(parents=True)
        target.mkdir()
        self.enterContext(patch.dict(os.environ, CODEPOST_PROFILE_DIR=str(profile)))
        self.enterContext(patch.object(desk, 'home', source))
        self.enterContext(patch.object(desk, 'credential', return_value='test'))
        self.enterContext(patch('tkinter.messagebox.showinfo'))
        self.enterContext(patch('tray.Tray', return_value=Mock(events=[], secondary=False), create=True))
        cfg = dict(C, workspace=str(base / 'work'), data_dir=str(source), progress_notice='5分钟')
        desk.save_profile(cfg)
        desk.save(source / 'settings.json', cfg)
        post.open_db(source / 'queue.db').close()

        self.source, self.target = source, target

    def test_migrate_after_worker_stops(self):
        import tkinter as tk
        from tkinter import ttk
        source, target = self.source, self.target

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
            for hint in ('%APPDATA%', 'settings.json', 'data_dir', '首次', '只填表', '① 停止后台', '主库满'):
                self.assertNotIn(hint, text())
            for hint in ('直接点「迁移数据」', '自动停止后台', '空文件夹', '本机磁盘', '网络共享',
                         '程序目录内', '互相包含', '原目录会完整保留', '重新打开控制台', '默认目录',
                         '点「清理主库」', '位置不变', '附件和未完成任务保留'):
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
            with patch('tkinter.filedialog.askdirectory', return_value=str(source)), \
                 patch('tkinter.messagebox.askyesno', return_value=True), \
                 patch('tkinter.messagebox.showerror') as error, \
                 patch.object(desk, 'move_data', side_effect=PermissionError('settings.json data_dir')):
                button.invoke()
                self.assertIn('权限', error.call_args.args[1])
                self.assertNotIn('settings.json', error.call_args.args[1])
                self.assertNotIn('data_dir', error.call_args.args[1])
            self.assertIn('自定义目录', text())
            self.assertEqual(next(x for x in walk(page) if isinstance(x, ttk.Entry)).get(), str(target))
            self.assertTrue((source / 'queue.db').exists())
            self.assertEqual(desk.startup_home(), target)
            self.assertEqual(desk.load(target / 'settings.json')['progress_notice'], '5分钟')

        with patch.object(tk.Tk, 'mainloop', inspect):
            desk.gui()

    def test_owned_worker_auto_stop_resume_and_exclusion(self):
        import tkinter as tk
        from tkinter import ttk
        import time

        locks = []
        starts = []
        def start(*args, **kwargs):
            folder = desk.home
            starts.append(folder)
            handle = desk.lock_open(folder)
            self.assertIsNotNone(handle)
            locks.append(handle)
            (folder/'status.txt').write_text('PID 23 · 运行中', encoding='utf8')
            def poll():
                if (folder/'stop').exists():
                    if not handle.closed:
                        desk.lock_close(handle)
                    return 0
            return Mock(pid=23, poll=poll)

        def walk(w):
            for child in w.winfo_children():
                yield child
                yield from walk(child)

        def inspect(root):
            buttons = {w['text']: w for w in walk(root) if isinstance(w, ttk.Button)}
            clean, move = buttons['清理主库'], buttons['迁移数据']
            def until(predicate):
                deadline = time.monotonic()+3
                while not predicate() and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.01)
                self.assertTrue(predicate())
            buttons['保存设置'].invoke()
            buttons['启动'].invoke()
            self.assertEqual(starts, [self.source])
            with patch('scheduler.status', return_value=dict(running=1, limit=3, queued=0)):
                until(lambda: any('正在执行任务' in str(w['text']) for w in walk(root) if isinstance(w, ttk.Label)))
                self.assertTrue(all(b.instate(['disabled']) for b in (clean, move)))
            until(lambda: clean.instate(['!disabled']))
            clean.invoke()  # cancel
            self.assertFalse((self.source/'stop').exists())
            cleanup.assert_not_called()
            error.side_effect = lambda *args, **kwargs: errors_at_start.append(len(starts))
            clean.invoke()  # failed validation
            self.assertTrue(all(b.instate(['disabled']) for b in (clean, move)))
            until(lambda: len(starts)==2)
            self.assertEqual(errors_at_start, [2])
            self.assertIn('附件缺失', error.call_args.args[1])
            self.assertFalse((self.source/'stop').exists())
            until(lambda: clean.instate(['!disabled']))
            clean.invoke()
            until(lambda: len(starts)==3)
            self.assertEqual(checks, [(self.source, False)]*2)
            picker.assert_not_called()
            until(lambda: move.instate(['!disabled']))
            move.invoke()
            until(lambda: len(starts)==4)
            self.assertEqual(starts, [self.source]*3+[self.target])
            error.assert_called_once()
            rows = desk.audit.export_logs(self.target, {})
            events = [row['outcome'] for row in rows if row['stage'] == '数据存储']
            for action in ('清理主库', '迁移数据'):
                for stage in ('请求操作', '请求停止后台', '后台已停止', '请求恢复后台', '已启动后台进程'):
                    self.assertIn(action+' · '+stage, events)
            self.assertIn('清理主库 · 取消确认', events)
            self.assertIn('迁移数据 · 迁移完成', events)

        errors_at_start = []
        checks = []
        def check(folder):
            with desk.lock() as free:
                checks.append((folder, free))
            if len(checks)==1:
                raise ValueError('附件缺失或校验失败')

        with (patch.object(tk.Tk, 'mainloop', inspect),
              patch.object(desk, 'autostart_info', return_value=('missing', '')),
              patch.object(desk, 'set_autostart'),
              patch.object(desk.subprocess, 'Popen', side_effect=start),
              patch.object(desk.storage, 'cleanup_in_place', side_effect=check) as cleanup,
              patch('tkinter.messagebox.askyesno', side_effect=[False, True, True, True]),
              patch('tkinter.messagebox.showerror') as error,
              patch('tkinter.filedialog.askdirectory', return_value=str(self.target)) as picker):
            try:
                desk.gui()
            finally:
                for handle in locks:
                    if not handle.closed:
                        desk.lock_close(handle)