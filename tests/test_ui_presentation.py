import ast
import unittest
from pathlib import Path
from biopaper.ui_shared import plain, report_html, labels_for


class Presentation(unittest.TestCase):
    def test_reader_ui_has_no_code_or_json_renderers(self):
        import biopaper.workspace_ui
        root = Path(biopaper.workspace_ui.__file__).parent
        for file in [root / 'workspace_ui.py', *root.glob('ui_*.py')]:
            tree = ast.parse(file.read_text(encoding='utf-8'))
            forbidden = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                         and isinstance(n.func.value, ast.Name) and n.func.value.id == 'st' and n.func.attr in ('code', 'json')]
            self.assertFalse(forbidden, str(file))

    def test_reader_text_and_report_do_not_execute_markup(self):
        self.assertNotIn('print(123)', plain('说明\n```python\nprint(123)\n```\n结论'))
        result = {'question': '<script>alert(1)</script>', 'answer': {'claims': [{'text': '<img src=x onerror=alert(1)>', 'citations': ['a']}], 'reason': ''},
                  'evidence': [{'chunk_id': 'a', 'paper_id': '1', 'page': 1, 'title': 'A', 'text': '<source>'}]}
        report = report_html(result, {'1': 'A'})
        self.assertNotIn('<script>', report)
        self.assertIn('&lt;script&gt;', report)
        self.assertIn('PDF第1页', report)

    def test_category_breadcrumbs_are_complete_and_cycles_are_bounded(self):
        rows = [{'id': 'a', 'name': '一级', 'parent': None}, {'id': 'b', 'name': '二级', 'parent': 'a'}, {'id': 'c', 'name': '三级', 'parent': 'b'}]
        self.assertEqual(labels_for(rows)['c'], '一级 / 二级 / 三级')
        rows[0]['parent'] = 'c'
        self.assertLess(len(labels_for(rows)['a']), 40)
