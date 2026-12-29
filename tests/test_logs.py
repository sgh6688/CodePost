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
    def test_export_keeps_detail(self):
        # 2.8.3: export keeps the same troubleshooting detail as the local panel.
        audit.log(self.home, '收件', '#7 已接收 · 流水 #3 · UID 25 · 发件人=a@example.org · 主题=[OC] 文档')
        audit.log(self.home, '投递', '#7 回复失败 · 是否回复：否 · 原因：TimeoutError · errno=60', 'ERROR')
        audit.log(self.home, '设置', '保存成功 · 变更明细：数据目录「D:\\old」→「D:\\new」')
        rows = audit.export_logs(self.home, {})
        self.assertEqual({'task', 'system'}, {e['kind'] for e in rows})
        item, = [e for e in rows if e['stage']=='收件']
        self.assertEqual((7, 3, 25), (item['job'], item['intake'], item['context']['uid']))
        self.assertIn('主题=[OC] 文档', audit.log_line(item))
        self.assertIn('发件人=a@example.org', item['detail'])
        err, = [e for e in rows if e['stage']=='投递']
        self.assertEqual(('回复失败', 'TimeoutError', 60), (err['outcome'], err['error_type'], err['context']['errno']))
        self.assertIn('errno=60', audit.log_line(err))
        cfg, = [e for e in rows if e['stage']=='设置']
        self.assertIn('数据目录「D:\\old」→「D:\\new」', cfg['detail'])
    def test_real_storage_export_and_paths(self):
        import os
        import post
        from unittest.mock import patch
        from inbox_console import Console
        from test_post import C, mail
        root = self.home.resolve()
        origin = root/'source'
        origin.mkdir()
        target = root/'chosen'/'data'
        target.mkdir(parents=True)
        with patch.dict(os.environ, CODEPOST_PROFILE_DIR=str(root/'profile')):
            desk.save_profile(dict(C, data_dir=str(origin)))
            with closing(post.open_db(origin/'queue.db')) as db, db:
                post.enqueue(db,mail(),C)
                post.step(db,C,lambda:'sid',lambda *_:'answer',lambda _:None)
                db.execute('UPDATE archive SET answer=?',('a'*700000,))
            (origin/'console').mkdir()
            (origin/'console'/'unrelated.html').write_text('do not copy')
            desk.move_data(origin,target)
            self.assertFalse((target/'console').exists())
            desk.cleanup_data(target)
            console=Console(target)
            self.assertIn('迁移完成',desk.log_text(target,'system'))
            self.assertIn('清理完成',desk.log_text(target,'system'))
            for action, stages in [('迁移数据', ['复制文件','迁移完成']), ('清理主库',['备份主库','替换主库','清理完成','清理前=','清理后='])]:
                txt=console.dispatch('export',dict(kind='system',q=action))
                for stage in stages:
                    self.assertIn(stage,txt)
                self.assertTrue(all(action in line for line in txt.splitlines()[3:]))
                self.assertNotIn(str(root),txt)
            with self.assertRaises(ValueError):
                desk.move_data(target,origin)
            err=console.dispatch('export',dict(kind='system',q='迁移数据',bad=True))
            self.assertIn('目标目录不是空目录',err)
            self.assertTrue(audit.console_view(target)['jobs'])
            self.assertFalse((target/'console').exists())
            self.assertFalse((target/'console/unrelated.html').exists())
            self.assertTrue((target/'log/CodePost.log').is_file())
            self.assertEqual(list(target.parent.iterdir()),[target])

    def test_older_history_and_exception_filters(self):
        audit.log(self.home,'设置','迁移数据失败 · 目标目录不是空目录','ERROR')
        audit.log(self.home,'设置','清理主库完成')
        audit.log(self.home,'设置','开始迁移数据')
        audit.log(self.home,'设置','取消迁移数据')
        audit.console_event(self.home,['a'*32,1700000000000,'exportReady',0])
        with closing(sqlite3.connect(self.home/'queue.db')) as db, db:
            db.execute("UPDATE ops SET stamp='2026-01-02 00:00:00'")
            db.executemany("INSERT INTO ops VALUES(NULL,'2026-01-03 00:00:00','设置','迁移数据失败','ERROR')",[()]*251)
        selection = dict(kind='system',q='迁移数据',bad=True,start='2026-01-02',end='2026-01-02')
        line, = [audit.log_line(r) for r in audit.export_logs(self.home,selection)]
        self.assertIn('迁移数据失败',line)
        self.assertIn('目标目录不是空目录',line)
        self.assertEqual(len(audit.export_logs(self.home, dict(kind='system',q='迁移数据'))),257)  # DB stamps were edited above; file originals are also retained.
        for label in ['清理主库完成','开始迁移数据','取消迁移数据','所选日志下载已请求']:
            item = audit.export_logs(self.home,dict(kind='system',q=label))[0]
            self.assertIn(label,audit.log_line(item))

    def test_selected_logs(self):
        audit.log(self.home, 'IMAP', '轮询完成 · 明细')
        audit.log(self.home, '队列', '#7 入队 · 明细')
        audit.log(self.home, 'OpenCode', '#7 处理异常 · TimeoutError · errno=60 · 明细', 'ERROR')
        audit.log(self.home, 'OpenCode', '#78 处理异常', 'ERROR')
        audit.log(self.home, 'OpenCode', '#7 开始处理')
        params = dict(kind='task', q='  oPenCode · #7 ', job='#7', bad=True)
        row, = audit.export_logs(self.home, params)
        line = audit.log_line(row)
        self.assertIn('OpenCode',line)
        self.assertIn('#7',line)
        self.assertIn('errno=60',line)
        self.assertIn('明细',line)
        self.assertNotIn('\n',line)
        for extra in [dict(level='INFO'), dict(kind='system'), dict(q='impossible')]:
            self.assertEqual(audit.export_logs(self.home, params | extra), [])
        # Empty kind exports both logs, including task rows.
        both = audit.export_logs(self.home, dict(kind='', q='明细'))
        self.assertEqual({r['kind'] for r in both}, {'task', 'system'})
        self.assertEqual(len(both), 3)
        for data in [dict(kind=[]),dict(bad='false'),dict(q=7)]:
            with self.assertRaises(ValueError):
                audit.export_logs(self.home, data)

    def test_storage_event_export_without_secrets(self):
        import storage
        from unittest.mock import patch
        params = dict(kind='system', q='迁移数据', bad=True)
        with patch.object(storage,'LOG_STAGES',{'复制校验'},create=True), patch.object(storage,'LOG_REASONS',{'副本无效':'副本无效'},create=True):
            audit.storage_event(self.home,'迁移数据','复制校验')
            self.assertFalse((self.home/'queue.db').exists())
            audit.log(self.home,'设置','已保存')
            audit.storage_event(self.home,'迁移数据','复制校验','ERROR',error=PermissionError(13,'SECRET'),before=20480,after=4096)
            audit.storage_event(self.home,'迁移数据','复制校验','ERROR',error=ValueError('副本无效'))
            audit.append_log(self.home,'2026-12-23 23:59:59.100  ERROR 数据存储 | 迁移数据 · 复制校验 · SECRET\n')
            lines = [audit.log_line(r) for r in audit.export_logs(self.home, params)]
            permission = next(line for line in lines if 'PermissionError' in line)
            for label in ('迁移数据','复制校验','PermissionError','errno=13','20480','4096'):
                self.assertIn(label,permission)
            self.assertTrue(any('副本无效' in line for line in lines))
            self.assertEqual(len(lines),3)
            self.assertNotIn('SECRET',str(lines))
            self.assertNotIn('SECRET',str(list(audit.storage_records(self.home))))
            self.assertNotIn('SECRET',str(audit.log_path(self.home).read_text(encoding='utf8').splitlines()[:-1]))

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
        exported = audit.export_logs(self.home, {})
        self.assertEqual(5, len(exported))  # Legacy task_ops absent: explicit partial-source notice.
        self.assertTrue(any('主库部分不可用' in r['detail'] for r in exported))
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
        audit.log(self.home, '队列', '#7 入队 · 明细')
        audit.log(self.home, 'IMAP', '轮询完成')
        audit.storage_event(self.home,'清理主库','检查当前目录','ERROR',error=PermissionError(13,'SECRET'))
        with audit.KeyViewer(self.home) as viewer, sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv('CODEPOST_CHROMIUM'))
            page = browser.new_page()
            page.set_default_timeout(2500)
            page.goto(viewer.url+'#diag')
            page.wait_for_selector('#logs:has-text("入队")', timeout=10000)
            self.assertIn('入队', page.inner_text('#logs'))
            self.assertNotIn('轮询完成', page.inner_text('#logs'))
            page.select_option('#logKind','system')
            page.wait_for_selector('#logs:has-text("轮询完成")', timeout=10000)
            self.assertIn('轮询完成', page.inner_text('#logs'))
            self.assertNotIn('入队', page.inner_text('#logs'))
            self.assertEqual(page.inner_text('#exportLogs'),'导出所选日志')
            self.assertEqual(page.input_value('#exportKind'), '')
            page.fill('#q','no-match')
            downloads=[]
            page.on('download',downloads.append)
            page.click('#exportLogs')
            page.wait_for_selector('#exportStatus:has-text("无匹配")')
            self.assertEqual(downloads,[])
            page.fill('#q','轮询完成')
            with page.expect_download() as download:
                page.click('#exportLogs')
            self.assertIn('轮询完成',download.value.path().read_text(encoding='utf-8-sig'))
            self.assertEqual(download.value.suggested_filename, 'CodePost-logs.txt')
            page.select_option('#logKind','task')
            page.fill('#q','队列 · #7')
            page.fill('#logJob','7')
            page.select_option('#logLevel','INFO')
            with page.expect_download() as download:
                page.click('#exportLogs')
            self.assertTrue(download.value.suggested_filename.endswith('.txt'))
            line, = download.value.path().read_text(encoding='utf-8-sig').splitlines()[3:]
            self.assertIn('#7',line)
            self.assertIn('入队',line)
            self.assertIn('明细',line)
            self.assertNotIn('轮询完成',line)
            page.click('#bad')
            page.click('#exportLogs')
            page.wait_for_selector('#exportStatus:has-text("无匹配")')
            self.assertEqual(len(downloads),2)
            page.click('#reset')
            page.select_option('#logKind','system')
            page.fill('#q','清理主库')
            page.select_option('#logLevel','ERROR')
            page.wait_for_selector('#logs:has-text("检查当前目录")', timeout=10000)
            self.assertIn('检查当前目录',page.inner_text('#logs'))
            day=page.inner_text('#logs .log-time')[:10]
            page.fill('#start',day)
            page.fill('#end',day)
            with page.expect_download() as download, page.expect_response('**/export') as response:
                page.click('#exportLogs')
            self.assertIn('text/plain',response.value.headers['content-type'])
            self.assertEqual(response.value.headers['cross-origin-resource-policy'],'same-origin')
            line, = download.value.path().read_text(encoding='utf8').splitlines()[3:]
            self.assertIn('清理主库 · 检查当前目录',line)
            self.assertIn('errno=13',line)
            self.assertNotIn('SECRET',line)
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
                patch.object(desk, 'safety_notice', side_effect=lambda root, proceed, leave: proceed()):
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