import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import post
import storage
from test_post import C, mail


class Cleanup(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.base / 'current'
        self.root.mkdir()
        self.live = self.root / 'queue.db'
        self.meta = self.root / '.codepost'
        self.state = self.meta / 'state.json'
        with closing(post.open_db(self.live)) as db, db:
            post.enqueue(db, mail(), C)
            post.step(db, C, lambda: 'sid', lambda *_: 'ok', lambda _: None)
            db.execute('UPDATE archive SET answer=zeroblob(700000)')
            rid = db.execute('SELECT rid FROM jobs').fetchone()[0]
            post.enqueue(db, mail('2', text='继续', parent=rid), C)
            db.execute("INSERT INTO cursor VALUES('box',77)")

    def test_migration_skips_only_root_history(self):
        for folder in (self.meta, self.root / 'attachments' / '.codepost'):
            folder.mkdir(parents=True)
            (folder / 'example').touch()
        dest = self.base / 'dest'
        dest.mkdir()
        with storage.staged_copy(self.root, dest):
            self.assertFalse((dest / '.codepost').exists())
            self.assertTrue((dest / 'attachments/.codepost/example').exists())

    def phase(self, expected):
        data = json.loads(self.state.read_text(encoding='utf8'))
        self.assertEqual(data['phase'], expected)
        return self.meta / 'generations' / data['generation'] / 'before.db'

    def test_in_place_uncheckpointed_wal(self):
        storage.recover_cleanup(self.root)
        self.assertFalse(self.meta.exists())
        config = self.root / 'settings.json'
        config.write_bytes(b'{}')
        subprocess.run([sys.executable, '-c', """
import sqlite3, os, sys
db = sqlite3.connect(sys.argv[1])
db.execute('PRAGMA journal_mode=WAL')
db.execute('UPDATE cursor SET uid=88')
db.commit()
os._exit(0)
""", str(self.live)], check=True)
        self.assertTrue((self.root / 'queue.db-wal').stat().st_size)
        storage.cleanup_in_place(self.root)
        before = self.phase('done')
        self.assertFalse((self.meta / 'staging').exists())
        self.assertEqual(config.read_bytes(), b'{}')
        self.assertLess(self.live.stat().st_size, before.stat().st_size)
        with closing(sqlite3.connect(before)) as db:
            self.assertEqual(db.execute('SELECT length(answer) FROM archive').fetchone()[0], 700000)
            self.assertEqual(db.execute('SELECT uid FROM cursor').fetchone()[0], 88)
        with closing(post.open_db(self.live)) as db:
            self.assertEqual(db.execute('SELECT uid FROM cursor').fetchone()[0], 88)
            self.assertEqual(db.execute('SELECT answer FROM archive').fetchone()[0], '[正文已清理]')
            post.enqueue(db, mail(), C)
            self.assertEqual(db.execute('SELECT count(*) FROM jobs').fetchone()[0], 2)
            seen = []
            post.step(db, C, self.fail, lambda sid, q: seen.append((sid, q)) or 'ok', lambda _: None)
            self.assertEqual(seen[0][0], 'sid')

    def interrupt(self, after=False):
        replace = os.replace

        def crash(src, dst):
            if dst == self.live:
                if after:
                    replace(src, dst)
                raise SystemExit
            replace(src, dst)

        with patch('storage.os.replace', crash), self.assertRaises(SystemExit):
            storage.cleanup_in_place(self.root)
        return self.phase('swapping')

    def test_interrupted_before_replace(self):
        original = self.live.read_bytes()
        self.interrupt()
        storage.recover_cleanup(self.root)
        self.phase('done')
        self.assertEqual(self.live.read_bytes(), original)
        self.assertFalse((self.meta / 'staging').exists())

    def test_interrupted_after_replace(self):
        self.interrupt(after=True)
        compact = self.live.read_bytes()
        storage.recover_cleanup(self.root)
        self.phase('done')
        self.assertEqual(self.live.read_bytes(), compact)

    def test_damaged_or_missing(self):
        for damage in (None, b'', b'not sqlite'):
            with self.subTest(damage=damage):
                before = self.interrupt()
                if damage is None:
                    self.live.unlink()
                else:
                    self.live.write_bytes(damage)
                storage.recover_cleanup(self.root)
                storage.recover_cleanup(self.root)
                self.phase('failed')
                self.assertEqual(self.live.read_bytes(), before.read_bytes())

    def test_bad_backup_blocks_recovery(self):
        before = self.interrupt()
        before.write_bytes(b'')
        self.live.unlink()
        with self.assertRaises(ValueError):
            storage.recover_cleanup(self.root)
        self.phase('swapping')
        self.assertFalse(self.live.exists())

    def test_restore_wal_backup(self):
        with closing(sqlite3.connect(self.live)) as db:
            db.execute('PRAGMA journal_mode=WAL')
        before = self.interrupt(after=True)
        self.live.unlink()
        storage.recover_cleanup(self.root)
        self.assertEqual(self.live.read_bytes(), before.read_bytes())

    def test_staging_interruption(self):
        original = self.live.read_bytes()
        with patch('storage._trim_copy', side_effect=SystemExit), self.assertRaises(SystemExit):
            storage.cleanup_in_place(self.root)
        self.phase('staging')
        storage.recover_cleanup(self.root)
        self.phase('failed')
        self.assertEqual(self.live.read_bytes(), original)
        self.assertFalse((self.meta / 'staging').exists())

    def test_keep_two_successful_generations(self):
        copies = []
        for size in (500000, 600000, 700000):
            with closing(sqlite3.connect(self.live)) as db, db:
                db.execute('UPDATE archive SET answer=zeroblob(?) WHERE job=1', (size,))
            storage.cleanup_in_place(self.root)
            copies.append(self.phase('done'))
        with self.assertRaisesRegex(ValueError, '没有可释放'):
            storage.cleanup_in_place(self.root)
        self.assertEqual(sorted(self.meta.glob('generations/*/before.db')), copies[-2:])

    def test_replace_denied(self):
        original = self.live.read_bytes()
        replace = os.replace

        def deny(src, dst):
            if dst == self.live:
                raise PermissionError
            replace(src, dst)

        with patch('storage.os.replace', deny), self.assertRaises(PermissionError):
            storage.cleanup_in_place(self.root)
        self.phase('failed')
        self.assertEqual(self.live.read_bytes(), original)

    def test_untrusted_state(self):
        self.meta.mkdir()
        self.state.write_text(json.dumps(dict(phase='staging', generation='../..')), encoding='utf8')
        with self.assertRaises(ValueError):
            storage.recover_cleanup(self.root)
        self.assertTrue(self.live.is_file())

    def test_links(self):
        try:
            self.meta.symlink_to(self.base, target_is_directory=True)
        except OSError:
            self.skipTest('cannot create symlink')
        with self.assertRaises(ValueError):
            storage.cleanup_in_place(self.root)
        self.assertFalse((self.base / 'generations').exists())

    def test_manifest_checked_in_place(self):
        attachments = self.root / 'attachments'
        attachments.mkdir(exist_ok=True)
        path = attachments / 'sample'
        path.write_bytes(b'x')
        with closing(sqlite3.connect(self.live)) as db, db:
            db.execute("""INSERT INTO attachments(job,direction,position,filename,size,sha256,stored)
                          VALUES(1,'received',1,'sample',1,?,'sample')""", (storage._digest(path),))
        original = self.live.read_bytes()
        path.unlink()
        with self.assertRaisesRegex(ValueError, '附件'):
            storage.cleanup_in_place(self.root)
        self.assertEqual(self.live.read_bytes(), original)
        path.write_bytes(b'x')
        identity = path.stat().st_ino
        storage.cleanup_in_place(self.root)
        self.assertEqual(path.stat().st_ino, identity)

    def test_manifest_rejects_link_to_unrelated_file(self):
        attachments = self.root / 'attachments'
        attachments.mkdir(exist_ok=True)
        elsewhere = self.base / 'unrelated'
        elsewhere.write_bytes(b'x')
        os.link(elsewhere, attachments / 'sample')
        with closing(sqlite3.connect(self.live)) as db, db:
            db.execute("""INSERT INTO attachments(job,direction,position,filename,size,sha256,stored)
                          VALUES(1,'received',1,'sample',1,?,'sample')""", (storage._digest(elsewhere),))
        with self.assertRaises(ValueError):
            storage.cleanup_in_place(self.root)

    def test_busy_database_aborts_backup(self):
        with closing(sqlite3.connect(self.live)) as db:
            db.execute('BEGIN EXCLUSIVE')
            with self.assertRaisesRegex(ValueError, '正在使用'):
                storage.cleanup_in_place(self.root)
        self.phase('failed')

    def test_capacity_failure(self):
        original = self.live.read_bytes()
        with patch('storage.audit.DB_LIMIT', 1), self.assertRaisesRegex(ValueError, '上限'):
            storage.cleanup_in_place(self.root)
        self.assertEqual(self.live.read_bytes(), original)
        self.phase('failed')
