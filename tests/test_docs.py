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

    def test_traceability(self):
        spec = read(DOCS / '需求规格说明.md')
        matrix = read(DOCS / '验证与验收记录.md').split('## 2. 按需求编号追溯')[1].split('## 3.')[0]
        rules, acceptance = spec.split('## 11. 验收用例')
        ids = re.findall(r'^(?:\| |\*\*|- (?:\*\*)?|### )R(\d+)(?![\d–])', rules, re.M)
        self.assertEqual(list(map(int, ids)), list(range(1, 77)))
        self.assertEqual(cases(acceptance), list(range(1, 137)))
        self.assertEqual(cases(matrix), cases(acceptance))
        for number in range(66, 77):
            self.assertIn(f'R{number}（A{number + 60}）', rules)
