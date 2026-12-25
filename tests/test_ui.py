import os, tempfile, time, threading, unittest
from pathlib import Path
from unittest.mock import patch, Mock
import desk, audit
import guard
from test_post import C


class SettingsModel(unittest.TestCase):
    def test_changelog_parser_and_current_release(self):
        sample = '# 变更记录\n\n## [1.2.0] - 2026-01-02\n\n### 新增\n\n- 第一条\n- 第二条\n  续行\n\n### 修复\n\n- 修复项\n'
        releases = desk.parse_changelog(sample)
        self.assertEqual(releases, [{'version': '1.2.0', 'date': '2026-01-02', 'groups': [
            {'title': '新增', 'items': ['第一条', '第二条 续行']},
            {'title': '修复', 'items': ['修复项']},
        ]}])
        actual = desk.changelog_releases()
        self.assertEqual(desk.VERSION, '2.10.0')
        self.assertEqual(actual[0]['version'], desk.VERSION)
        self.assertEqual(['新增', '改进'], [g['title'] for g in actual[0]['groups']])
        self.assertTrue(all(g['items'] for g in actual[0]['groups']))
        self.assertGreater(len(actual), 1)

    def test_autostart_registry_states_and_disable(self):
        class Key:
            def __init__(self, registry): self.registry = registry
            def __enter__(self): return self
            def __exit__(self, *args): return False
        class Registry:
            HKEY_CURRENT_USER = 'HKCU'
            REG_SZ = 1
            def __init__(self): self.values = {}
            def OpenKey(self, root, path):
                if path != desk.RUN_KEY: raise FileNotFoundError(path)
                return Key(self)
            def CreateKey(self, root, path):
                if path != desk.RUN_KEY: raise FileNotFoundError(path)
                return Key(self)
            def QueryValueEx(self, key, name):
                if name not in self.values: raise FileNotFoundError(name)
                return self.values[name], self.REG_SZ
            def SetValueEx(self, key, name, reserved, kind, value):
                self.values[name] = value
            def DeleteValue(self, key, name):
                if name not in self.values: raise FileNotFoundError(name)
                del self.values[name]
        registry = Registry()
        self.assertEqual(desk.autostart_info(platform='nt', registry=registry), ('missing', ''))
        self.assertFalse(desk.set_autostart(False, platform='nt', registry=registry))
        self.assertTrue(desk.set_autostart(True, platform='nt', registry=registry))
        self.assertIn('CodePost.pyw', registry.values[desk.AUTOSTART_VALUE])
        self.assertIn('--autostart', registry.values[desk.AUTOSTART_VALUE])
        self.assertEqual(registry.values[desk.AUTOSTART_VALUE], desk.startup_command())
        self.assertEqual(desk.autostart_info(platform='nt', registry=registry), ('active', ''))
        self.assertEqual(desk.autostart_info(platform='nt', registry=registry, command='old command'), ('stale', ''))
        registry.values[desk.AUTOSTART_VALUE] = 'old command'
        self.assertEqual(desk.autostart_info(platform='nt', registry=registry), ('stale', ''))
        self.assertFalse(desk.set_autostart(False, platform='nt', registry=registry))
        self.assertEqual(desk.autostart_info(platform='nt', registry=registry), ('missing', ''))
        self.assertEqual(desk.autostart_info(platform='posix'), ('unsupported', ''))
        with self.assertRaises(ValueError):
            desk.set_autostart(True, platform='posix')


