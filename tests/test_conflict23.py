import hashlib
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier, Event
from unittest.mock import patch

import post
import scheduler
from test_post import C, mail


def item(data):
    return dict(filename='report.txt', origin='output', data=data)


class Conflict(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.db = self.enterContext(closing(post.open_db(self.home / 'queue.db')))
        self.root = post.attachment_root(self.db)

    def test_external_edit_preserved_and_retry_uses_new_batch(self):
        first, other = post.save_attachments(self.db, 1, 'sent', [item(b'old'), item(b'other')])
        old = Path(first['path'])
        old.write_bytes(b'ext')
        new, = post.save_attachments(self.db, 1, 'sent', [item(b'new')])
        self.assertEqual(old.read_bytes(), b'ext')
        self.assertEqual(Path(other['path']).read_bytes(), b'other')
        stored, = post.saved_attachments(self.db, 1, 'sent')
        self.assertEqual(stored['path'], new['path'])
        self.assertEqual(stored['sha256'], hashlib.sha256(b'new').hexdigest())
        deliver = lambda: post._delivery_files(self.db, 1, 1024, lambda *a: None)[0]
        self.assertEqual([a['data'] for a in deliver()], [b'new'])
        Path(new['path']).write_bytes(b'bad')
        self.assertFalse(deliver())

    def test_changed_input_is_not_offered_to_model(self):
        received, = post.save_attachments(self.db, 1, 'received', [item(b'one')])
        Path(received['path']).write_bytes(b'two')
        reread, = post.saved_attachments(self.db, 1, 'received')
        self.assertFalse(reread['exists'])
        self.assertNotIn(received['path'], post.prompt('read', [reread]))

    def test_task_directories(self):
        paths = set()
        def ask(sid, text):
            for marker in ('【本轮成果目录】', '【本轮临时目录】'):
                self.assertIn(marker, text)
                folder = Path(text.split(marker + '\n')[1].splitlines()[0])
                self.assertTrue(folder.is_dir())
                self.assertEqual(folder.parent, self.root / f'{job:06d}')
                paths.add(folder)
            return 'ok'
        for job in (1, 2):
            post.enqueue(self.db, mail(text='report', subject='[OC] report', mid=str(job)), C, lambda *a: None)
            post.step(self.db, C, lambda: 'ses_' + str(job), ask, lambda m: None, lambda *a: None)
        self.assertEqual(len(paths), 4)

    def test_same_name_concurrent_publication_and_unrelated_reads(self):
        post.save_attachments(self.db, 2, 'received', [item(b'other')])
        staged = Barrier(3)
        release = Event()
        verify = post._read_verified

        def pause(path, *args, **kwargs):
            data = verify(path, *args, **kwargs)
            if path.suffix == '.part' and not release.is_set():
                staged.wait(5)
                self.assertTrue(release.wait(10))
            return data

        def write(data):
            with closing(scheduler.connect(self.home)) as db:
                saved, = post.save_attachments(db, 1, 'sent', [item(data)])
                return Path(saved['path']).read_bytes()

        def read():
            with closing(scheduler.connect(self.home)) as db:
                return post.saved_attachments(db, 2, 'received')[0]['exists']

        with patch.object(post, '_read_verified', pause), ThreadPoolExecutor(4) as pool:
            writers = [pool.submit(write, data) for data in (b'a', b'b')]
            try:
                staged.wait(5)
                readers = [pool.submit(read) for _ in range(2)]
                self.assertTrue(all(f.result(5) for f in readers))
            finally:
                release.set()
            self.assertEqual([w.result() for w in writers], [b'a', b'b'])
        folder = self.root / '000001' / 'sent'
        self.assertCountEqual([f.read_bytes() for f in folder.iterdir()], [b'a', b'b'])
        record, = post.saved_attachments(self.db, 1, 'sent')
        self.assertTrue(record['exists'])

    def test_edit_at_publication_keeps_both_versions(self):
        target = self.root / '000001' / 'received' / '01-report.txt'
        verify = post._read_verified

        def edit(path, *args, **kwargs):
            if path == target:
                target.write_bytes(b'ext')
            return verify(path, *args, **kwargs)

        with patch.object(post, '_read_verified', edit):
            saved, = post.save_attachments(self.db, 1, 'received', [item(b'new')])
        self.assertEqual(target.read_bytes(), b'ext')
        self.assertEqual(Path(saved['path']).read_bytes(), b'new')

    def test_retry_preserves_position_after_partial_failure(self):
        publish = post._publish_attachment

        def fail_first(path, data, digest):
            if data == b'first':
                raise OSError
            return publish(path, data, digest)

        with patch.object(post, '_publish_attachment', fail_first):
            saved, = post.save_attachments(self.db, 1, 'sent', [item(b'first'), item(b'next')])
        Path(saved['path']).write_bytes(b'edit')
        files, note = post._delivery_files(self.db, 1, 1024, lambda *a: None)
        self.assertFalse(files)
        self.assertIn('第 2 项', note)
