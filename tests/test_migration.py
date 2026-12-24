import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import audit
import desk
from test_post import C


class Migration(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(desk, 'safety_notice', side_effect=lambda root, proceed, leave: proceed()))
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.program = self.base / 'app'
        self.profile = self.base / 'profile'
        self.old = self.program / 'data'
        self.old.mkdir(parents=True)
        self.enterContext(patch.object(audit, 'ROOT', self.program))
        self.enterContext(patch.dict(os.environ, CODEPOST_PROFILE_DIR=str(self.profile)))
        desk.save(self.old / 'settings.json', C)
        with closing(sqlite3.connect(self.old / 'queue.db')) as db, db:
            db.execute('CREATE TABLE legacy(id)')
            db.execute('INSERT INTO legacy VALUES(42)')

    def test_cleanup_rechecks_worker_lock_and_selected_directory(self):
        current = desk.startup_home(setup='import')
        db = current / 'queue.db'
        original = db.read_bytes()
        handle = desk.lock_open(current)
        try:
            with self.assertRaisesRegex(ValueError, '占用'):
                desk.cleanup_data(current)
        finally:
            desk.lock_close(handle)
        target = self.base / 'other'
        target.mkdir()
        desk.move_data(current, target)
        with self.assertRaisesRegex(ValueError, '已变更'):
            desk.cleanup_data(current)
        self.assertFalse((current/'.codepost').exists())
        self.assertEqual(db.read_bytes(), original)

    def test_trim_copy(self):
        import post
        from test_post import mail
        current = desk.startup_home(setup='import')
        with closing(post.open_db(current/'queue.db')) as db, db:
            post.enqueue(db, mail(), C)
            post.step(db, C, lambda: 'sid', lambda *_: 'ok', lambda _: None)
            db.execute("UPDATE archive SET answer=? WHERE job=1", ('a'*700000,))
            rid = db.execute('SELECT rid FROM jobs').fetchone()[0]
            post.enqueue(db, mail('2', text='继续', parent=rid), C)
            db.execute("INSERT INTO cursor VALUES('box',77)")
        with patch.object(audit,'DB_LIMIT', 550000):
            self.assertTrue(audit.capacity(current))
            desk.cleanup_data(current)
            self.assertFalse(audit.capacity(current))
        self.assertEqual(desk.startup_home(setup='import'), current)
        before, = (current/'.codepost/generations').glob('*/before.db')
        with closing(sqlite3.connect(before)) as db:
            self.assertEqual(db.execute('select length(answer) from archive where job=1').fetchone()[0],700000)
        with closing(post.open_db(current/'queue.db')) as db:
            self.assertEqual(db.execute('select uid from cursor').fetchone()[0],77)
            self.assertEqual(db.execute('select email_text from intake where job=1').fetchone()[0],'[正文已清理]')
            self.assertEqual(db.execute('select question from jobs where rowid=2').fetchone()[0],'继续')
            post.enqueue(db, mail(), C)
            self.assertEqual(db.execute('select count(*) from jobs').fetchone()[0],2)
            seen=[]
            post.step(db,C,self.fail,lambda sid,q: seen.append(sid) or 'answer',lambda _:None)
            self.assertEqual(seen,['sid'])

    def test_no_switch_when_trim_insufficient(self):
        current = desk.startup_home(setup='import')
        original = (current/'queue.db').read_bytes()
        with patch.object(audit, 'DB_LIMIT', 1), self.assertRaises(ValueError):
            desk.cleanup_data(current)
        self.assertEqual(desk.startup_home(setup='import'), current)
        self.assertEqual((current/'queue.db').read_bytes(), original)

    def test_missing_reply_attachment_keeps_evidence(self):
        import post
        from test_post import mail
        current=desk.startup_home(setup='import')
        with closing(post.open_db(current/'queue.db')) as db, db:
            for i in (1,2):
                post.enqueue(db,mail(str(i)),C)
                post.step(db,C,lambda:'session',lambda *_:'answer',lambda _:None)
            db.execute('UPDATE archive SET answer=zeroblob(300000) WHERE job=1')
            db.execute("INSERT INTO attachment_issues VALUES(2,1,'origin','missing')")
        desk.cleanup_data(current)
        with closing(sqlite3.connect(current/'queue.db')) as db:
            self.assertEqual(db.execute('SELECT answer FROM archive WHERE job=2').fetchone()[0],'answer')

    def test_schema_upgrade_before_switch_and_real_history(self):
        import post
        from test_post import mail
        with closing(post.open_db(self.old/'queue.db')) as db, db:
            post.enqueue(db,mail(),C)
            db.execute('INSERT INTO cursor VALUES(?,?)',('inbox',42))
            db.execute('DROP TABLE claims')
            db.execute('DROP TABLE exceptions')
            db.execute('ALTER TABLE intake DROP COLUMN email_text')
        current = desk.startup_home(setup='import')
        with closing(sqlite3.connect(current/'queue.db')) as db:
            self.assertTrue(db.execute("SELECT 1 FROM sqlite_master WHERE name='claims'").fetchone())
            self.assertIn('email_text', [r[1] for r in db.execute('PRAGMA table_info(intake)')])
            self.assertEqual(db.execute('SELECT uid FROM cursor').fetchone()[0],42)
        with closing(post.open_db(current/'queue.db')) as db:
            post.enqueue(db,mail(),C)
            self.assertEqual(db.execute('SELECT count(*) FROM jobs').fetchone()[0],1)
        with closing(sqlite3.connect(self.old/'queue.db')) as db:
            self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name='claims'").fetchone())

    def test_auto_upgrade_preserves_old_schema_and_files(self):
        blob = self.old / 'attachments' / 'nested' / 'file'
        blob.parent.mkdir(parents=True)
        blob.write_bytes(b'x' * 3000000)
        audit.append_log(self.old, 'old log')
        with patch.object(Path, 'read_bytes', side_effect=AssertionError('whole file')):
            active = desk.startup_home(setup='import')
        self.assertEqual(active, self.profile / 'data')
        with closing(sqlite3.connect(active / 'queue.db')) as db:
            self.assertEqual(db.execute('select * from legacy').fetchall(), [(42,)])
        self.assertEqual((active / blob.relative_to(self.old)).read_bytes(), blob.read_bytes())
        self.assertEqual(audit.log_path(active).read_text(), 'old log')
        self.assertNotIn('data_dir', desk.load(self.old / 'settings.json'))
        self.assertEqual(desk.load(desk.profile_path())['data_dir'], str(active))
        blob.write_bytes(b'changed')
        self.assertEqual(desk.startup_home(setup='import'), active)
        self.assertEqual((active / blob.relative_to(self.old)).stat().st_size, 3000000)

    def test_workspace_is_not_data_storage(self):
        import post
        active = desk.startup_home(setup='import')
        for directory in (active,active/'files',active.parent):
            with self.assertRaises(ValueError):
                post.validate(dict(C,workspace=str(directory),data_dir=str(active)))

    def test_move_only_switches_profile_after_verified_copy(self):
        current = desk.startup_home(setup='import')
        dest = self.base / 'new'
        dest.mkdir()
        with patch.object(desk, 'save_profile', side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                desk.move_data(current, dest)
        self.assertEqual(desk.startup_home(setup='import'), current)
        self.assertFalse(any(dest.iterdir()))
        self.assertEqual(desk.move_data(current, dest), dest)
        self.assertEqual(desk.startup_home(setup='import'), dest)
        self.assertEqual(desk.load(dest / 'settings.json')['data_dir'], str(dest))
        self.assertEqual(desk.load(current / 'settings.json')['data_dir'], str(current))
        with self.assertRaises(ValueError):
            desk.move_data(current, self.base)

    def test_missing_selected_data_never_replays_old_queue(self):
        active = desk.startup_home(setup='import')
        active.rename(self.base / 'offline')
        with self.assertRaises(ValueError):
            desk.startup_home(setup='import')
        self.assertFalse(active.exists())
        active.mkdir()
        with self.assertRaises(ValueError):
            desk.startup_home(setup='import')
        self.assertFalse((active / 'queue.db').exists())

    def test_reject_bad_target_before_copy(self):
        current = desk.startup_home(setup='import')
        for path in [self.program / 'x', current / 'nested', self.base / 'absent',
                     Path('relative'), Path(r'\\server\share')]:
            if path.name in ('x', 'nested'):
                path.mkdir()
            with self.subTest(path=path), self.assertRaises(ValueError):
                desk.move_data(current, path)
        with patch('storage.tempfile.NamedTemporaryFile', side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                desk.startup_home(setup='import')

    def test_no_config_upgrade_once(self):
        (self.old / 'settings.json').unlink()
        self.assertEqual(desk.startup_home(setup='import'), desk.startup_home(setup='import'))

    def test_fresh_install_pins_profile_even_before_account_setup(self):
        import shutil
        shutil.rmtree(self.old)
        active = desk.startup_home(setup='import')
        self.assertTrue((active / 'queue.db').exists())
        self.assertFalse(self.old.exists())
        self.assertEqual(json.loads(desk.profile_path().read_text())['data_dir'], str(active))
        dest = self.base / 'custom'
        dest.mkdir()
        desk.move_data(active, dest)
        self.assertEqual(desk.startup_home(setup='import'), dest)

    def test_corruption_or_busy_worker_never_publishes_target(self):
        handle = desk.lock_open(self.old)
        try:
            with self.assertRaises(ValueError):
                desk.startup_home(setup='import')
        finally:
            desk.lock_close(handle)
        (self.old / 'queue.db').write_bytes(b'not sqlite')
        with self.assertRaises(sqlite3.DatabaseError):
            desk.startup_home(setup='import')
        self.assertFalse(desk.profile_path().exists())
        self.assertFalse(any((self.profile / 'data').iterdir()))

    @unittest.skipUnless(os.getenv('CODEPOST_GUI_TEST'), 'requires Tk')
    def test_picker_confirms_before_switching_and_retargets_save(self):
        import tkinter as tk
        from unittest.mock import Mock
        current = desk.startup_home(setup='import')
        dest = self.base / 'custom'
        dest.mkdir()
        def walk(w):
            yield w
            for child in w.winfo_children():
                yield from walk(child)
        def inspect(root):
            labels = {str(x.cget('text')): x for x in walk(root) if 'text' in x.keys()}
            self.assertIn('迁移数据', labels)
            labels['迁移数据'].invoke()
            self.assertEqual(desk.home, current)
            labels['迁移数据'].invoke()
            self.assertEqual(desk.home, dest)
            self.assertEqual(desk.startup_home(setup='import'), dest)
            self.assertFalse((dest / 'console').exists())
            labels['保存设置'].invoke()
            self.assertEqual(desk.load(dest / 'settings.json')['data_dir'], str(dest))
            self.assertEqual(desk.load(current / 'settings.json')['data_dir'], str(current))
        with patch.object(desk, 'home', current), patch('tray.Tray', return_value=Mock(secondary=False, events=[])), \
             patch.object(tk.Tk, 'mainloop', inspect), patch.object(desk, 'credential', return_value=''), \
             patch('tkinter.filedialog.askdirectory', return_value=str(dest)), \
             patch('tkinter.messagebox.askyesno', side_effect=[False, True]), \
             patch('tkinter.messagebox.showinfo') as info, \
             patch('tkinter.messagebox.showwarning') as warning, patch('tkinter.messagebox.showerror') as error:
            desk.gui()
            self.assertIn(str(current), info.call_args.args[1])
            self.assertIn('desktop.lock', info.call_args.args[1])
            warning.assert_not_called()
            error.assert_not_called()

    @unittest.skipUnless(os.getenv('CODEPOST_GUI_TEST'), 'requires Tk')
    def test_trim_button_cancel_then_confirm(self):
        import tkinter as tk
        from tkinter import ttk
        from unittest.mock import Mock
        from test_post import mail
        import post
        current = desk.startup_home(setup='import')
        original = desk.profile_path().read_bytes()
        with closing(post.open_db(current/'queue.db')) as db, db:
            post.enqueue(db, mail(), C)
            post.step(db,C,lambda:'sid',lambda *_:'ok',lambda _:None)
            db.execute("UPDATE archive SET answer=zeroblob(300000) WHERE job=1")
        def walk(w):
            yield w
            for child in w.winfo_children():
                yield from walk(child)
        def inspect(root):
            tabs=next(w for w in walk(root) if isinstance(w,ttk.Notebook))
            tabs.select(next(t for t in tabs.tabs() if tabs.tab(t,'text')=='数据存储'))
            root.update_idletasks()
            button=next(w for w in walk(root) if isinstance(w,ttk.Button) and w.cget('text')=='清理主库')
            self.assertTrue(button.winfo_ismapped())
            page = root.nametowidget(tabs.select())
            entry = next(w for w in walk(page) if isinstance(w, ttk.Entry))
            self.assertTrue(entry.instate(['readonly']))
            button.invoke()
            self.assertFalse((current/'.codepost').exists())
            button.invoke()
            picker.assert_not_called()
            self.assertEqual(entry.get(), str(current))
            self.assertEqual(desk.profile_path().read_bytes(), original)
            self.assertEqual(desk.startup_home(setup='import'), current)
            before, = (current/'.codepost/generations').glob('*/before.db')
            self.assertLess((current/'queue.db').stat().st_size, before.stat().st_size)
        with (patch.object(desk,'home',current),patch('tray.Tray',return_value=Mock(secondary=False,events=[])),
              patch.object(tk.Tk,'mainloop',inspect),patch.object(desk,'credential',return_value=''),
              patch('tkinter.filedialog.askdirectory',return_value='') as picker,
              patch('tkinter.messagebox.askyesno',side_effect=[False,True]),
              patch('tkinter.messagebox.showerror') as error):
            desk.gui()
            error.assert_not_called()

    def test_settings_reject_invalid_directory_without_overwriting_profile(self):
        active = desk.startup_home(setup='import')
        with self.assertRaises(ValueError):
            desk.save_profile(dict(C, data_dir=str(self.program)))
        self.assertEqual(desk.startup_home(setup='import'), active)

    def test_worker_cannot_start_on_stale_snapshot_after_switch(self):
        active = desk.startup_home(setup='import')
        target = self.base / 'next'
        target.mkdir()
        desk.move_data(active, target)
        with patch.object(desk, 'home', active), patch.object(desk, '_worker_entry', True, create=True):
            with desk.lock() as acquired:
                self.assertFalse(acquired)

    def test_attachment_manifest_corrupt_or_missing_stops_switch(self):
        with closing(sqlite3.connect(self.old / 'queue.db')) as db, db:
            db.execute('create table attachments(stored, size, sha256)')
            db.execute('insert into attachments values(?,?,?)', ('a', 3, '0' * 64))
        with self.assertRaises(ValueError):
            desk.startup_home(setup='import')
        (self.old / 'attachments').mkdir()
        (self.old / 'attachments' / 'a').write_bytes(b'abc')
        with self.assertRaises(ValueError):
            desk.startup_home(setup='import')
        self.assertFalse(desk.profile_path().exists())

    def test_wal_snapshot_keeps_committed_rows(self):
        with closing(sqlite3.connect(self.old / 'queue.db')) as db:
            db.execute('pragma journal_mode=wal')
            db.execute('insert into legacy values(43)')
            db.commit()
            active = desk.startup_home(setup='import')
            with closing(sqlite3.connect(active / 'queue.db')) as copy:
                self.assertEqual(copy.execute('select * from legacy order by id').fetchall(), [(42,), (43,)])

    def test_refuse_overlapping_log_destination(self):
        active = desk.startup_home(setup='import')
        audit.append_log(active, 'existing')
        nested = audit.log_path(active).parent / 'dest'
        nested.mkdir()
        with self.assertRaises(ValueError):
            desk.move_data(active, nested)
        self.assertFalse(any(nested.iterdir()))

    def test_lost_profile_cannot_reactivate_legacy_during_move(self):
        active = desk.startup_home(setup='import')
        dest = self.base / 'new'
        dest.mkdir()
        desk.move_data(active, dest)
        desk.profile_path().unlink()
        vacant = self.base / 'next'
        vacant.mkdir()
        with self.assertRaises(ValueError):
            desk.move_data(dest, vacant)
        self.assertFalse(desk.profile_path().exists())

    def test_data_leaf_ignores_unrelated_siblings_and_skips_snapshots(self):
        source = desk.startup_home(setup='import')
        target = self.base / 'other' / 'data'
        target.mkdir(parents=True)
        for root in (source.parent, target.parent, source):
            for name in ('log', 'console'):
                folder = root / name
                folder.mkdir(exist_ok=True)
                (folder / 'private').write_text(root.name)
        audit.append_log(source, 'internal history\n')
        self.assertEqual(desk.move_data(source, target), target)
        self.assertIn('internal history', (target / 'log/CodePost.log').read_text(encoding='utf8'))
        events = [row['outcome'] for row in audit.export_logs(target, {}) if row['stage'] == '数据存储']
        self.assertIn('迁移数据 · 迁移完成', events)
        self.assertEqual((target / 'log/private').read_text(), source.name)
        self.assertFalse((target / 'console').exists())
        for root in (source.parent, target.parent):
            for name in ('log', 'console'):
                self.assertEqual([p.name for p in (root / name).iterdir()], ['private'])
                self.assertEqual((root / name / 'private').read_text(), root.name)
        self.assertEqual((source / 'console/private').read_text(), source.name)

    def test_legacy_program_import_only_known_rotated_logs(self):
        logs = self.program / 'log'
        logs.mkdir()
        for name in ('CodePost.log', 'CodePost.task.log.2', 'CodePost.private.log', 'secret'):
            (logs / name).write_text(name)
        (self.program / 'console').mkdir()
        (self.program / 'console/records.html').write_text('private')
        (self.old / 'log').mkdir()
        (self.old / 'log/CodePost.log').write_text('internal')
        current = desk.startup_home(setup='import')
        self.assertEqual({p.name: p.read_text() for p in (current / 'log').iterdir()},
                         {'CodePost.log': 'internal', 'CodePost.task.log.2': 'CodePost.task.log.2'})
        self.assertFalse((current / 'console').exists())
        self.assertEqual((logs / 'CodePost.log').read_text(), 'CodePost.log')

    def test_no_switch_if_target_has_internal_logs(self):
        source = desk.startup_home(setup='import')
        other = self.base / 'other' / 'data'
        other.mkdir(parents=True)
        audit.append_log(other, 'another app')
        with self.assertRaises(ValueError):
            desk.move_data(source, other)
        self.assertEqual(audit.log_path(other).read_text(), 'another app')

    def test_invalid_profile_pointer_cannot_trigger_reimport(self):
        self.profile.mkdir()
        desk.profile_path().write_text('{"data_dir": ""}')
        with self.assertRaises(ValueError):
            desk.startup_home(setup='import')
        self.assertFalse((self.profile / 'data' / 'queue.db').exists())
