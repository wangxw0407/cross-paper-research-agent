import csv
import tempfile
import unittest
from pathlib import Path
import fitz
from biopaper.library_ingest import import_pdfs
from biopaper.workspace_store import Store


def pdf_bytes(text, password=None):
    doc = fitz.open()
    doc.new_page().insert_text((50, 60), text)
    data = doc.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, user_pw=password, owner_pw=password) if password else doc.tobytes()
    doc.close()
    return data


class ImportTests(unittest.TestCase):
    def setUp(self):
        parent = Path(__file__).parent / '.tmp'
        parent.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=parent)
        self.root = Path(self.temp.name)

    def tearDown(self): self.temp.cleanup()

    def rows(self):
        with (self.root / 'papers_manifest.csv').open(encoding='utf-8', newline='') as f:
            return list(csv.DictReader(f))

    def test_stable_ids_deduplication_and_no_name_overwrite(self):
        first = pdf_bytes('Study A reports latency of 120 milliseconds in a small dataset.')
        other = pdf_bytes('Study B reports latency of 180 milliseconds in another dataset.')
        result = import_pdfs(self.root, [('same.pdf', first), ('renamed.pdf', first), ('same.pdf', other)])
        self.assertEqual([r['status'] for r in result], ['added', 'duplicate', 'added'])
        self.assertEqual([r['id'] for r in self.rows()], ['1', '2'])
        self.assertEqual((self.root / self.rows()[0]['pdf_path']).read_bytes(), first)
        self.assertEqual((self.root / self.rows()[1]['pdf_path']).read_bytes(), other)

    def test_bad_filename_encrypted_and_nontext_pdf_do_not_enter_library(self):
        result = import_pdfs(self.root, [('../escape.pdf', pdf_bytes('Text that should never be imported here.')),
                                        ('locked.pdf', pdf_bytes('Password protected paper with research findings.', 'fixture')),
                                        ('scan.pdf', pdf_bytes(''))])
        self.assertTrue(all(r['status'] == 'error' for r in result))
        self.assertFalse((self.root / 'papers_manifest.csv').exists())
        self.assertFalse((self.root.parent / 'escape.pdf').exists())

    def test_pdf_replaced_before_first_optional_parse_is_blocked_and_reparse_recovers(self):
        from biopaper.evidence_search import load_library
        from biopaper.document_parser import parse_paper
        import_pdfs(self.root, [('source.pdf',pdf_bytes('Original source text on page one with enough text to import.'))])
        original=self.rows()[0]
        (self.root/original['pdf_path']).write_bytes(pdf_bytes('Changed source with completely different evidence on page one.'))
        engine,stats=load_library(self.root)
        self.assertIn('1',stats['document_issues'])
        self.assertFalse(engine.chunks)
        parse_paper(self.root,'1',tables=False)
        engine,stats=load_library(self.root)
        self.assertFalse(stats['document_issues'])
        self.assertIn('Changed source',' '.join(c.text for c in engine.chunks))

    def test_bulk_add_replace_and_atomic_rollback(self):
        store = Store(self.root)
        a, b = store.add_collection('A'), store.add_collection('B')
        store.bulk_memberships(['1', '2'], [a])
        store.bulk_memberships(['1'], [b])
        self.assertEqual(set(store.memberships('1')), {a, b})
        store.bulk_memberships(['1', '2'], [b], replace=True)
        self.assertEqual(store.memberships('1'), [b])
        import sqlite3
        with self.assertRaises(sqlite3.IntegrityError): store.bulk_memberships(['1', '2'], ['invalid'], replace=True)
        self.assertEqual(store.memberships('2'), [b])
