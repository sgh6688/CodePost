from contextlib import closing
from pathlib import Path
import json
import sqlite3
import tempfile
import unittest

import audit
import desk


class Logs(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_split(self):
        for area, text in [('收件', '#7 已接收'), ('OpenCode', '#7 开始处理'), ('SMTP', '#7 开始投递'),
                           ('IMAP', '轮询完成'), ('设置', '保存'), ('后台', '心跳'), ('OpenCode', '通过')]:
            audit.log(self.home, area, text)
        task = desk.log_text(self.home)
        system = desk.log_text(self.home, 'system')
        for text in ('已接收', '开始处理', '开始投递'):
            self.assertIn(text, task)
            self.assertNotIn(text, system)
        for text in ('轮询完成', '保存', '心跳', '通过'):
            self.assertIn(text, system)
            self.assertNotIn(text, task)
        self.assertNotIn('心跳', audit.log_path(self.home, 'task').read_text(encoding='utf8'))
        self.assertNotIn('已接收', audit.log_path(self.home, 'system').read_text(encoding='utf8'))
    def test_safe_export(self):
        audit.log(self.home, '收件', '#7 已接收 · 流水 #3 · UID 25 · 发件人 SECRET · 主题 #123')
        audit.log(self.home, '投递', '#7 回复失败 · 是否回复：否 · 原因：TimeoutError · errno=60 · SECRET', 'ERROR')
        audit.log(self.home, '设置', {'password': ['SECRET'], 'token': {'error': 'SECRET'}})
        audit.log(self.home, 'SECRET', 'SECRET #5678 · SECRETError · token=SECRET', 'SECRET')
        audit.log(self.home, '后台', RuntimeError('SECRET'), 'WARN')
        rows = audit.export_logs(self.home, {})
        self.assertEqual({'task', 'system'}, {e['kind'] for e in rows})
        for forbidden in ('SECRET', '123', '5678'):
            self.assertNotIn(forbidden, json.dumps([{k:v for k,v in r.items() if k!='time'} for r in rows]))
        item, = [e for e in rows if e['stage']=='收件']
        self.assertEqual((7, 3, 25), (item['job'], item['intake'], item['context']['uid']))
        err, = [e for e in rows if e['stage']=='投递']
        self.assertEqual(('回复失败', 'TimeoutError', 60), (err['outcome'], err['error_type'], err['context']['errno']))
    def test_migrate_and_filter(self):
        with closing(sqlite3.connect(self.home / 'queue.db')) as db, db:
            db.execute('CREATE TABLE ops(id INTEGER PRIMARY KEY,stamp TEXT,area TEXT,detail TEXT,level TEXT)')
            db.executemany('INSERT INTO ops VALUES(NULL,?,?,?,?)', [
                ('2026-01-01 23:59:59', '诊断', '#4 失败', 'WARN'),
                ('2026-01-02 00:00:00', '队列', '#4 入队', 'INFO'),
                ('2026-01-02 23:59:59.999', 'OpenCode', '#4 处理异常', 'WARN'),
                ('2026-01-02 23:59:59.999', '投递', '#41 回复失败', 'WARN'),
                ('SECRET', '诊断', '#4 失败', 'WARN')])
        rows = audit.export_logs(self.home, dict(start='2026-01-02', end='2026-01-02', job='#4', level='WARN'))
        self.assertEqual(['OpenCode'], [r['stage'] for r in rows])
        self.assertEqual(2, len(audit.export_logs(self.home, {'job':4,'level':'WARN'})))
        self.assertEqual(4, len(audit.export_logs(self.home, {})))
        for invalid in ({'job':'bad'}, {'job':True}, {'level':[]}, {'start':'2026-02-31'},
                        {'end':'2026-01-01','start':'2026-01-03'}):
            with self.assertRaises(ValueError):
                audit.export_logs(self.home, invalid)
    @unittest.skipUnless(__import__('os').environ.get('CODEPOST_BROWSER_TEST'), 'requires Chromium')
    def test_browser(self):
        import os
        import post
        from playwright.sync_api import sync_playwright
        with closing(post.open_db(self.home / 'queue.db')):
            pass
        audit.log(self.home, '队列', '#7 入队 · SECRET')
        audit.log(self.home, 'IMAP', '轮询完成')
        with audit.KeyViewer(self.home) as viewer, sync_playwright() as pw:
            audit.publish_console(self.home,viewer)
            browser = pw.chromium.launch(executable_path=os.getenv('CODEPOST_CHROMIUM'))
            page = browser.new_page()
            page.set_default_timeout(2500)
            page.goto(viewer.url+'#diag')
            self.assertIn('入队', page.inner_text('#logs'))
            self.assertNotIn('轮询完成', page.inner_text('#logs'))
            page.select_option('#logKind','system')
            self.assertIn('轮询完成', page.inner_text('#logs'))
            self.assertNotIn('入队', page.inner_text('#logs'))
            self.assertIn('不按关键词或当前日志类别',page.inner_text('#logTools'))
            page.fill('#q','no-match')
            page.fill('#logJob','7')
            page.select_option('#logLevel','INFO')
            with page.expect_download() as download:
                page.click('#exportLogs')
            item, = json.loads(download.value.path().read_text(encoding='utf8'))
            self.assertEqual(item['job'],7)
            self.assertNotIn('SECRET', str(item))
            browser.close()
    @unittest.skipUnless(__import__('os').environ.get('CODEPOST_GUI_TEST'), 'requires graphical desktop')
    def test_desktop_switch(self):
        import os
        import tkinter as tk
        from tkinter import ttk
        from unittest.mock import Mock, patch
        def walk(widget):
            yield widget
            for child in widget.winfo_children():
                yield from walk(child)
        def inspect(root):
            root.update_idletasks()
            widgets = list(walk(root))
            history = next(x for x in widgets if isinstance(x, tk.Text) and getattr(x,'log_view',None)=='history')
            self.assertIn('入队',history.get('1.0','end'))
            self.assertNotIn('轮询完成',history.get('1.0','end'))
            selector = next(x for x in widgets if isinstance(x, ttk.Combobox) and x.get()=='任务日志')
            selector.current(1)
            selector.event_generate('<<ComboboxSelected>>')
            root.update_idletasks()
            self.assertIn('轮询完成',history.get('1.0','end'))
            self.assertNotIn('入队',history.get('1.0','end'))
        audit.log(self.home, '队列', '#7 入队')
        audit.log(self.home, 'IMAP', '轮询完成')
        tray = Mock(events=[], available=True, secondary=False)
        with patch.dict(os.environ, {'CODEPOST_PROFILE_DIR':str(self.home/'profile')}), \
                patch.object(desk,'home',self.home), patch.object(desk,'credential',return_value='test'), \
                patch.object(tk.Tk,'mainloop',inspect), patch('tray.Tray',return_value=tray), \
                patch('desk.snapshot',return_value=True):
            desk.gui()
    def test_heartbeat(self):
        audit.log(self.home, 'OpenCode', '#11 运行中 · 已耗时 120 秒 · 上限 60 分钟')
        self.assertNotIn('运行中', desk.log_text(self.home))
        self.assertIn('运行中', desk.log_text(self.home, 'system'))
        row, = audit.export_logs(self.home, {'job':11})
        self.assertEqual({'elapsed_seconds':120, 'limit_minutes':60}, row['context'])
    def test_notice_and_untrusted_detail(self):
        audit.log(self.home, 'OpenCode', '任务 #7 · 执行超时。实际耗时：60 秒；上限：1 分钟。SECRET', 'WARN')
        audit.log(self.home, '诊断', {'exception':'SECRET · TimeoutError · errno=12345 · SECRET'}, 'ERROR')
        rows = audit.export_logs(self.home, {})
        self.assertNotIn('12345', json.dumps([r['context'] for r in rows]))
        item, = audit.export_logs(self.home, {'job':7})
        self.assertEqual((item['kind'],item['outcome']), ('task','执行超时'))
        self.assertEqual({'elapsed_seconds':60,'limit_minutes':1}, item['context'])
