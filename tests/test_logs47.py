import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import audit
import desk
from test_post import C


class DiagPaging(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(desk, 'home', self.home))

    def test_paging_and_default_category(self):
        for i in range(230):
            audit.log(self.home, '队列', f'#{i + 1} 入队', 'INFO')
        audit.log(self.home, '面板', '隐藏到托盘')
        audit.log(self.home, '设置', '保存成功 · 变更字段：并发上限')
        view = audit.console_view(self.home)
        self.assertEqual(set(view['diag']), {'task', 'system'})
        task = view['diag']['task']
        self.assertEqual((task['total'], task['pages'], task['size'], task['page']), (230, 3, 100, 1))
        self.assertEqual(len(task['items']), 100)
        self.assertEqual(task['items'][0]['detail'], '#230 入队')
        self.assertEqual(view['ops']['task'], task['items'])
        page2 = audit.diag_page(self.home, {'kind': 'task', 'page': 2})
        self.assertEqual(page2['items'][0]['detail'], '#130 入队')
        page3 = audit.diag_page(self.home, {'kind': 'task', 'page': 3})
        self.assertEqual((len(page3['items']), page3['items'][-1]['detail']), (30, '#1 入队'))
        with self.assertRaises(ValueError):
            audit.diag_page(self.home, {'kind': 'task', 'page': 4})
        default = audit.diag_page(self.home, {'kind': 'system', 'page': 1})
        self.assertEqual([r['detail'] for r in default['items']], ['保存成功 · 变更字段：并发上限'])
        everything = audit.diag_page(self.home, {'kind': 'system', 'page': 1, 'category': 'all'})
        self.assertEqual(everything['total'], 2)
        ui = audit.diag_page(self.home, {'kind': 'system', 'page': 1, 'category': 'ui'})
        self.assertEqual([r['detail'] for r in ui['items']], ['隐藏到托盘'])
        config = audit.diag_page(self.home, {'kind': 'system', 'page': 1, 'category': 'config'})
        self.assertEqual(config['total'], 1)

    def test_filters(self):
        audit.log(self.home, '队列', '#7 入队', 'INFO')
        audit.log(self.home, 'IMAP', '轮询完成 · 发现 2 封', 'INFO')
        audit.log(self.home, 'IMAP', '轮询完成 · 失败', 'WARN')
        audit.log(self.home, '设置', '保存成功', 'INFO')
        job = audit.diag_page(self.home, {'kind': 'task', 'page': 1, 'job': '7'})
        self.assertEqual([r['detail'] for r in job['items']], ['#7 入队'])
        level = audit.diag_page(self.home, {'kind': 'system', 'page': 1, 'level': 'WARN'})
        self.assertEqual([r['detail'] for r in level['items']], ['轮询完成 · 失败'])
        bad = audit.diag_page(self.home, {'kind': 'system', 'page': 1, 'bad': True})
        self.assertEqual([r['detail'] for r in bad['items']], ['轮询完成 · 失败'])
        word = audit.diag_page(self.home, {'kind': 'system', 'page': 1, 'q': '轮询'})
        self.assertEqual(word['total'], 2)
        ops = audit.diag_page(self.home, {'kind': 'system', 'page': 1, 'category': 'ops'})
        self.assertEqual(ops['total'], 2)
        day = audit.export_logs(self.home, {'kind': 'system'})[0]['time'][:10]
        dated = audit.diag_page(self.home, {'kind': 'system', 'page': 1, 'start': day, 'end': day})
        self.assertEqual(dated['total'], 3)
        empty = audit.diag_page(self.home, {'kind': 'system', 'page': 1, 'q': 'no-match'})
        self.assertEqual((empty['total'], empty['pages'], empty['items']), (0, 1, []))
        for bad_data in ({'kind': 'x'}, {'kind': 'task', 'page': 0}, {'level': 'X'},
                         {'start': '2026-02-31'}, {'job': 'x'}, {'category': 'x'}):
            with self.assertRaises(ValueError):
                audit.diag_page(self.home, bad_data)

    def test_settings_lists_authorized_addresses_and_words(self):
        old = dict(C, allow=['a@example.org', 'b@example.org'], guard_words='旧词\n密码本')
        new = dict(C, allow=['a@example.org', 'c@example.org'],
                   guard_words='新词\n密码本\n另一个')
        audit.settings(self.home, old, new, True, False)
        text = audit.log_path(self.home, 'system').read_text(encoding='utf8')
        self.assertIn('新增授权：c@example.org', text)
        self.assertIn('移除授权：b@example.org', text)
        self.assertIn('新增屏蔽词：', text)
        self.assertIn('新词', text)
        self.assertIn('另一个', text)
        self.assertIn('移除屏蔽词：旧词', text)
        self.assertIn('邮箱密码已更新', text)

    def test_preflight_steps_are_not_records(self):
        desk.save(self.home / 'settings.json', C)

        def check(c, pw, api, observe):
            for area in ('IMAP', 'SMTP', 'OpenCode'):
                observe(area, '连接及证书验证 TLS …', 'INFO')
                observe(area, '通过 · 12 ms', 'INFO')
            (self.home / 'stop').touch()

        with patch.object(desk, 'credential', return_value='pw'), patch('checks.run', check):
            desk.worker(preflight=True)
        text = desk.log_text(self.home, 'system')
        self.assertIn('IMAP | 连接及证书验证 TLS …', text)
        self.assertIn('SMTP | 通过 · 12 ms', text)
        self.assertIn('OpenCode | 通过 · 12 ms', text)
        self.assertNotIn('| 记录', text)
