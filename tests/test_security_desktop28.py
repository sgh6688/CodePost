import os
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


@unittest.skipUnless(os.getenv('CODEPOST_GUI_TEST'), 'requires graphical desktop')
class ReadingNotice(unittest.TestCase):
    def test_real_ten_seconds_and_every_dismiss_path(self):
        import tkinter as tk
        root = tk.Tk()
        self.addCleanup(root.destroy)
        continued, exited = Mock(), Mock()
        self.assertTrue(hasattr(desk, 'safety_notice'), 'mandatory startup notice is missing')
        win = desk.safety_notice(root, continued, exited)
        root.update()
        shown = time.monotonic()
        self.assertTrue(win.winfo_viewable())
        text = next(w for w in walk(win) if isinstance(w, tk.Text))
        for phrase in ('国家秘密、工作秘密、商业秘密', '实际资金操作', '私钥、访问令牌', '安全提示与关键词检查不能替代保密审查'):
            self.assertIn(phrase, text.get('1.0', 'end'))
        rendered = text.get('1.0', 'end')
        self.assertIn('•   ', rendered)
        self.assertNotIn('\n- ', rendered)
        buttons = [w for w in walk(win) if w.winfo_class() == 'TButton']
        self.assertTrue(all(w.instate(['disabled']) for w in buttons))
        self.assertIn('10', buttons[0].cget('text'))
        # Rapid event-loop passes must not consume countdown seconds.
        for _ in range(30): root.update()
        for button in buttons: button.invoke()
        root.tk.call(win.protocol('WM_DELETE_WINDOW'))
        win.event_generate('<Escape>')
        self.assertTrue(win.winfo_exists())
        continued.assert_not_called(); exited.assert_not_called()
        while time.monotonic() - shown < 9.8:
            root.update(); time.sleep(.02)
        self.assertTrue(all(w.instate(['disabled']) for w in buttons))
        while buttons[0].instate(['disabled']) and time.monotonic() - shown < 12:
            root.update(); time.sleep(.01)
        elapsed = time.monotonic() - shown
        self.assertGreaterEqual(elapsed, 10)
        self.assertLess(elapsed, 11)
        buttons[0].invoke()
        continued.assert_called_once(); exited.assert_not_called()
        self.assertFalse(win.winfo_exists())

