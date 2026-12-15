import csv
import tempfile
import unittest
from pathlib import Path

from biopaper.evidence_search import BM25, Chunk, chunk_document, load_library, retrieval_metrics


class RetrievalTests(unittest.TestCase):
    def test_page_provenance_and_overlap(self):
        chunks = chunk_document('TITLE: secret\n--- Page 2 ---\nabcdefghij\n--- Page 3 ---\nxyz', '1', 'A', 6, 2)
        self.assertEqual([c.text for c in chunks], ['abcdef', 'efghij', 'xyz'])
        self.assertEqual([c.page for c in chunks], [2, 2, 3])
        self.assertNotIn('secret', ''.join(c.text for c in chunks))

    def test_bad_chunk_settings(self):
        with self.assertRaises(ValueError):
            chunk_document('', '1', 'a', 10, 10)

    def setUp(self):
        self.engine = BM25([Chunk('a', '1', 'A', 1, 'endothelial vascular perfusion'),
                            Chunk('b', '2', 'B', 2, 'nephron progenitor kidney maturation'),
                            Chunk('c', '3', 'C', 3, '图书馆开放时间 周四闭馆')])

    def test_ranking_and_no_answer(self):
        self.assertEqual(self.engine.search('kidney maturation')[0]['chunk_id'], 'b')
        self.assertEqual(self.engine.search('nonexistentword'), [])
        self.assertEqual(self.engine.search('the and'), [])

    def test_scope_is_hard_filter(self):
        self.assertEqual(self.engine.search('kidney', paper_ids=['1']), [])
        self.assertEqual(self.engine.search('kidney', paper_ids=[]), [])

    def test_chinese_and_bounds(self):
        self.assertEqual(self.engine.search('图书馆')[0]['chunk_id'], 'c')
        with self.assertRaises(ValueError):
            self.engine.search('kidney', top_k=0)

    def test_metrics(self):
        result = retrieval_metrics(['x', 'b', 'a'], {'a', 'b'}, 2)
        self.assertEqual(result, {'recall': .5, 'hit': 1., 'mrr': .5})

    def test_content_cache_invalidation(self):
        local_temp = Path(__file__).parent / '.tmp'
        local_temp.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=local_temp) as temp:
            root = Path(temp)
            doc = root / 'paper.txt'
            doc.write_text('--- Page 1 ---\nkidney', encoding='utf-8')
            with (root / 'papers_manifest.csv').open('w', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=['id', 'title', 'text_path'])
                writer.writeheader()
                writer.writerow({'id': '1', 'title': 'A', 'text_path': 'paper.txt'})
            _, first = load_library(root)
            _, second = load_library(root)
            self.assertFalse(first['cache_hit'])
            self.assertTrue(second['cache_hit'])
            doc.write_text('--- Page 1 ---\nvascular', encoding='utf-8')
            engine, third = load_library(root)
            self.assertNotEqual(first['fingerprint'], third['fingerprint'])
            self.assertEqual(engine.search('kidney'), [])
            self.assertTrue(engine.search('vascular'))


if __name__ == '__main__':
    unittest.main()
