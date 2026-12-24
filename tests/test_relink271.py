import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import audit
import desk
import post
from test_post import C


class Relink(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(desk, 'safety_notice', side_effect=lambda root, proceed, leave: proceed()))
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.profile = self.base / 'profile'
        self.target = self.base / 'existing'
        self.target.mkdir()
        self.enterContext(patch.dict(os.environ, CODEPOST_PROFILE_DIR=str(self.profile)))
        self.enterContext(patch.object(audit, 'ROOT', self.base / 'app'))
        desk.save(self.target / 'settings.json', C)
        with closing(post.open_db(self.target / 'queue.db')):
            pass

    def test_missing_pointer_requires_explicit_choice_without_import(self):
        old = audit.ROOT / 'data'
        old.mkdir(parents=True)
        with closing(post.open_db(old / 'queue.db')):
            pass
        evidence = (old / 'queue.db').read_bytes()
        with self.assertRaisesRegex(ValueError, '选择现有数据目录'):
            desk.startup_home()
        self.assertFalse(desk.profile_path().exists())
        self.assertFalse((self.profile / 'data').exists())
        self.assertEqual((old / 'queue.db').read_bytes(), evidence)

    def test_relink_uses_target_settings_without_copy_or_overwrite(self):
        (self.target / 'settings.json').write_text(json.dumps(dict(C, data_dir='/stale/pointer')))
        original = {p.name: p.read_bytes() for p in self.target.iterdir() if p.is_file()}
        self.assertEqual(desk.relink_data(self.target), self.target)
        self.assertEqual(desk.load(desk.profile_path())['data_dir'], str(self.target))
        self.assertEqual(desk.load(desk.profile_path())['account'], C['account'])
        for name, data in original.items():
            self.assertEqual((self.target / name).read_bytes(), data)
        self.assertEqual(desk.startup_home(), self.target)

    def test_relink_rejects_non_codepost_and_missing_database(self):
        queue = self.target / 'queue.db'
        queue.unlink()
        with self.assertRaisesRegex(ValueError, 'CodePost'):
            desk.relink_data(self.target)
        self.assertFalse(queue.exists())
        with closing(sqlite3.connect(queue)) as db, db:
            db.execute('CREATE TABLE jobs(unrelated)')
        before = queue.read_bytes()
        with self.assertRaisesRegex(ValueError, 'CodePost'):
            desk.relink_data(self.target)
        self.assertEqual(queue.read_bytes(), before)
        self.assertFalse(desk.profile_path().exists())

    def test_relink_checks_attachment_manifest_before_publishing(self):
        with closing(sqlite3.connect(self.target / 'queue.db')) as db, db:
            db.execute("INSERT INTO attachments(job,direction,position,filename,size,sha256,stored) VALUES(1,'in',1,'a',3,?,'a')", ('0' * 64,))
        with self.assertRaisesRegex(ValueError, '附件'):
            desk.relink_data(self.target)
        self.assertFalse(desk.profile_path().exists())

    def test_relink_occupied_target_keeps_profile(self):
        handle = desk.lock_open(self.target)
        try:
            with self.assertRaisesRegex(ValueError, '占用'):
                desk.relink_data(self.target)
        finally:
            desk.lock_close(handle)
        self.assertFalse(desk.profile_path().exists())

    def test_relink_missing_or_invalid_settings_keeps_database(self):
        config = self.target / 'settings.json'
        config.unlink()
        before = (self.target / 'queue.db').read_bytes()
        for payload in (None, '{}', '[]', '{invalid'):
            if payload is not None:
                config.write_text(payload)
            with self.subTest(payload=payload), self.assertRaises((ValueError, OSError)):
                desk.relink_data(self.target)
            self.assertFalse(desk.profile_path().exists())
            self.assertEqual((self.target / 'queue.db').read_bytes(), before)

    def test_relink_rejects_links_without_publishing(self):
        alias = self.base / 'alias'
        try:
            alias.symlink_to(self.target, target_is_directory=True)
        except OSError:
            self.skipTest('requires symlink permission')
        with self.assertRaises(ValueError):
            desk.relink_data(alias)
        for name in ('settings.json', 'worker.lock', 'queue.db'):
            original = self.target / name
            original.unlink(missing_ok=True)
            original.symlink_to(self.base / ('missing-' + name))
            with self.subTest(name=name), self.assertRaises((ValueError, OSError)):
                desk.relink_data(self.target)
            self.assertFalse((self.base / ('missing-' + name)).exists())
            original.unlink()
            if name == 'settings.json':
                desk.save(original, C)
        self.assertFalse(desk.profile_path().exists())

    def test_relink_preserves_bad_profile_and_temporary_file_evidence(self):
        self.profile.mkdir()
        desk.profile_path().write_bytes(b'{broken evidence')
        (self.profile / 'settings.new').write_bytes(b'temporary evidence')
        desk.relink_data(self.target)
        self.assertEqual((self.profile / 'settings.new').read_bytes(), b'temporary evidence')
        backups = list(self.profile.glob('settings.relink-*.bak'))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), b'{broken evidence')

    def test_migration_notice_names_exact_source_and_retained_profile(self):
        source = self.profile / 'data'
        text = desk.migration_notice(source, self.target)
        self.assertIn(str(source), text)
        self.assertIn(str(self.profile), text)
        self.assertIn('settings.json', text)
        self.assertIn('desktop.lock', text)
        self.assertIn('可以删除', text)
        overlap = desk.migration_notice(self.profile, self.target)
        self.assertIn('不能整目录删除', overlap)
        self.assertNotIn('可以删除', overlap)

    @unittest.skipUnless(os.getenv('CODEPOST_GUI_TEST'), 'requires Tk')
    def test_startup_dialog_cancel_and_relink_real_tk(self):
        import tkinter as tk
        from tkinter import ttk
        root = tk.Tk()
        self.addCleanup(root.destroy)
        def choose():
            dialog = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
            buttons = {w.cget('text'): w for w in dialog.winfo_children() if isinstance(w, ttk.Button)}
            self.assertIn('选择现有数据目录', buttons)
            buttons['选择现有数据目录'].invoke()
            root.after(50, dialog.destroy)  # a cancelled picker leaves the chooser open
        root.after(50, choose)
        with patch('tkinter.filedialog.askdirectory', return_value=''):
            self.assertIsNone(desk.startup_dialog(root))
        self.assertFalse(desk.profile_path().exists())
        root.after(50, choose)
        with patch('tkinter.filedialog.askdirectory', return_value=str(self.target)):
            self.assertEqual(desk.startup_dialog(root), self.target)
        self.assertEqual(desk.startup_home(), self.target)

    @unittest.skipUnless(os.getenv('CODEPOST_GUI_TEST'), 'requires Tk')
    def test_startup_dialog_visible_with_hidden_root(self):
        import tkinter as tk
        from tkinter import ttk
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        def choose():
            dialog = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
            self.assertTrue(dialog.winfo_viewable())
            self.assertEqual(dialog.transient(), '')
            buttons = {w.cget('text'): w for w in dialog.winfo_children() if isinstance(w, ttk.Button)}
            self.assertIn('首次使用：新建数据', buttons)
            labels = '\n'.join(str(w.cget('text')) for w in dialog.winfo_children() if 'text' in w.keys())
            self.assertIn('欢迎使用 CodePost 飞笺', labels)
            self.assertIn('第一次使用', labels)
            self.assertNotIn('不可用', labels)
            buttons['取消启动'].invoke()
        root.after(100, choose)
        self.assertIsNone(desk.startup_dialog(root))
        self.assertFalse(desk.profile_path().exists())

    def test_relink_pending_cleanup_requires_recovery_without_changes(self):
        meta = self.target / '.codepost'
        meta.mkdir()
        import storage
        storage._record(meta, '20261224-010203-000000', 'swapping')
        before = (meta / 'state.json').read_bytes()
        with self.assertRaisesRegex(ValueError, '清理'):
            desk.relink_data(self.target)
        self.assertEqual((meta / 'state.json').read_bytes(), before)
        self.assertFalse(desk.profile_path().exists())

    def test_deleted_source_and_desktop_lock_restart(self):
        source = self.target
        active = self.base / 'migrated'
        active.mkdir()
        desk.save_profile(dict(C, data_dir=str(source)))
        desk.move_data(source, active)
        shutil.rmtree(source)
        handle = desk.lock_open(self.profile, 'desktop.lock')
        self.assertIsNotNone(handle)
        desk.lock_close(handle)
        (self.profile / 'desktop.lock').unlink()
        self.assertEqual(desk.startup_home(), active)
        recreated = desk.lock_open(self.profile, 'desktop.lock')
        try:
            self.assertIsNotNone(recreated)
            self.assertIsNone(desk.lock_open(self.profile, 'desktop.lock'))
        finally:
            desk.lock_close(recreated)
        self.assertFalse(source.exists())

    def test_configured_invalid_database_never_initializes(self):
        desk.save_profile(dict(C, data_dir=str(self.target)))
        queue = self.target / 'queue.db'
        queue.write_bytes(b'invalid evidence')
        with self.assertRaises((ValueError, sqlite3.Error)):
            desk.startup_home()
        self.assertEqual(queue.read_bytes(), b'invalid evidence')

    def test_normal_startup_keeps_existing_missing_attachment_behavior(self):
        desk.save_profile(dict(C, data_dir=str(self.target)))
        with closing(sqlite3.connect(self.target / 'queue.db')) as db, db:
            db.execute("INSERT INTO attachments(job,direction,position,filename,size,sha256,stored) VALUES(1,'in',1,'a',3,?,'a')", ('0' * 64,))
        # Existing histories may legitimately show missing attachments. Only
        # an explicit recovery publication requires the full manifest check.
        self.assertEqual(desk.startup_home(), self.target)
        with self.assertRaisesRegex(ValueError, '附件'):
            desk.relink_data(self.target)

    def test_configured_symlink_directory_requires_recovery(self):
        alias = self.base / 'alias'
        try:
            alias.symlink_to(self.target, target_is_directory=True)
        except OSError:
            self.skipTest('requires symlink permission')
        self.profile.mkdir()
        desk.profile_path().write_text(json.dumps(dict(C, data_dir=str(alias))))
        with self.assertRaises(ValueError):
            desk.startup_home()
        with self.assertRaises(ValueError):
            desk.move_data(self.target, alias, upgrade=True)

    @unittest.skipUnless(os.getenv('CODEPOST_GUI_TEST'), 'requires Tk')
    def test_gui_bootstrap_relinks_then_loads_existing_settings(self):
        import tkinter as tk
        from tkinter import ttk
        from unittest.mock import Mock
        real_dialog = desk.startup_dialog
        def dialog(root):
            def choose():
                win = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
                next(w for w in win.winfo_children() if isinstance(w, ttk.Button) and
                     w.cget('text') == '选择现有数据目录').invoke()
            root.after(30, choose)
            return real_dialog(root)
        def inspect(root):
            self.assertEqual(desk.home, self.target)
            self.assertEqual(desk.load(desk.profile_path())['account'], C['account'])
        with (patch.object(desk, 'home', desk._initial_home),
              patch.object(desk, 'startup_dialog', side_effect=dialog),
              patch.object(tk.Tk, 'mainloop', inspect),
              patch('tray.Tray', return_value=Mock(secondary=False, events=[])),
              patch.object(desk, 'credential', return_value=''),
              patch('tkinter.filedialog.askdirectory', return_value=str(self.target)),
              patch('tkinter.messagebox.showerror') as error):
            desk.gui()
            error.assert_not_called()
        handle = desk.lock_open(self.profile, 'desktop.lock')
        self.assertIsNotNone(handle)
        desk.lock_close(handle)

    @unittest.skipUnless(os.getenv('CODEPOST_GUI_TEST'), 'requires Tk')
    def test_startup_dialog_invalid_selection_then_cancel_keeps_evidence(self):
        import tkinter as tk
        from tkinter import ttk
        root = tk.Tk()
        self.addCleanup(root.destroy)
        self.profile.mkdir()
        desk.profile_path().write_bytes(b'{broken evidence')
        (self.target / 'settings.json').unlink()
        def choose():
            win = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
            buttons = {w.cget('text'): w for w in win.winfo_children() if isinstance(w, ttk.Button)}
            self.assertNotIn('首次使用：新建数据', buttons)
            buttons['选择现有数据目录'].invoke()
            buttons['取消启动'].invoke()
        root.after(30, choose)
        with (patch('tkinter.filedialog.askdirectory', return_value=str(self.target)),
              patch('tkinter.messagebox.showerror') as error):
            self.assertIsNone(desk.startup_dialog(root))
            error.assert_called_once()
        self.assertEqual(desk.profile_path().read_bytes(), b'{broken evidence')
        self.assertFalse((self.profile / 'data').exists())

    @unittest.skipUnless(os.getenv('CODEPOST_GUI_TEST'), 'requires Tk')
    def test_startup_dialog_explicit_new_real_tk(self):
        import tkinter as tk
        from tkinter import ttk
        root = tk.Tk()
        self.addCleanup(root.destroy)
        def choose():
            win = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
            next(w for w in win.winfo_children() if isinstance(w, ttk.Button) and
                 w.cget('text') == '首次使用：新建数据').invoke()
        root.after(30, choose)
        self.assertEqual(desk.startup_dialog(root), self.profile / 'data')
        self.assertEqual(desk.startup_home(), self.profile / 'data')

    def test_explicit_new_setup_does_not_import_legacy(self):
        old = audit.ROOT / 'data'
        old.mkdir(parents=True)
        (old / 'queue.db').write_bytes(b'evidence')
        active = desk.startup_home(setup='new')
        self.assertTrue((active / 'queue.db').is_file())
        self.assertEqual(desk.startup_home(), active)
        self.assertEqual((old / 'queue.db').read_bytes(), b'evidence')