@unittest.skipUnless(os.getenv('CODEPOST_GUI_TEST'), 'requires graphical desktop')
class StartupIntegration(unittest.TestCase):
    def run_gui(self, inspect, *, auto=False, tray_available=True):
        import tkinter as tk
        import sys
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'data'
            folder.mkdir()
            settings = dict(C, login='', encrypt_reply='否', cross_mail='否', workspace=str(Path(tmp) / 'work'))
            settings.pop('api_port')
            desk.save(folder / 'settings.json', settings)
            tray = Mock(events=[], available=tray_available, secondary=False)
            child = Mock(pid=12345)
            child.poll.return_value = None
            with patch.dict(os.environ, {'CODEPOST_PROFILE_DIR': str(Path(tmp) / 'profile')}), \
                 patch.object(desk, 'home', folder), patch('tray.Tray', return_value=tray), \
                 patch.object(desk, 'credential', return_value='saved'), \
                 patch.object(desk.subprocess, 'Popen', return_value=child) as popen, \
                 patch.object(desk, 'safety_notice', return_value=Mock()) as notice, \
                 patch.object(sys, 'argv', ['CodePost.pyw'] + (['--autostart'] if auto else [])), \
                 patch.object(tk.Tk, 'mainloop', lambda root: inspect(root, notice, popen, folder, tray)):
                desk.gui()

    def test_manual_start_requires_ack_and_exit_cannot_bypass(self):
        def inspect(root, notice, popen, folder, tray):
            notice.assert_called_once()
            root.update()
            start = next(w for w in walk(root) if w.winfo_class() == 'TButton' and w.cget('text') == '启动')
            privacy = next(w for w in walk(root) if w.winfo_class() == 'TButton' and w.cget('text') == '隐私模式')
            privacy.invoke(); root.update()
            self.assertTrue(start.winfo_ismapped(), 'privacy shortcut must not hide the mandatory reading notice')
            start.invoke()
            popen.assert_not_called()
            root.tk.call(root.protocol('WM_DELETE_WINDOW'))
            self.assertFalse((folder / 'stop').exists())
            self.assertNotEqual(root.state(), 'withdrawn')
            notice.call_args.args[1]()
            start.invoke()
            self.assertTrue(popen.called, desk.log_text(folder, 'system'))
            popen.assert_called_once()
        self.run_gui(inspect)

    def test_autostart_runs_then_first_manual_show_notices_once_without_stopping(self):
        def inspect(root, notice, popen, folder, tray):
            notice.assert_not_called()
            deadline = time.monotonic() + 1
            while not popen.called and time.monotonic() < deadline:
                root.update(); time.sleep(.01)
            self.assertTrue(popen.called, desk.log_text(folder, 'system'))
            popen.assert_called_once()
            self.assertEqual(root.state(), 'withdrawn')
            tray.events.append('show')
            deadline = time.monotonic() + 1
            while not notice.called and time.monotonic() < deadline:
                root.update(); time.sleep(.01)
            notice.assert_called_once()
            self.assertFalse((folder / 'stop').exists())
            tray.events.append('show')
            for _ in range(20): root.update(); time.sleep(.01)
            notice.assert_called_once(); popen.assert_called_once()
            self.assertFalse((folder / 'stop').exists())
        self.run_gui(inspect, auto=True)

    def test_autostart_without_tray_does_not_show_blocking_notice_at_login(self):
        def inspect(root, notice, popen, folder, tray):
            notice.assert_not_called()
            deadline = time.monotonic() + 1
            while not popen.called and time.monotonic() < deadline:
                root.update(); time.sleep(.01)
            self.assertTrue(popen.called)
            self.assertNotEqual(root.state(), 'withdrawn')
            self.assertFalse((folder / 'stop').exists())
            privacy = next(w for w in walk(root) if w.winfo_class() == 'TButton' and w.cget('text') == '隐私模式')
            privacy.invoke(); root.update()
            notice.assert_called_once()
            self.assertFalse((folder / 'stop').exists())
        self.run_gui(inspect, auto=True, tray_available=False)

    def test_desktop_retry_rejects_blocked_business_result(self):
        import sqlite3
        import post
        from contextlib import closing
        from test_post import mail
        def inspect(root, notice, popen, folder, tray):
            notice.call_args.args[1]()
            with closing(post.open_db(folder / 'queue.db')) as db, db:
                post.enqueue(db, mail('blocked-retry'), desk.load(folder / 'settings.json'))
                db.execute("UPDATE jobs SET state='已有答复', result='原始业务结果', delivery='投递失败'")
                db.execute("INSERT INTO outbound_blocks VALUES(1,'body',0,'秘密','keyword')")
            root.focus_force(); root.update()
            with patch('tkinter.simpledialog.askinteger', return_value=1), \
                 patch('tkinter.messagebox.showerror') as error:
                root.event_generate('<Control-Shift-R>'); root.update()
            error.assert_called_once()
            self.assertIn('外发安全拦截', error.call_args.args[1])
            with closing(sqlite3.connect(folder / 'queue.db')) as db:
                self.assertEqual(db.execute('SELECT delivery, state, result FROM jobs').fetchone(),
                                 ('投递失败', '已有答复', '原始业务结果'))
        self.run_gui(inspect)

    def test_fixed_outbound_policy_is_readonly_even_when_other_security_fields_are_editable(self):
        import tkinter as tk
        import outbound
        def inspect(root, notice, popen, folder, tray):
            notice.call_args.args[1]()
            button = next(w for w in walk(root) if w.winfo_class() == 'TButton' and w.cget('text') == '安全中心')
            for readonly in (False, True):
                held = desk.lock_open(folder) if readonly else None
                try:
                    button.invoke(); root.update()
                    win = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
                    policy = next((w for w in walk(win) if isinstance(w, tk.Text) and getattr(w, 'policy_view', None) == 'outbound'), None)
                    self.assertIsNotNone(policy, 'fixed outbound policy must be visible in safety center')
                    self.assertEqual(policy.get('1.0', 'end-1c'), outbound.POLICY_TEXT)
                    self.assertEqual(str(policy.cget('state')), 'disabled')
                    before = policy.get('1.0', 'end-1c'); policy.insert('end', 'bypass')
                    self.assertEqual(policy.get('1.0', 'end-1c'), before)
                    for word in outbound.WORDS: self.assertIn(word, before)
                    self.assertFalse(any(w.winfo_class() == 'TCheckbutton' for w in walk(policy.master)))
                    win.destroy()
                finally:
                    if held: desk.lock_close(held)
        self.run_gui(inspect)