class Desktop(unittest.TestCase):
    def setUp(self):
        # Reading duration has its own real-Tk acceptance test.
        self.enterContext(patch.object(desk, 'safety_notice', side_effect=lambda root, proceed, leave: proceed()))
        self.enterContext(patch.object(desk, 'confirm_authorization_change', return_value=True))

    @unittest.skipUnless(os.environ.get('CODEPOST_GUI_TEST') and os.environ.get('CODEPOST_BROWSER_TEST'), 'requires Tk and Chromium')
    def test_refresh_open_tab_in_tray(self):
        import tkinter as tk
        from contextlib import closing
        from playwright.sync_api import sync_playwright, expect
        from test_post import mail
        import post
        with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
            folder = Path(tmp)/'data'
            folder.mkdir()
            browser = pw.chromium.launch(executable_path=os.environ['CODEPOST_CHROMIUM'])
            page = browser.new_page()
            tray = Mock(events=[], available=True, secondary=False)
            def inspect(root):
                root.update()
                def widgets(parent):
                    for child in parent.winfo_children():
                        yield child
                        yield from widgets(child)
                button = next(w for w in widgets(root) if 'text' in w.keys() and w.cget('text')=='控制台')
                button.invoke()
                deadline = time.monotonic()+4
                while not opened.called and time.monotonic()<deadline:
                    root.update(); time.sleep(.05)
                opened.assert_called_once()
                self.assertFalse((folder/'console').exists())
                self.assertTrue(opened.call_args.args[0].startswith('http://127.0.0.1:'))
                page.goto(opened.call_args.args[0])
                page.click('#t-flow')
                expect(page.locator('aside button')).to_have_count(0)
                root.tk.call(root.protocol('WM_DELETE_WINDOW'))
                def refresh_until(text):
                    self.assertFalse((folder/'console').exists())
                    page.reload()
                    expect(page.locator('#detail')).to_contain_text(text,timeout=1000)
                    opened.assert_called_once()
                with closing(post.open_db(folder/'queue.db')) as db:
                    post.enqueue(db, mail('refresh',text='新增来信测试'), C)
                    refresh_until('新增来信测试')
                    page.click('#t-tasks')
                    post.step(db,C,lambda:'ses_refresh',lambda *_:'刷新后已答复',lambda _:None)
                    refresh_until('刷新后已答复')
                    self.assertTrue(page.url.endswith('#tasks'))
                browser.close()
            with patch.dict(os.environ,{'CODEPOST_PROFILE_DIR':str(Path(tmp)/'profile')}), patch.object(desk,'home',folder), patch('tray.Tray',return_value=tray), patch.object(os,'startfile',create=True) as opened, patch.object(tk.Tk,'mainloop',inspect):
                desk.gui()

    def test_exit_waits_for_worker(self):
        with tempfile.TemporaryDirectory() as t:
            stop=Path(t)/'stop'
            self.assertFalse(desk.exit_ready(stop, False, False))
            self.assertTrue(stop.exists())
            self.assertFalse(desk.exit_ready(stop, True, True))
            self.assertTrue(desk.exit_ready(stop, True, False))

    def test_cli_help(self):
        text = desk.HELP['opencode_path'][1]
        self.assertNotIn('resources', text)
        self.assertIn('留空自动查找', text)

    def test_custom_key_help(self):
        self.assertIn('[Mail] 测试',desk.help_text('key','[Mail]'))
        self.assertIn('不能为空',desk.help_text('key',''))

    def test_log(self):
        with tempfile.TemporaryDirectory() as t:
            folder=Path(t)
            audit.log(folder,'后台','已启动')
            audit.log(folder,'IMAP','已连接')
            text=desk.log_text(folder,'system')
            self.assertLess(text.index('已启动'),text.index('已连接'))

    def test_after_clear(self):
        old='\n'.join(f'line{i}' for i in range(5))
        self.assertEqual(desk.after_clear(old, old+'\nnew'), 'new')
        self.assertEqual(desk.after_clear(old, '\n'.join([f'line{i}' for i in range(2,5)]+['a','b'])), 'a\nb')
        self.assertEqual(desk.after_clear(old, 'other\nnew'), 'other\nnew')
        self.assertEqual(desk.after_clear(old, old), '')

    def test_profile_and_history_settings(self):
        with tempfile.TemporaryDirectory() as t:
            base = Path(t)
            profile = base / 'profile'
            old = base / 'CodePost-0.7.0'
            (old / 'data').mkdir(parents=True)
            cfg = dict(C, workspace=str(base / 'work'), poll_seconds=47, mail_limit_mb=20, guard_words='', guard_prompt=guard.DEFAULT_PROMPT, rate_limit_pm=6)
            old_cfg = dict(cfg, account='old@example.org', allow=['old@example.org'], key='[OLD]')
            with patch.dict(os.environ, {'CODEPOST_PROFILE_DIR': str(profile)}):
                path = desk.save_profile(cfg)
                self.assertEqual(path, profile / 'settings.json')
                self.assertEqual(desk.load(path), dict(cfg, concurrency='3', timeout_minutes='60', progress_notice='关闭', autostart='否', autostart_keep=''))
                for mode in ('关闭', '5分钟', '5和30分钟'):
                    desk.save_profile(dict(cfg, progress_notice=mode))
                    self.assertEqual(desk.load(path)['progress_notice'], mode)
                with self.assertRaises(ValueError):
                    desk.save_profile(dict(cfg, progress_notice=5))
                self.assertNotIn('password', path.read_text(encoding='utf8'))
                desk.save(old / 'data' / 'settings.json', old_cfg)
                self.assertEqual(desk.history_settings(old), old / 'data' / 'settings.json')
                self.assertEqual(desk.history_settings(old / 'data'), old / 'data' / 'settings.json')
                direct = base / 'settings.json'
                desk.save(direct, old_cfg)
                self.assertEqual(desk.history_settings(direct), direct)
                with self.assertRaises(FileNotFoundError):
                    desk.history_settings(base / 'missing')

    @unittest.skipUnless(os.environ.get('CODEPOST_GUI_TEST'), 'requires graphical desktop')
    def test_gui(self):
        import tkinter as tk
        from tkinter import ttk
        def walk(w):
            yield w
            for child in w.winfo_children():yield from walk(child)
        with tempfile.TemporaryDirectory() as t:
            folder=Path(t)/'data';folder.mkdir()
            desk.save(folder/'settings.json',dict(C, workspace=str(Path(t)/'work')))
            audit.log(folder,'设置','已保存')
            def inspect(root):
                root.update_idletasks();items=list(walk(root))
                labels={str(x.cget('text')):x for x in items if 'text' in x.keys()}
                self.assertIn('很惭愧，只做了一点微小的工作',labels)
                self.assertNotIn('italic', str(labels['很惭愧，只做了一点微小的工作'].cget('font')))
                self.assertIn('bold', str(labels['很惭愧，只做了一点微小的工作'].cget('font')))
                self.assertEqual(root.title(),'CodePost 飞笺')
                title_label=next(w for w in items if isinstance(w,ttk.Label) and w.cget('text')=='CodePost 飞笺')
                self.assertIs(title_label.master,labels['很惭愧，只做了一点微小的工作'].master)
                account = next(w for w in items if isinstance(w,ttk.Entry) and w.get()==C['account'])
                labels['隐私模式'].invoke()
                root.after(750,root.quit); root.tk.mainloop()
                self.assertFalse(account.winfo_viewable())
                self.assertFalse(any(w.winfo_viewable() for w in items if isinstance(w,tk.Text)))
                labels['恢复显示'].invoke();root.update()
                self.assertTrue(account.winfo_viewable())
                self.assertEqual(account.get(),C['account'])
                next(w for w in items if isinstance(w,ttk.Button) and w.cget('text')=='关于').invoke()
                root.update_idletasks()
                next(w for w in walk(root) if isinstance(w,ttk.Button) and w.cget('text')=='更多往期版本').invoke()
                root.update()
                win=next(x for x in root.winfo_children() if isinstance(x,tk.Toplevel))
                notes=next(x for x in walk(win) if isinstance(x,tk.Text))
                versions=next(x for x in walk(win) if isinstance(x,tk.Listbox))
                listed='\n'.join(versions.get(0,'end'))
                for version in ('2.6.1','2.5.1','2.4.2','2.0.0','1.10.0'):
                    self.assertIn(version, listed)
                self.assertNotIn('2.10.0', listed)
                self.assertIn('2.9.0', notes.get('1.0','end'))
                win.destroy()
                self.assertIn('******',labels)
                self.assertIn('选择程序',labels)
                buttons={x.help_key:x for x in items if hasattr(x,'help_key')}
                self.assertEqual(set(buttons),{'account','password','login','key','allow','imap','smtp','workspace','opencode_path','mail_limit_mb','concurrency','timeout_minutes'})
                for k,needle in [('key','[OC]'),('allow','每行一个'),('workspace','工程'),('opencode_path','opencode.exe')]:
                    buttons[k].invoke();root.update_idletasks()
                    popup=next(x for x in root.winfo_children() if isinstance(x,tk.Toplevel))
                    self.assertIn(needle,' '.join(str(x.cget('text')) for x in walk(popup) if 'text' in x.keys()))
                    popup.destroy()
                self.assertEqual(desk.load(folder/'settings.json')['key'],C['key'])
                self.assertNotIn('退出',labels)
                self.assertIs(labels['控制台'].master,labels['安全中心'].master)
                self.assertIs(labels['控制台'].master,labels['诊断中心'].master)
                self.assertIs(labels['控制台'].master,labels['隐私模式'].master)
                self.assertLess(labels['控制台'].winfo_rootx(),labels['安全中心'].winfo_rootx())
                self.assertLess(labels['安全中心'].winfo_rootx(),labels['诊断中心'].winfo_rootx())
                self.assertFalse({'校验','历史记录','查看原文','重投失败件'} & labels.keys())
                self.assertNotIn('检查连接',labels)
                self.assertIn('收信间隔（秒）',labels)
                self.assertIn('控制台',labels)
                tabs=next(x for x in items if isinstance(x,ttk.Notebook))
                positions=[]
                for title,index in [('服务器与 OpenCode',1),('常规与启动',2),('数据存储',3),('关于',4),('邮箱与授权',0)]:
                    nav=next(w for w in items if isinstance(w,ttk.Button) and w.cget('text')==title)
                    nav.invoke();root.update_idletasks()
                    self.assertEqual(tabs.index('current'),index)
                    self.assertEqual(str(nav.cget('style')),'NavActive.TButton')
                    positions.append(labels['保存设置'].winfo_y())
                self.assertEqual(len(set(positions)),1)
                next(w for w in items if isinstance(w,ttk.Button) and w.cget('text')=='常规与启动').invoke()
                root.update_idletasks()
                auto_check=next(w for w in items if isinstance(w,ttk.Checkbutton) and '自动启动' in str(w.cget('text')))
                self.assertNotIn('selected',auto_check.state())
                self.assertIn('disabled' if os.name!='nt' else '!disabled', auto_check.state())
                self.assertIn('进度提醒',labels)
                self.assertIn('仅当前 Windows 用户',labels) if os.name=='nt' else None
                self.assertIn('诊断中心',labels)
                labels['保存设置'].invoke()
                with patch('post.smtp') as smtp, patch('tkinter.messagebox.askyesno',return_value=False) as prompt:
                    labels['诊断中心'].invoke();root.update_idletasks()
                    diag=next(x for x in root.winfo_children() if isinstance(x,tk.Toplevel))
                    actions={str(w.cget('text')):w for w in walk(diag) if isinstance(w,ttk.Button)}
                    self.assertIn('连接检查',actions)
                    detail = actions['详细诊断（10 分钟）']
                    with patch.object(desk, 'DETAIL_MS', 50):
                        detail.invoke()
                        self.assertEqual(detail.cget('text'),'停止详细诊断')
                        root.after(120,root.quit);root.tk.mainloop()
                        self.assertEqual(detail.cget('text'),'详细诊断（10 分钟）')
                    self.assertTrue(actions['校验回复'].instate(['disabled']))
                    self.assertTrue(actions['全链路测试'].instate(['disabled']))
                    address=next(w for w in walk(diag) if isinstance(w,tk.Listbox))
                    self.assertFalse(address.curselection())
                    address.selection_set(0)
                    actions['通信测试'].invoke()
                    self.assertIn(C['allow'][0],str(prompt.call_args))
                    self.assertNotIn(C['allow'][1],str(prompt.call_args))
                    smtp.assert_not_called()
                    prompt.return_value=True
                    with patch('post.inbox') as inbox:
                        actions['通信测试'].invoke()
                        self.assertTrue(actions['通信测试'].instate(['disabled']))
                        root.after(650,root.quit);root.tk.mainloop()
                        smtp.assert_called_once();inbox.assert_not_called()
                        self.assertFalse(actions['通信测试'].instate(['disabled']))
                        self.assertFalse(actions['校验回复'].instate(['disabled']))
                        self.assertIn('待校验',address.get(0))
                        inbox.return_value.__enter__.return_value.uid.return_value=('OK',[b''])
                        actions['校验回复'].invoke()
                        root.after(650,root.quit);root.tk.mainloop()
                        inbox.assert_called_once();smtp.assert_called_once()
                    actions['关闭'].invoke()
                    btn = labels['安全中心']
                    btn.event_generate('<Enter>')
                    btn.event_generate('<ButtonPress-1>', x=6, y=6)
                    root.after(750, root.quit); root.tk.mainloop()
                    btn.event_generate('<ButtonRelease-1>', x=6, y=6)
                    root.update_idletasks()
                    sec=next(x for x in root.winfo_children() if isinstance(x,tk.Toplevel))
                    sectext=' '.join(str(x.cget('text')) for x in walk(sec) if 'text' in x.keys())
                    self.assertIn('① 安全策略',sectext)
                    self.assertIn('② 智能体提示词防护',sectext)
                    self.assertIn('③ 发件人限流',sectext)
                    self.assertIn('④ 邮件加密',sectext)
                    controls = {str(w.cget('text')): w for w in walk(sec) if 'text' in w.keys()}
                    crypto_tab = next(w for w in walk(sec) if isinstance(w,ttk.LabelFrame) and '邮件加密' in w.cget('text'))
                    key_box = next(w for w in walk(crypto_tab) if isinstance(w,ttk.Entry))
                    self.assertEqual((str(key_box.cget('show')),key_box.get()), ('*','test'))
                    sections = next(w for w in walk(sec) if isinstance(w,ttk.Notebook))
                    sections.select(3); root.update()
                    controls['显示口令'].invoke()
                    self.assertEqual(str(key_box.cget('show')), '')
                    sections.select(0); root.update()
                    self.assertEqual(str(key_box.cget('show')), '*')
                    self.assertIn('Tick.indicator', str(ttk.Style(root).layout('TCheckbutton')))
                    self.assertTrue(controls['仅附件加密'].instate(['disabled']))
                    self.assertTrue(controls['附件和正文均加密'].instate(['disabled']))
                    # Even if a platform theme re-enables a radio, it must not
                    # change the draft while the switch is off.
                    controls['仅附件加密'].state(['!disabled'])
                    controls['仅附件加密'].invoke(); root.update_idletasks()
                    self.assertFalse(controls['仅附件加密'].instate(['selected']))
                    self.assertTrue(controls['附件和正文均加密'].instate(['selected']))
                    controls['普通来信也默认加密回信'].invoke()
                    self.assertFalse(controls['仅附件加密'].instate(['disabled']))
                    self.assertTrue(controls['附件和正文均加密'].instate(['selected']))
                    controls['仅附件加密'].invoke()
                    controls['保存'].invoke()
                    self.assertEqual(desk.load(folder/'settings.json')['encrypt_reply'],'仅附件')
                    self.assertEqual(key_box.get(),'test')
                    self.assertNotIn('\"test\"',(folder/'settings.json').read_text(encoding='utf8'))
                    controls['清除已存口令'].invoke()
                    controls['保存'].invoke()
                    cred.assert_any_call('zip/default/' + C['account'], None)
                    self.assertEqual(key_box.get(),'')
                    key_box.insert(0,'new-zip-value')
                    controls['附件和正文均加密'].invoke()
                    controls['保存'].invoke()
                    self.assertEqual(key_box.get(),'new-zip-value')
                    self.assertEqual(desk.load(folder/'settings.json')['encrypt_reply'],'是')
                    self.assertNotIn('new-zip-value',(folder/'settings.json').read_text(encoding='utf8'))
                    controls['普通来信也默认加密回信'].invoke()
                    self.assertTrue(controls['仅附件加密'].instate(['disabled']))
                    self.assertIn('恢复默认',sectext)
                    self.assertLess(abs(sec.winfo_rootx()+sec.winfo_width()/2-root.winfo_rootx()-root.winfo_width()/2), 30)
                    self.assertLess(abs(sec.winfo_rooty()+sec.winfo_height()/2-root.winfo_rooty()-root.winfo_height()/2), 45)
                    self.assertLessEqual(sec.winfo_rooty()+sec.winfo_height(),root.winfo_screenheight())
                    sections=next(w for w in walk(sec) if isinstance(w,ttk.Notebook))
                    self.assertIn('⑤ 跨邮箱续接',sectext)
                    sections.select(4)
                    root.update_idletasks()
                    cross = next(w for w in walk(sec) if isinstance(w,ttk.Checkbutton) and '跨邮箱续接' in w.cget('text'))
                    self.assertFalse(cross.instate(['selected']))
                    cross.invoke()
                    next(w for w in walk(sec) if isinstance(w,ttk.Button) and w.cget('text')=='保存').invoke()
                    self.assertEqual(desk.load(folder/'settings.json')['cross_mail'],'是')
                    cross.invoke()
                    sections.select(2)
                    rate=next(w for w in walk(sec) if isinstance(w,ttk.Entry))
                    rate.delete(0,'end'); rate.insert(0,'99')
                    next(w for w in walk(sec) if isinstance(w,ttk.Button) and w.cget('text')=='取消').invoke()
                    labels['保存设置'].invoke()
                    self.assertEqual(desk.load(folder/'settings.json')['rate_limit_pm'],6)
                    self.assertEqual(desk.load(folder/'settings.json')['cross_mail'],'是')
                self.assertTrue(labels['停止'].instate(['disabled']))
                self.assertNotIn('/', root.title())
                self.assertIn('CodePost 飞笺',root.title())
                self.assertIn('CodePost 飞笺',labels)
                self.assertNotIn('  2.10.0', labels)
                self.assertIn('2.10.0', labels)
                box=next(x for x in items if isinstance(x,ttk.Entry) and str(x.cget('show'))=='*')
                self.assertEqual(box.get(),'')
                selector=next(x for x in items if isinstance(x,ttk.Combobox) and x.get()=='任务日志')
                selector.current(1);selector.event_generate('<<ComboboxSelected>>');root.update()
                start_button=next(x for x in items if isinstance(x,ttk.Button) and x.cget('text')=='启动')
                log=next(x for x in items if isinstance(x,tk.Text) and getattr(x,'log_view',None)=='history')
                before=log.get('1.0','end');self.assertIn('已保存',before)
                log.insert('end','bad');self.assertEqual(log.get('1.0','end'),before)
                labels['保存设置'].invoke();cred.assert_any_call(C['account'],'')
                box.insert(0,'abc');labels['保存设置'].invoke();cred.assert_any_call(C['account'],'abc')
                self.assertEqual(box.get(),'');self.assertTrue(labels['******'].place_info())
                self.assertLess(abs(root.winfo_x()+root.winfo_width()/2-root.winfo_screenwidth()/2),60)
                print('Window',root.winfo_geometry(),'screen',root.winfo_screenwidth(),root.winfo_screenheight())
                import post
                from contextlib import closing
                from test_post import mail
                with closing(post.open_db(folder/'queue.db')) as db, db:
                    post.enqueue(db,mail('retry-test'),desk.load(folder/'settings.json'))
                    db.execute("UPDATE jobs SET result='答复',delivery='投递失败',state='已有答复'")
                    number=db.execute('SELECT rowid FROM jobs').fetchone()[0]
                root.focus_force(); root.update()
                with patch('tkinter.simpledialog.askinteger',return_value=number), patch('tkinter.messagebox.askyesno',side_effect=[False,True]) as confirm, patch('tkinter.messagebox.showerror') as error:
                    for expected in ('投递失败','待投递'):
                        root.event_generate('<Control-Shift-R>');root.update()
                        with closing(post.open_db(folder/'queue.db')) as db:
                            self.assertEqual(db.execute('SELECT delivery FROM jobs').fetchone()[0],expected)
                    self.assertEqual(confirm.call_count,2)
                    error.assert_not_called()
                self.assertIn('清屏',labels)
                before_clear=log.get('1.0','end')
                self.assertIn('已保存',before_clear)
                labels['清屏'].invoke()
                cleared=log.get('1.0','end')
                self.assertIn('已清屏',cleared)
                self.assertNotIn('已保存',cleared)
                actions_log = ''.join(audit.log_path(folder,kind).read_text(encoding='utf8') for kind in ('task','system'))
                for label in ('已保存','帮助','跨邮箱续接','清除已存口令','取消','安全中心','重投'):
                    self.assertIn(label,actions_log)
                self.assertNotIn('new-zip-value',actions_log)
                audit.log(folder,'后台','清屏后的新日志')
                root.after(800,root.quit);root.tk.mainloop()
                after=log.get('1.0','end')
                self.assertIn('清屏后的新日志',after)
                self.assertNotIn('已保存',after)
                self.assertFalse((folder/'stop').exists())
                root.tk.call(root.protocol('WM_DELETE_WINDOW'));self.assertEqual(root.state(),'withdrawn')
                self.assertFalse((folder/'stop').exists())
                tray.events.append('show');root.after(450,root.quit);root.tk.mainloop()
                self.assertNotEqual(root.state(),'withdrawn')
                menu=next(w for w in root.winfo_children() if isinstance(w,tk.Menu))
                self.assertEqual(menu.entrycget('end','label'),'退出（停止后台）')
                menu.invoke('end');root.update_idletasks()
                self.assertTrue((folder/'stop').exists())
            tray=Mock();tray.events=[];tray.available=True;tray.secondary=False
            with patch.dict(os.environ, {'CODEPOST_PROFILE_DIR': str(Path(t)/'profile')}), patch.object(desk,'home',folder),patch.object(desk,'credential',return_value='test') as cred,patch.object(tk.Tk,'mainloop',inspect),patch('tray.Tray',return_value=tray,create=True):
                desk.gui()
    @unittest.skipUnless(os.environ.get('CODEPOST_GUI_TEST'), 'requires graphical desktop')
    def test_changelog_window_style(self):
        import tkinter as tk
        from tkinter import ttk
        def walk(w):
            yield w
            for child in w.winfo_children():
                yield from walk(child)
        with tempfile.TemporaryDirectory() as t:
            folder = Path(t) / 'data'; folder.mkdir()
            desk.save(folder / 'settings.json', dict(C, workspace=str(Path(t) / 'work')))
            def inspect(root):
                root.update_idletasks()
                labels = {str(x.cget('text')): x for x in walk(root) if 'text' in x.keys()}
                panel = labels['选择目录'].master
                tabs = panel.master
                tabs.select(panel); root.update_idletasks()
                hints = [w for w in panel.winfo_children() if w.winfo_class() == 'TLabel']
                self.assertEqual(len(hints), 6)
                self.assertEqual(len({w.winfo_x() for w in hints}), 1)
                self.assertTrue(all(w.winfo_reqwidth() <= w.winfo_width() for w in hints))
                self.assertEqual(labels['选择程序'].winfo_x(), labels['选择目录'].winfo_x())
                self.assertEqual(labels['选择程序'].winfo_width(), labels['选择目录'].winfo_width())
                self.assertIn('2.10.0', labels)
                about_text = next(w for w in walk(root) if getattr(w, 'log_view', None) == 'about_changelog')
                current = about_text.get('1.0', 'end')
                self.assertIn('● 新增', current)
                self.assertIn('● 改进', current)
                self.assertNotIn('● 修复', current)
                self.assertIn('•  ', current)
                self.assertEqual(root.title(), 'CodePost 飞笺')
                next(w for w in walk(root) if isinstance(w, ttk.Button) and w.cget('text') == '关于').invoke()
                root.update_idletasks()
                next(w for w in walk(root) if isinstance(w, ttk.Button) and w.cget('text') == '更多往期版本').invoke()
                root.update_idletasks()
                win = next(x for x in root.winfo_children() if isinstance(x, tk.Toplevel))
                notes = next(x for x in walk(win) if isinstance(x, tk.Text))
                versions = next(x for x in walk(win) if isinstance(x, tk.Listbox))
                listed = list(versions.get(0, 'end'))
                self.assertTrue(listed[0].startswith('2.9.0'))
                self.assertTrue(any(x.startswith('2.5.1') for x in listed))
                self.assertTrue(any(x.startswith('1.10.0') for x in listed))
                self.assertFalse(any(x.startswith('2.10.0') for x in listed))
                index = next(i for i, x in enumerate(listed) if x.startswith('1.10.0'))
                versions.selection_clear(0, 'end'); versions.selection_set(index)
                versions.event_generate('<<ListboxSelect>>'); root.update_idletasks()
                text = notes.get('1.0', 'end')
                self.assertIn('1.10.0', text)
                self.assertIn('•  ', text)
                self.assertNotIn('**', text)
                self.assertNotIn('`', text)
                self.assertNotIn('[Keep a Changelog](', text)
                self.assertGreater(root.winfo_pixels(notes.tag_cget('item', 'lmargin2')),
                                   root.winfo_pixels(notes.tag_cget('item', 'lmargin1')))
                self.assertIn('bold', notes.tag_cget('heading', 'font'))
                self.assertLess(abs(win.winfo_rootx() + win.winfo_width() / 2 - root.winfo_rootx() - root.winfo_width() / 2), 30)
                self.assertLess(abs(win.winfo_rooty() + win.winfo_height() / 2 - root.winfo_rooty() - root.winfo_height() / 2), 45)
                self.assertLessEqual(win.winfo_rooty() + win.winfo_height(), root.winfo_screenheight())
                win.destroy()
                root.tk.call(root.protocol('WM_DELETE_WINDOW')); root.update()
            tray = Mock(); tray.events = []; tray.available = True; tray.secondary = False
            with patch.dict(os.environ, {'CODEPOST_PROFILE_DIR': str(Path(t) / 'profile')}), \
                 patch.object(desk, 'home', folder), patch.object(tk.Tk, 'mainloop', inspect), \
                 patch('tray.Tray', return_value=tray, create=True), \
                 patch.object(desk, 'credential', return_value='test'):
                desk.gui()

    @unittest.skipUnless(os.environ.get('CODEPOST_GUI_TEST'), 'requires graphical desktop')
    def test_log_layout_and_required_key(self):
        import tkinter as tk
        from tkinter import ttk
        def walk(w):
            yield w
            for child in w.winfo_children():
                yield from walk(child)
        with tempfile.TemporaryDirectory() as t:
            folder = Path(t) / 'data'; folder.mkdir()
            desk.save(folder / 'settings.json', dict(C, workspace=str(Path(t) / 'work')))
            audit.log(folder, '设置', '初始日志')
            def inspect(root):
                root.update_idletasks()
                items = list(walk(root))
                labels = {str(x.cget('text')): x for x in items if 'text' in x.keys()}
                selector=next(x for x in items if isinstance(x,ttk.Combobox) and x.get()=='任务日志')
                selector.current(1);selector.event_generate('<<ComboboxSelected>>');root.update()
                start_button = next(x for x in items if isinstance(x, ttk.Button) and x.cget('text') == '启动')
                key_entry = next(x for x in items if isinstance(x, ttk.Entry) and x.get() == C['key'])
                key_entry.delete(0, 'end')
                labels['保存设置'].invoke()
                root.update_idletasks()
                self.assertEqual(desk.load(folder / 'settings.json')['key'], C['key'])
                self.assertIn('主题标记', desk.log_text(folder,'system'))
                with patch.object(desk.subprocess, 'Popen') as popen:
                    start_button.invoke()
                    root.update_idletasks()
                    popen.assert_not_called()
                key_entry.insert(0, C['key'])
                labels['保存设置'].invoke()
                root.update_idletasks()
                log = next(x for x in items if isinstance(x, tk.Text) and getattr(x, 'log_view', None) == 'history')
                controls = [labels[k] for k in ('保存设置','从历史版本加载','控制台','诊断中心','安全中心','停止')] + [start_button]
                self.assertFalse({'更多 ▾','失败件列表','失败件重投…','打开日志文件'} & labels.keys())
                self.assertIn('清屏', labels)
                self.assertIs(start_button.master,labels['停止'].master)
                self.assertIsNot(start_button.master,labels['保存设置'].master)
                self.assertTrue(all(b.winfo_ismapped() for b in controls))
                self.assertGreater(log.winfo_rooty(), max(b.winfo_rooty() for b in controls))
                def heights():
                    return root.winfo_height(), log.winfo_height()
                initial = heights()
                self.assertIn(int(log['height']), range(10, 13))
                line = log.dlineinfo('1.0')[3]
                self.assertGreaterEqual(initial[1], line * 10, (initial, line, log.cget("height"), root.winfo_reqheight(), root.minsize()))
                self.assertLess(initial[1], line * 13)
                for i in range(25):
                    audit.log(folder, '后台', f'增长日志-{i}')
                root.after(800, root.quit); root.tk.mainloop()
                self.assertEqual(heights(), initial)
                # Make room even on screens where Tk caps the starting height.
                root.geometry(f'{root.winfo_width()}x{initial[0]-60}')
                root.update()
                smaller = heights()
                root.geometry(f'{root.winfo_width()}x{initial[0]}')
                root.update()
                manual = heights()
                self.assertGreater(manual[1], smaller[1])
                for kind in (0, 1):
                    selector.current(kind)
                    selector.event_generate('<<ComboboxSelected>>')
                    root.update()
                    self.assertEqual(heights(), manual)
                for i in range(100):
                    audit.log(folder, '后台', f'封顶日志-{i}')
                root.after(800, root.quit); root.tk.mainloop()
                self.assertEqual(heights(), manual)
                labels['清屏'].invoke()
                root.update_idletasks()
                shown = log.get('1.0', 'end')
                self.assertIn('已清屏', shown)
                self.assertEqual(heights(), manual)
                self.assertNotIn('增长日志', shown)
                self.assertIn('增长日志-0', audit.log_path(folder).read_text(encoding='utf8'))
                audit.log(folder, '后台', '清屏后的新日志')
                root.after(800, root.quit); root.tk.mainloop()
                shown = log.get('1.0', 'end')
                self.assertIn('清屏后的新日志', shown)
                self.assertNotIn('增长日志-0', shown)
                self.assertEqual(heights(), manual)
                self.assertNotIn('封顶日志', shown)
            tray = Mock(); tray.events = []; tray.available = True; tray.secondary = False
            with patch.dict(os.environ, {'CODEPOST_PROFILE_DIR': str(Path(t)/'profile')}), patch.object(desk, 'home', folder), patch.object(desk, 'credential', return_value='test'), \
                 patch.object(tk.Tk, 'mainloop', inspect), patch('tray.Tray', return_value=tray, create=True):
                desk.gui()

    @unittest.skipUnless(os.environ.get('CODEPOST_GUI_TEST'), 'requires graphical desktop')
    def test_upgrade_profile_and_history_gui(self):
        import tkinter as tk
        from tkinter import ttk
        def walk(w):
            yield w
            for child in w.winfo_children():
                yield from walk(child)
        with tempfile.TemporaryDirectory() as t:
            base = Path(t)
            folder = base / 'data'
            folder.mkdir()
            profile = base / 'profile'
            old = base / 'CodePost-0.7.0'
            (old / 'data').mkdir(parents=True)
            shared_cfg = dict(C, key='[NEW]', workspace=str(base / 'work-new'), poll_seconds=47, mail_limit_mb=20)
            old_cfg = dict(C, account='old@example.org', allow=['old@example.org'], key='[OLD]',
                           workspace=str(base / 'work-old'), progress_notice='5和30分钟', poll_seconds=61, mail_limit_mb=20)
            with patch.dict(os.environ, {'CODEPOST_PROFILE_DIR': str(profile)}):
                desk.save_profile(shared_cfg)
                desk.save(old / 'data' / 'settings.json', old_cfg)
                def inspect(root):
                    root.update_idletasks()
                    items = list(walk(root))
                    labels = {str(x.cget('text')): x for x in items if 'text' in x.keys()}
                    self.assertIn('从历史版本加载', labels)
                    entries = {x.get() for x in items if isinstance(x, ttk.Entry)}
                    self.assertIn('[NEW]', entries)
                    self.assertIn('bot@example.org', entries)
                    texts = []
                    for w in items:
                        if 'textvariable' in w.keys():
                            var = str(w.cget('textvariable'))
                            if var:
                                texts.append(str(root.getvar(var)))
                    self.assertIn('已载入上次保存的配置', '\n'.join(texts))
                    self.assertIn(str(profile / 'settings.json'), '\n'.join(texts))
                    self.assertIn('旧版安装目录', '\n'.join(labels))
                    with patch('tkinter.filedialog.askdirectory', return_value=str(base)) as picker, \
                         patch('tkinter.messagebox.showwarning') as warning:
                        labels['从历史版本加载'].invoke()
                        self.assertIn('旧版安装目录', picker.call_args.kwargs['title'])
                        self.assertIn('settings.json', picker.call_args.kwargs['title'])
                        reason = warning.call_args.args[1]
                        for part in (str(base / 'data' / 'settings.json'), str(base / 'settings.json'), '上一层', '下一层'):
                            self.assertIn(part, reason)
                    with patch('tkinter.filedialog.askdirectory', return_value=str(old)):
                        labels['从历史版本加载'].invoke()
                    root.update_idletasks()
                    entries = {x.get() for x in items if isinstance(x, ttk.Entry)}
                    self.assertIn('[OLD]', entries)
                    notice = next(x for x in items if isinstance(x, ttk.Combobox) and x.get() == '5和30分钟')
                    self.assertEqual(tuple(notice['values']), ('关闭', '5分钟', '5和30分钟'))
                    self.assertIn('编号、阶段、耗时和上限', '\n'.join(labels))
                    notice.current(1)
                    self.assertIn('old@example.org', entries)
                    self.assertFalse((folder / 'settings.json').exists())
                    self.assertEqual(desk.load(profile / 'settings.json')['key'], '[NEW]')
                    self.assertIn('只填表、不含密码，不导入历史记录', '\n'.join(
                        str(root.getvar(str(x.cget('textvariable'))))
                        for x in items if 'textvariable' in x.keys() and str(x.cget('textvariable'))))
                    pw = next(x for x in items if isinstance(x, ttk.Entry) and str(x.cget('show')) == '*')
                    self.assertEqual(pw.get(), '')
                    self.assertEqual(desk.load(old / 'data' / 'settings.json'), dict(old_cfg, concurrency='3', timeout_minutes='60', guard_words='', guard_prompt=guard.DEFAULT_PROMPT, rate_limit_pm=6, autostart='否', autostart_keep=''))
                    labels['保存设置'].invoke()
                    root.update_idletasks()
                    saved = desk.load(folder / 'settings.json')
                    self.assertEqual(saved['progress_notice'], '5分钟')
                    self.assertEqual(saved['key'], '[OLD]')
                    self.assertEqual(saved['account'], 'old@example.org')
                    self.assertEqual(saved['allow'], ['old@example.org'])
                    self.assertEqual(saved['poll_seconds'], 61)
                    self.assertEqual(saved['workspace'], old_cfg['workspace'])
                    self.assertEqual(saved, desk.load(profile / 'settings.json'))
                tray = Mock(); tray.events = []; tray.available = True; tray.secondary = False
                with patch.object(desk, 'home', folder), patch.object(desk, 'credential', return_value='test'), \
                     patch.object(tk.Tk, 'mainloop', inspect), patch('tray.Tray', return_value=tray, create=True):
                    desk.gui()

    @unittest.skipUnless(os.environ.get('CODEPOST_GUI_TEST'), 'requires graphical desktop')
    def test_diagnostics_lanes_independent(self):
        import tkinter as tk
        from tkinter import ttk
        import diagnostics
        def walk(w):
            yield w
            for child in w.winfo_children():
                yield from walk(child)
        mail_started = threading.Event(); conn_started = threading.Event(); full_started = threading.Event()
        mail_release = threading.Event(); conn_release = threading.Event(); full_release = threading.Event()
        def fake_conn(c, pw, api, emit):
            emit('IMAP', '通过', 'INFO')
            conn_started.set(); conn_release.wait(5)
        def fake_run(c, pw, targets, full, service, emit, cancel, store=None):
            if full:
                emit('全链路', '测试开始', 'INFO')
                full_started.set(); full_release.wait(5)
            else:
                emit('通信', '测试开始', 'INFO')
                mail_started.set(); mail_release.wait(5)
        with tempfile.TemporaryDirectory() as t:
            folder = Path(t) / 'data'; folder.mkdir()
            cfg = dict(C, allow=[C['account'], C['allow'][0]], workspace=str(Path(t) / 'work'))
            desk.save(folder / 'settings.json', cfg)
            def inspect(root):
                root.update_idletasks()
                labels = {str(x.cget('text')): x for x in walk(root) if 'text' in x.keys()}
                labels['保存设置'].invoke(); root.update_idletasks()
                labels['诊断中心'].invoke(); root.update_idletasks()
                win = next(x for x in root.winfo_children() if isinstance(x, tk.Toplevel))
                actions = {str(w.cget('text')): w for w in walk(win) if isinstance(w, ttk.Button)}
                address = next(w for w in walk(win) if isinstance(w, tk.Listbox))
                address.selection_set(1)
                actions['通信测试'].invoke()
                self.assertTrue(mail_started.wait(2))
                self.assertTrue(actions['通信测试'].instate(['disabled']))
                self.assertFalse(actions['连接检查'].instate(['disabled']))
                self.assertFalse(actions['全链路测试'].instate(['disabled']))
                self.assertTrue(actions['取消等待（邮箱）'].instate(['!disabled']))
                self.assertTrue(actions['取消等待（全链路）'].instate(['disabled']))
                actions['连接检查'].invoke()
                self.assertTrue(conn_started.wait(2))
                self.assertTrue(actions['连接检查'].instate(['disabled']))
                self.assertFalse(actions['全链路测试'].instate(['disabled']))
                actions['全链路测试'].invoke()
                self.assertTrue(full_started.wait(2))
                self.assertTrue(actions['全链路测试'].instate(['disabled']))
                self.assertTrue(actions['取消等待（全链路）'].instate(['!disabled']))
                self.assertTrue(actions['关闭'].instate(['disabled']))
                for lane in ('mail', 'conn', 'full'):
                    self.assertTrue(win.lane_status[lane].get().startswith('执行中'))
                mail_release.set(); conn_release.set(); full_release.set()
                deadline = time.time() + 3
                while time.time() < deadline:
                    root.update()
                    if not actions['关闭'].instate(['disabled']):
                        break
                    time.sleep(0.05)
                self.assertFalse(actions['关闭'].instate(['disabled']))
                self.assertFalse(actions['连接检查'].instate(['disabled']))
                self.assertFalse(actions['通信测试'].instate(['disabled']))
                self.assertFalse(actions['全链路测试'].instate(['disabled']))
                for lane in ('mail', 'conn', 'full'):
                    self.assertFalse(win.lane_status[lane].get().startswith('执行中'))
                actions['关闭'].invoke()
            tray = Mock(); tray.events = []; tray.available = True; tray.secondary = False
            with patch.dict(os.environ, {'CODEPOST_PROFILE_DIR': str(Path(t)/'profile')}), patch.object(desk, 'home', folder), patch.object(desk, 'credential', return_value='test'), \
                 patch.object(tk.Tk, 'mainloop', inspect), patch('tray.Tray', return_value=tray, create=True), patch('desk.checks.run', side_effect=fake_conn), \
                 patch.object(diagnostics, 'run', side_effect=fake_run), patch.object(desk, 'service'), \
                 patch('tkinter.messagebox.askyesno', return_value=True):
                try:
                    desk.gui()
                finally:
                    mail_release.set(); conn_release.set(); full_release.set()
    @unittest.skipUnless(os.environ.get('CODEPOST_GUI_TEST'), 'requires graphical desktop')
    def test_capacity_pause_prompt(self):
        import tkinter as tk
        from tkinter import ttk
        from contextlib import contextmanager
        @contextmanager
        def held_lock():
            yield False
        def walk(w):
            yield w
            for child in w.winfo_children():
                yield from walk(child)
        with tempfile.TemporaryDirectory() as t:
            folder = Path(t) / 'data'; folder.mkdir()
            desk.save(folder / 'settings.json', dict(C, workspace=str(Path(t) / 'work'), rate_limit_pm=17, cross_mail='是', encrypt_reply='仅附件'))
            (folder / 'status.txt').write_text(
                'PID 1 · 暂停收信 · 主库 queue.db 达到 512 MiB 容量阈值（当前 512.0 MiB）；请点「停止」后备份整个 data，按使用手册第 7 节处理，不要删除 queue.db',
                encoding='utf8')
            def inspect(root):
                root.update_idletasks()
                texts = []
                for w in walk(root):
                    if 'text' in w.keys():
                        texts.append(str(w.cget('text')))
                    if 'textvariable' in w.keys():
                        var = str(w.cget('textvariable'))
                        if var:
                            texts.append(str(root.getvar(var)))
                joined = '\n'.join(texts)
                self.assertIn('收信暂停', joined)
                self.assertIn('数据存储 → 清理主库', joined)
                self.assertIn('不要删除 queue.db', joined)
                buttons = {str(w.cget('text')): w for w in walk(root) if isinstance(w, ttk.Button)}
                self.assertTrue(buttons['清理主库'].instate(['disabled']))
                self.assertTrue(buttons['停止'].instate(['!disabled']))
                self.assertTrue(buttons['安全中心'].instate(['!disabled']))
                buttons['安全中心'].invoke()
                root.update_idletasks()
                win = next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel))
                import gc
                gc.collect()
                tabs=next(w for w in walk(win) if isinstance(w,ttk.Notebook))
                tabs.select(3)
                root.update_idletasks()
                field=next(w for w in walk(win) if isinstance(w,ttk.Entry) and int(w.cget('width'))==30)
                self.assertEqual(field.get(),'test')
                self.assertEqual(next(w.get() for w in walk(win) if isinstance(w,ttk.Entry) and int(w.cget('width'))==6),'17')
                selected=[w.cget('text') for w in walk(win) if isinstance(w,(ttk.Checkbutton,ttk.Radiobutton)) and w.instate(['selected'])]
                self.assertIn('仅附件加密',selected)
                self.assertIn('普通来信也默认加密回信',selected)
                self.assertTrue(any('跨邮箱续接' in label for label in selected))
                self.assertEqual(str(field.cget('show')),'*')
                root.update()
                reveal = next(w for w in walk(win) if isinstance(w,ttk.Button) and w.cget('text')=='显示口令')
                with patch.object(desk, 'KEY_VISIBLE_MS', 25):
                    reveal.invoke()
                    self.assertEqual(str(field.cget('show')),'')
                    root.after(100,root.quit);root.tk.mainloop()
                self.assertEqual(str(field.cget('show')),'*')
                field.delete(0,'end')
                self.assertEqual(field.get(),'test')
                self.assertIn('只读',win.title())
                for widget in walk(win):
                    if isinstance(widget,tk.Text): self.assertEqual(str(widget.cget('state')),'disabled')
                    if isinstance(widget,(ttk.Checkbutton,ttk.Radiobutton)): self.assertTrue(widget.instate(['disabled']))
                    if isinstance(widget,ttk.Entry): self.assertTrue(widget.instate(['readonly']))
                    if isinstance(widget,ttk.Button) and widget.cget('text') in ('保存','恢复默认'):
                        self.assertTrue(widget.instate(['disabled']))
                win.destroy()
                for error, label in [(ValueError(), '未设置'), (OSError(), '读取失败')]:
                    with patch.object(desk,'credential',side_effect=error):
                        buttons['安全中心'].invoke()
                        dialog=next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel))
                        entry=next(w for w in walk(dialog) if isinstance(w,ttk.Entry) and int(w.cget('width'))==30)
                        self.assertIn(label,entry.get())
                        dialog.destroy()
                self.assertIn('收信暂停', buttons)
                self.assertTrue(buttons['收信暂停'].instate(['disabled']))
            tray = Mock(); tray.events = []; tray.available = True; tray.secondary = False
            with patch.dict(os.environ, {'CODEPOST_PROFILE_DIR': str(Path(t)/'profile')}), patch.object(desk, 'home', folder), patch.object(desk, 'credential', return_value='test'), \
                 patch.object(tk.Tk, 'mainloop', inspect), patch('tray.Tray', return_value=tray, create=True), patch.object(desk, 'lock', held_lock):
                desk.gui()