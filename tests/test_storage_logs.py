import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import audit
import desk
import storage


class StorageLogs(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, CODEPOST_PROFILE_DIR=str(base / 'profile')))
        self.enterContext(patch.object(audit, 'ROOT', base / 'program'))
        self.source = desk.startup_home(setup='new')
        self.dest = base / 'private-target'
        self.dest.mkdir()
        self.real_event = audit.storage_event
        self.log = self.enterContext(patch.object(audit, 'storage_event'))

    def stages(self, folder, action):
        calls = self.log.call_args_list
        self.assertTrue(calls)
        for item in calls:
            self.assertEqual(item.args[:2], (folder, action))
            self.assertIn(item.args[2], storage.LOG_STAGES)
        return [item.args[2] for item in calls]

    def test_verified_move_reports_to_new_directory(self):
        self.assertEqual(desk.move_data(self.source, self.dest), self.dest)
        stages = self.stages(self.dest, '迁移数据')
        for stage in ('检查目标目录', '复制文件', '校验数据库', '校验附件', '切换配置', '迁移完成'):
            self.assertIn(stage, stages)

    def test_failed_switch_reports_original_error_and_rollback(self):
        error = PermissionError(13, 'private-name')
        with patch.object(Path, 'replace', side_effect=error), self.assertRaises(PermissionError):
            desk.move_data(self.source, self.dest)
        self.assertFalse(any(self.dest.iterdir()))
        self.assertEqual(desk.startup_home(), self.source)
        stages = self.stages(self.source, '迁移数据')
        self.assertIn('撤回目标文件完成', stages)
        self.assertNotIn('迁移完成', stages)
        self.assertIn(('切换配置', 'ERROR', error), [(*c.args[2:], c.kwargs.get('error'))
                                                  for c in self.log.call_args_list])

    def test_failed_cleanup_preserves_failure_through_rollback(self):
        with patch.object(audit, 'DB_LIMIT', 1), self.assertRaises(ValueError) as caught:
            desk.cleanup_data(self.source)
        stages = self.stages(self.source, '清理主库')
        self.assertIn('备份主库', stages)
        self.assertEqual(stages[-1], '清理回退完成')
        failed, = [c for c in self.log.call_args_list if c.args[3] == 'ERROR']
        self.assertEqual(failed.args[2], '精简校验副本')
        self.assertIs(failed.kwargs['error'], caught.exception)
        self.assertIn(str(caught.exception), storage.LOG_REASONS)

    def test_recovery_logs_after_restoring_missing_database(self):
        meta = self.source / '.codepost'
        generation = '20260101-010203-000000'
        backup = meta / 'generations' / generation / 'before.db'
        backup.parent.mkdir(parents=True)
        live = self.source / 'queue.db'
        live.rename(backup)
        storage._record(meta, generation, 'swapping')
        seen = []
        self.log.side_effect = lambda *a, **kw: seen.append(live.is_file())
        self.assertEqual(desk.startup_home(), self.source)
        stages = self.stages(self.source, '清理恢复')
        self.assertIn('恢复清理前副本', stages)
        self.assertEqual(stages[-1], '恢复完成')
        self.assertTrue(all(seen))
        self.log.reset_mock()
        desk.startup_home()
        self.log.assert_not_called()

    def test_failed_recovery_cannot_initialize_empty_or_damaged_queue(self):
        live = self.source / 'queue.db'
        meta = self.source / '.codepost'
        meta.mkdir()
        storage._record(meta, '20260101-010203-000000', 'swapping')
        for content in (b'', b'not a database', None):
            if content is None:
                live.unlink()
            else:
                live.write_bytes(content)
            with patch.object(audit, 'storage_event', self.real_event), self.assertRaises(ValueError):
                desk.startup_home()
            self.assertEqual(live.read_bytes() if live.exists() else None, content)
        text = audit.log_path(self.source).read_text(encoding='utf8')
        self.assertIn('清理前副本缺失或损坏', text)

    def test_log_error_does_not_reclassify_committed_cleanup(self):
        from contextlib import closing
        import post
        from test_post import C, mail
        with closing(post.open_db(self.source / 'queue.db')) as db, db:
            post.enqueue(db, mail(), C)
            post.step(db, C, lambda: 'sid', lambda *_: 'ok', lambda _: None)
            db.execute('UPDATE archive SET answer=zeroblob(300000)')
        self.log.side_effect = OSError(28, 'private-name')
        before, after = desk.cleanup_data(self.source)
        self.assertLess(after, before)
        self.assertEqual(storage.cleanup_state(self.source)['phase'], 'done')
        self.assertEqual(self.log.call_args.kwargs, dict(before=before, after=after))

    def test_failed_validation_is_exportable_and_does_not_leak_path(self):
        (self.dest / 'secret').touch()
        with patch.object(audit, 'storage_event', self.real_event), self.assertRaises(ValueError):
            desk.move_data(self.source, self.dest)
        row, = [r for r in audit.export_logs(self.source, {'level': 'ERROR'}) if r['stage'] == '数据存储']
        self.assertEqual(row['outcome'], '迁移数据 · 检查目标为空')
        self.assertEqual(row['reason'], '目标目录不是空目录')
        self.assertEqual(row['error_type'], 'ValueError')
        self.assertNotIn(self.dest.name, str(row))
