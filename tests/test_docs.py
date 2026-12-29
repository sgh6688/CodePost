import re
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / 'docs'


def read(path):
    return path.read_text(encoding='utf-8')


def cases(section):
    numbers = []
    for start, end in re.findall(r'^(?:\| |- )A(\d+)(?:–A(\d+))?', section, re.M):
        numbers.extend(range(int(start), int(end or start) + 1))
    return numbers


class Documentation(unittest.TestCase):
    def test_material_contract(self):
        design = read(DOCS / '技术设计说明.md')
        for word in ('R106', 'A166', '`inferred`', '_selection_limit'):
            self.assertTrue(word in design, word)
        for obsolete in ('至少共享一个 2 字中文词', '仅用于返回对应阶段的指引而不执行'):
            self.assertFalse(obsolete in design, obsolete)
        self.assertTrue('V7.pptx' in read(DOCS / '使用手册.md'))

    def test_readme_is_not_a_changelog(self):
        intro = read(ROOT / 'README.md')
        self.assertFalse(re.search(r'^#+ +v?\d+\.\d+\.\d+', intro, re.M))
        self.assertIn('](CHANGELOG.md)', intro)

    def test_local_links(self):
        self.assertFalse((ROOT / '文档').exists())
        for name in ('使用手册', '技术设计说明', '需求规格说明', '验证与验收记录'):
            self.assertTrue((DOCS / (name + '.md')).is_file(), name)
        for path in [*ROOT.glob('*.md'), *DOCS.glob('*.md')]:
            text = read(path)
            self.assertNotIn('文档/', text, path.name)
            for href in re.findall(r'\]\(([^)]+)\)', text):
                url = urlsplit(href)
                if url.scheme:
                    continue
                target = path.parent / unquote(url.path) if url.path else path
                self.assertTrue(target.is_file(), (path.name, href))
                if url.fragment:
                    headings = re.findall(r'^#+ (.+)$', read(target), re.M)
                    anchors = [re.sub(r'[^\w -]', '', h.lower()).replace(' ', '-') for h in headings]
                    self.assertIn(unquote(url.fragment), anchors, path.name)
        self.assertIn('v3.0.4', read(ROOT / 'README.md'))
        self.assertIn('## [2.8.0] - 2026-12-24', read(ROOT / 'CHANGELOG.md'))
        for name in ('使用手册', '技术设计说明', '需求规格说明', '验证与验收记录'):
            self.assertIn('**产品版本：3.0.4**', read(DOCS / (name + '.md')), name)
        self.assertIn('CodePost-3.0.4.zip', read(DOCS / '使用手册.md'))
        for name in ('README.md', '使用手册.md', '技术设计说明.md'):
            path = ROOT / name if name == 'README.md' else DOCS / name
            self.assertNotIn('2.0.0', read(path), name)

    def test_in_place_cleanup(self):
        manual = read(DOCS / '使用手册.md').split('#### 7.2 清理主库')[1].split('\n##')[0]
        for phrase in ('自动停止后台', '位置不变', '无需选择文件夹', '回退旧版'):
            self.assertIn(phrase, manual)
        self.assertNotIn('CodePost-New', manual)
        design = read(DOCS / '技术设计说明.md')
        for term in ('R109', 'A169', '.codepost', 'before.db', 'staging', 'swapping', 'os.replace'):
            self.assertTrue(term in design, term)
        self.assertIn('| 3.0.4 | 当前版本 |', read(ROOT / 'SECURITY.md'))
        self.assertIn('CodePost-3.0.4.zip', design)

    def test_relink_recovery_contract(self):
        for name in ('使用手册', '技术设计说明', '需求规格说明', '验证与验收记录'):
            text = read(DOCS / (name + '.md'))
            for term in ('选择现有数据目录', 'desktop.lock', 'settings.json'):
                self.assertIn(term, text, name)
        spec = read(DOCS / '需求规格说明.md')
        self.assertIn('R114（A174）', spec)
        self.assertIn('| A174 | R114 · ', read(DOCS / '验证与验收记录.md'))

    def test_outgoing_security_contract(self):
        for name in ('使用手册', '技术设计说明', '需求规格说明', '验证与验收记录'):
            text = read(DOCS / (name + '.md'))
            for term in ('国密', '机密', '秘密', '商密', '绝密', '10 秒', '纯文本', '自启动'):
                self.assertIn(term, text, (name, term))
        spec = read(DOCS / '需求规格说明.md')
        matrix = read(DOCS / '验证与验收记录.md')
        for number in range(115, 118):
            self.assertIn(f'R{number}（A{number + 60}）', spec)
            self.assertIn(f'| A{number + 60} | R{number} · #45 ', matrix)

    def test_selected_logs(self):
        for name in ('使用手册', '技术设计说明', '需求规格说明'):
            text = read(DOCS / (name + '.md'))
            for term in ('迁移数据', '清理主库', '清理恢复', '导出所选日志', '关键词',
                         '起止日期', '任务编号', '级别', 'UTF-8', '.txt', '每行一条'):
                self.assertIn(term, text, name)
            for obsolete in ('导出诊断 JSON', '导出合并两类日志', '合并任务和系统两类留存日志'):
                self.assertNotIn(obsolete, text, name)

    def test_static_console_contract(self):
        for path in [ROOT / 'README.md', ROOT / 'SECURITY.md', *(DOCS / (name + '.md') for name in
                     ('使用手册', '技术设计说明', '需求规格说明', '验证与验收记录'))]:
            text = read(path)
            self.assertNotIn('未发布源码', text)
            for term in ('3.0.4', 'console/'):
                self.assertTrue(term in text, (path.name, term))
        design = read(DOCS / '技术设计说明.md')
        for term in ('R113', 'A173', '/<ticket>/index.html', 'GET view?page=N',
                     'console/index.html', 'style.css', 'app.js', '127.0.0.1'):
            self.assertTrue(term in design, term)

    def test_no_periodic_console_publication(self):
        for name in ('desk.py', 'console/index.html', 'console/app.js'):
            self.assertNotIn('快照', read(ROOT / name), name)
        for name in ('desk.py', 'audit.py'):
            self.assertNotIn('publish_console', read(ROOT / name), name)

    def test_release_sections(self):
        changelog = read(ROOT / 'CHANGELOG.md')
        self.assertNotIn('## 未发布', changelog.split('\n## [', 1)[0])
        versions = [tuple(map(int, v.split('.'))) for v in
                    re.findall(r'^## \[(\d+\.\d+\.\d+)\]', changelog, re.M)]
        self.assertEqual(versions[0], (3, 0, 4))
        self.assertEqual(versions, sorted(set(versions), reverse=True))
        entries = changelog.split('\n## [')[1:]
        self.assertTrue(entries)
        for entry in entries:
            header, body = entry.split('\n', 1)
            self.assertRegex(body.strip(), r'^### (新增|改进|修复)\n\n- ', header)
            self.assertNotIn('- **', body, header)

    def test_console_301_contract(self):
        spec = read(DOCS / '需求规格说明.md')
        design = read(DOCS / '技术设计说明.md')
        matrix = read(DOCS / '验证与验收记录.md')
        for rule, case in ((126, 186), (127, 187), (128, 188), (129, 189)):
            self.assertIn(f'R{rule}（A{case}）', spec)
            self.assertIn(f'| A{case} | R{rule} · ', matrix)
        for term in ('audit.live_facts(folder, viewer=None, revision=None)',
                     'unchanged', 'revision', '跨日', '数据库替换', '只读', '不改 schema'):
            self.assertIn(term, design)
        self.assertIn('Windows 待验', matrix)
        for name in ('README.md', '使用手册.md'):
            text = read(ROOT / name if name == 'README.md' else DOCS / name)
            self.assertIn('不再提供发件人筛选', text)

    def test_current_contracts_do_not_retain_superseded_behaviors(self):
        spec = read(DOCS / '需求规格说明.md')
        design = read(DOCS / '技术设计说明.md')
        record = read(DOCS / '验证与验收记录.md')
        matrix = record.split('## 2. 按需求编号追溯')[1].split('## 3.')[0]
        # Scope assertions to current contracts; historical evidence is not rewritten.
        for text, obsolete in (
            (spec, '两个授权用户分别发送'),
            (spec, '其他邮箱发完即返回'),
            (spec, '按发件人切换，原会话轮次'),
            (spec, '导出与复制诊断仍无主题、地址、路径'),
            (design, 'diagnostics.run / verify →'),
            (design, '`verify` 复核授权'),
            (design, '清屏操作本身留痕'),
            (matrix, '`test_manual_repeat`'),
            (matrix, '日志库异常降级、状态/预检、适配器与遗留输入均不泄露主题'),
        ):
            with self.subTest(obsolete=obsolete):
                self.assertNotIn(obsolete, text)
        for number in (127, 187):
            line = next(line for line in spec.splitlines()
                        if line.startswith(f'- R{number}（') or line.startswith(f'- A{number} '))
            for term in ('7/30', '时钟回拨'):
                with self.subTest(number=number, term=term):
                    self.assertIn(term, line)
        for text in (spec, design, matrix):
            with self.subTest(contract='log layers', text=text[:20]):
                self.assertIn('控制台仍', text)
                self.assertIn('diagCat', text)
                self.assertIn('exportKind', text)
        for text in (spec, design, matrix):
            for term in ('隐私切换', '诊断清屏', '主日志清屏'):
                self.assertIn(term, text)
        for old in ('名单隔离', '未授权禁用', '导出白名单', '无原始详情',
                    '本版尚未公开发布'):
            self.assertNotIn(old, matrix)
        a176 = next(line for line in spec.splitlines() if line.startswith('- A176 '))
        self.assertIn('R125', a176)
        self.assertIn('废止', a176)
        install210 = design.split('### 2.10.0 安装与打包说明')[1].split('### 2.9.0')[0]
        self.assertIn('CodePost-2.10.0/', install210)
        self.assertNotIn('CodePost-3.0.0/', install210)

    def test_user_docs_match_current_single_mailbox_controls(self):
        manual = read(DOCS / '使用手册.md')
        security = read(ROOT / 'SECURITY.md')
        readme = read(ROOT / 'README.md')
        for text in (manual, security, readme):
            self.assertNotIn('不含原始详情', text)
            self.assertIn('受控', text)
        self.assertIn('导出以独立的「导出范围」为准', manual)
        self.assertIn('桌面普通字段编辑', manual)
        self.assertIn('外发检查（固定）', manual)
        self.assertIn('修改后，自己发送任务时请使用新标记', manual)
        self.assertIn('回复飞笺上一封答复', readme)
        for old in ('名单行号', '同一会话即使换邮箱', '「检查连接」', '「会话管理」'):
            self.assertNotIn(old, manual)

    def test_traceability(self):
        spec = read(DOCS / '需求规格说明.md')
        matrix = read(DOCS / '验证与验收记录.md').split('## 2. 按需求编号追溯')[1].split('## 3.')[0]
        rules, acceptance = spec.split('## 11. 验收用例')
        ids = re.findall(r'^(?:\| |\*\*|- (?:\*\*)?|### )R(\d+)(?![\d–])', rules, re.M)
        self.assertEqual(list(map(int, ids)), list(range(1, 131)))
        self.assertEqual(cases(acceptance), list(range(1, 191)))
        self.assertEqual(cases(matrix), cases(acceptance))
        for number in range(66, 131):
            self.assertIn(f'R{number}（A{number + 60}）', rules)
        for r, issue in enumerate([21, 22, 24, 25, 34, 35, 36, 37, 38, 39, 40], 89):
            self.assertIn(f'| A{r+60} | R{r} · #{issue} ', matrix)
        for r, issue in enumerate((27, 28, 29), 102):
            self.assertIn(f'| A{r+60} | R{r} · #{issue} ', matrix)
        self.assertIn('| A169 | R109 · #43 ', matrix)
        self.assertIn('| A170 | R110 · ', matrix)
        self.assertIn('| A171 | R111 · ', matrix)
        self.assertIn('| A172 | R112 · ', matrix)
        self.assertIn('| A173 | R113 · #44 ', matrix)
        self.assertIn('| A178 | R118 · ', matrix)
        self.assertIn('R118（A178）', rules)
        self.assertIn('R119（A179）', rules)
        self.assertIn('R120（A180）', rules)
        self.assertIn('| A180 | R120 · ', matrix)
        self.assertIn('R121（A181）', rules)
        self.assertIn('| A181 | R121 · #46 ', matrix)
        self.assertIn('| A179 | R119 · ', matrix)
        self.assertIn('R122（A182）', rules)
        self.assertIn('R123（A183）', rules)
        self.assertIn('R124（A184）', rules)
        self.assertIn('| A182 | R122 · #47 ', matrix)
        self.assertIn('| A183 | R123 · #48 ', matrix)
        self.assertIn('| A184 | R124 · #49 ', matrix)
        self.assertIn('R125（A185）', rules)
        self.assertIn('| A185 | R125 · #50 ', matrix)
        docs = {name: read(DOCS / (name + '.md'))
                for name in ('使用手册', '技术设计说明', '需求规格说明', '验证与验收记录')}
        aliases = {'需求书': '需求规格说明', '技术设计': '技术设计说明'}
        acceptance_ids = set(range(1, 191))
        sections = {name: {m for m in re.findall(r'^#{2,4} (\d+(?:\.\d+)?)[.\s]', text, re.M)}
                    for name, text in docs.items()}
        for name, text in docs.items():
            for number in re.findall(r'(?<![A-Za-z0-9])A(\d{1,3})(?![0-9])', text):
                self.assertIn(int(number), acceptance_ids, (name, number))
            pattern = r'(使用手册|技术设计说明|需求规格说明|需求书|技术设计)?\s*第\s*((?:\d+(?:\.\d+)?[、，,\s]*)+)节'
            for target, numbers in re.findall(pattern, text):
                target = aliases.get(target, target) or name
                for number in re.split(r'[、，,\s]+', numbers.strip()):
                    if not number:
                        continue
                    self.assertIn(number, sections[target], (name, number, target))