"""Exercise startup through the actual profile after an interrupted swap."""
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import audit
import desk
import post
import storage
from test_post import C, mail


class RestartCleanup(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, CODEPOST_PROFILE_DIR=str(base / 'profile')))
        self.root = base / 'data'
        self.root.mkdir()
        desk.save_profile(dict(C, data_dir=str(self.root)))
        self.original = desk.profile_path().read_bytes()
        self.db = self.root / 'queue.db'
        with closing(post.open_db(self.db)) as db, db:
            post.enqueue(db, mail(), C)
            post.step(db, C, lambda: 'original', lambda *_: 'answer', lambda _: None)
            db.execute('UPDATE archive SET answer=? WHERE job=1', ('a' * 800000,))
            db.execute("INSERT INTO cursor VALUES('inbox',72)")

    def test_recovery_precedes_missing_database_check_under_lock(self):
        internal = self.root / '.codepost'
        internal.mkdir()
        (internal / 'state.json').write_text('{"phase":"swapping"}', encoding='utf8')
        saved = self.db.rename(self.root / 'saved.db')

        def restore(root):
            self.assertEqual(root, self.root)
            other = desk.lock_open(root)
            if other is not None:
                desk.lock_close(other)
                self.fail('recovery must hold the worker lock')
            saved.replace(self.db)

        with patch.object(storage, 'recover_cleanup', side_effect=restore, create=True) as recover:
            self.assertEqual(desk.startup_home(), self.root)
            recover.assert_called_once_with(self.root)
        self.assertEqual(desk.profile_path().read_bytes(), self.original)

    def test_busy_worker_never_recovers_or_follows_untrusted_state(self):
        meta = self.root / '.codepost'
        meta.mkdir()
        state = meta / 'state.json'
        handle = desk.lock_open(self.root)
        self.assertIsNotNone(handle)
        self.addCleanup(desk.lock_close, handle)
        with patch.object(storage, 'recover_cleanup') as recover:
            for phase in ('staging', 'swapping', 'done', 'failed'):
                state.write_text('{"generation":"20261223-120000-000001","phase":"'+phase+'"}', encoding='utf8')
                if phase in ('done', 'failed'):
                    self.assertEqual(desk.startup_home(), self.root)
                else:
                    with self.assertRaises(ValueError):
                        desk.startup_home()
            state.write_text('{"generation":"../bad","phase":"done"}', encoding='utf8')
            with self.assertRaises(ValueError):
                desk.startup_home()
            recover.assert_not_called()

    def interrupt(self, when):
        # Exit without unwinding Python finally blocks, like a hard process kill.
        code = '''
import os, sys, desk, storage
from pathlib import Path
root = desk.startup_home()
handle = desk.lock_open(root)
assert handle is not None
replace = os.replace
def interrupt(src, dst, *args, **kwargs):
    main = Path(dst) == root / 'queue.db'
    if main and sys.argv[1] == 'before': os._exit(35)
    result = replace(src, dst, *args, **kwargs)
    if main: os._exit(36)
    return result
os.replace = interrupt
storage.cleanup_in_place(root)
'''
        result = subprocess.run([sys.executable, '-B', '-c', code, when], timeout=30,
                                cwd=Path(desk.__file__).parent, capture_output=True)
        self.assertEqual(result.returncode, 35 if when == 'before' else 36, result.stderr)

    def check_restart(self, expected):
        for _ in range(2):
            self.assertEqual(desk.startup_home(), self.root)
            self.assertEqual(desk.profile_path().read_bytes(), self.original)
            with closing(sqlite3.connect(self.db)) as db:
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchall(), [('ok',)])
                self.assertEqual(db.execute('SELECT uid FROM cursor').fetchall(), [(72,)])
                self.assertEqual(db.execute('SELECT rowid,sid FROM jobs').fetchall(), [(1, 'original')])
                self.assertEqual(db.execute('SELECT length(answer) FROM archive').fetchone()[0], expected)

    def test_console_reopens_after_recovery_without_html(self):
        import json
        from urllib.request import build_opener, ProxyHandler
        self.interrupt('after')
        self.db.write_bytes(b'broken')
        root = desk.startup_home()
        with audit.KeyViewer(root) as viewer:
            url = viewer.url.rsplit('/',1)[0] + '/view?page=1'
            with build_opener(ProxyHandler({})).open(url,timeout=5) as response:
                data = json.load(response)
            self.assertEqual(data['jobs'][0]['sid'], 'original')
            self.assertEqual(len(data['jobs'][0]['answer']), 800000)
        self.assertFalse((root / 'console').exists())
        self.assertFalse(list(root.rglob('*.html')))

    def test_exit_before_replace_preserves_original(self):
        self.interrupt('before')
        self.check_restart(800000)

    def test_exit_after_replace_keeps_compacted_database(self):
        self.interrupt('after')
        self.check_restart(len('[正文已清理]'))

    def test_exit_after_replace_with_missing_database(self):
        self.interrupt('after')
        self.db.unlink()
        self.check_restart(800000)

    def test_exit_after_replace_with_corrupt_database(self):
        self.interrupt('after')
        self.db.write_bytes(b'broken')
        self.check_restart(800000)
