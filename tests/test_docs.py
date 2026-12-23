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
        self.assertIn('v2.5.0', read(ROOT / 'README.md'))
        self.assertIn('## [2.5.0] - 2026-12-23', read(ROOT / 'CHANGELOG.md'))
        for name in ('使用手册', '技术设计说明', '需求规格说明', '验证与验收记录'):
            self.assertIn('**产品版本：2.5.0**', read(DOCS / (name + '.md')), name)
        self.assertIn('CodePost-2.5.0.zip', read(DOCS / '使用手册.md'))
        for name in ('README.md', '使用手册.md', '技术设计说明.md'):
            path = ROOT / name if name == 'README.md' else DOCS / name
            self.assertNotIn('2.0.0', read(path), name)

    def test_release_sections(self):
        entries = read(ROOT / 'CHANGELOG.md').split('\n## [')[1:]
        self.assertTrue(entries)
        for entry in entries:
            header, body = entry.split('\n', 1)
            self.assertRegex(body.strip(), r'^### (新增|改进|修复)\n\n- ', header)
            self.assertNotIn('- **', body, header)

    def test_traceability(self):
        spec = read(DOCS / '需求规格说明.md')
        matrix = read(DOCS / '验证与验收记录.md').split('## 2. 按需求编号追溯')[1].split('## 3.')[0]
        rules, acceptance = spec.split('## 11. 验收用例')
        ids = re.findall(r'^(?:\| |\*\*|- (?:\*\*)?|### )R(\d+)(?![\d–])', rules, re.M)
        self.assertEqual(list(map(int, ids)), list(range(1, 109)))
        self.assertEqual(cases(acceptance), list(range(1, 169)))
        self.assertEqual(cases(matrix), cases(acceptance))
        for number in range(66, 109):
            self.assertIn(f'R{number}（A{number + 60}）', rules)
        for r, issue in enumerate([21, 22, 24, 25, 34, 35, 36, 37, 38, 39, 40], 89):
            self.assertIn(f'| A{r+60} | R{r} · #{issue} ', matrix)
        for r, issue in enumerate((27, 28, 29), 102):
            self.assertIn(f'| A{r+60} | R{r} · #{issue} ', matrix)
        docs = {name: read(DOCS / (name + '.md'))
                for name in ('使用手册', '技术设计说明', '需求规格说明', '验证与验收记录')}
        aliases = {'需求书': '需求规格说明', '技术设计': '技术设计说明'}
        acceptance_ids = set(range(1, 169))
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
