"""Audit regressions: service envelopes, caches, corrected resumes, and source recovery."""
import csv
import hashlib
import io
import json
import unittest
from pathlib import Path
from unittest.mock import patch
import test_workspace_reliability as regression
from biopaper.workspace_engine import Workspace
from biopaper.model_gateway import Gateway
from biopaper.evidence_search import load_library
from biopaper.document_parser import manifest_rows, parse_paper
from biopaper.library_ingest import import_pdfs
from test_library_ingest import pdf_bytes
from biopaper.scope_rules import resolve_turn_scope


class Response(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *args): self.close()


class ProjectAudit(unittest.TestCase):
    setUp = regression.Reliability.setUp
    tearDown = regression.Reliability.tearDown
    run_qa = regression.Reliability.run_qa

    def test_bad_service_envelopes_are_logged_without_raw_response(self):
        for content in (b'[]', b'not-json-private-details'):
            gateway = Gateway(self.root, self.store)
            with patch('biopaper.model_gateway.provider_config', return_value=('fake-key', 'https://fixture.test/v1')), patch('biopaper.model_gateway.urllib.request.urlopen', return_value=Response(content)):
                with self.assertRaisesRegex(ValueError, '无法读取'):
                    gateway.request('/test', {'model': 'fixture'}, 'test')
            self.assertEqual(gateway.calls[0]['error'], 'invalid_service_response')
            self.assertNotIn('private-details', json.dumps(gateway.calls))

    def test_usage_data_is_normalized_before_reaching_ui(self):
        for usage in (None, [], {'total_tokens': 5, 'negative': -2, 'flag': True, 'other': 'text'}):
            gateway = Gateway(self.root, self.store)
            raw = json.dumps({'usage': usage, 'ok': True}).encode()
            with patch('biopaper.model_gateway.provider_config', return_value=('fake-key', 'https://fixture.test/v1')), patch('biopaper.model_gateway.urllib.request.urlopen', return_value=Response(raw)):
                result = gateway.request('/test', {'model': 'fixture'}, 'test')
            self.assertEqual(result['usage'], {'total_tokens': 5} if isinstance(usage, dict) else {})

    def test_invalid_cached_vectors_rebuild_once_per_unique_text(self):
        gateway = Gateway(self.root, self.store)
        base = 'https://fixture.test/v1'
        key = lambda text: hashlib.sha256((base + gateway.embedding_model + ':512:' + text).encode()).hexdigest()
        with self.store.db() as db:
            db.execute('INSERT INTO embeddings VALUES(?,?)', (key('A'), 'broken-json'))
            db.execute('INSERT INTO embeddings VALUES(?,?)', (key('B'), json.dumps([0.] * 512)))
        calls = []
        def service(route, data, purpose):
            calls.append(data['input'])
            return {'data': [{'index': i, 'embedding': [1., float(i + 1)] + [0.] * 510} for i, t in enumerate(data['input'])]}
        gateway.request = service
        with patch('biopaper.model_gateway.provider_config', return_value=('fake-key', base)):
            first = gateway.embeddings(['A', 'A', 'B'])
            second = gateway.embeddings(['A', 'B'])
        self.assertEqual(calls, [['A', 'B']])
        self.assertEqual(first[0], first[1])
        self.assertEqual(second, [first[0], first[2]])

    def test_many_cache_reads_use_one_connection(self):
        records = [(str(i), [float(i)]) for i in range(1001)]
        self.store.put_embeddings(records)
        original = self.store.db
        with patch.object(self.store, 'db', wraps=original) as connection:
            values = self.store.get_embeddings([str(i) for i in range(1001)])
        self.assertEqual(len(values), 1001)
        self.assertEqual(values['1000'], [1000.])
        self.assertEqual(connection.call_count, 1)

    def test_resume_rejects_corrected_memory_before_new_calls(self):
        original = self.run_qa('kidney original')
        class Interrupted(regression.QA):
            def chat(self, instruction, data, purpose):
                if purpose == 'verifier': raise RuntimeError('interrupted')
                return super().chat(instruction, data, purpose)
        gateway = Interrupted()
        with self.assertRaises(RuntimeError): self.run_qa('kidney followup', gateway)
        task = self.store.tasks(self.session)[0]['id']
        self.store.add_feedback(original['task_id'], '证据不支持', 'corrected', 0)
        before = len(gateway.seen)
        with self.assertRaisesRegex(ValueError, '已更正'):
            self.run_qa('kidney followup', gateway, resume=task)
        self.assertEqual(len(gateway.seen), before)

    def test_memory_revision_isolated_from_unrelated_topics(self):
        self.store.set_session_topic(self.session, 'a')
        other = self.store.new_session('other', ['1'], 'b')
        before = self.store.memory_revision(self.session)
        result = Workspace(self.root, self.store, regression.QA()).run(other, 'kidney')
        self.store.add_feedback(result['task_id'], '证据不支持', '', 0)
        self.assertEqual(self.store.memory_revision(self.session), before)
        self.store.set_session_topic(other, 'a')
        self.assertNotEqual(self.store.memory_revision(self.session), before)

    def test_ambiguous_not_only_scope_requires_explicit_additional_papers(self):
        for question in ('不只看文献2', 'not only paper 2'):
            with self.assertRaisesRegex(ValueError, '还要包含'):
                resolve_turn_scope(question, ['1', '2', '10'], None)
        self.assertEqual(resolve_turn_scope('不仅看文献2，也看文献1', ['1', '2', '10'], None), ['1', '2'])

    def test_duplicate_manifest_ids_are_rejected(self):
        with (self.root / 'papers_manifest.csv').open('a', encoding='utf-8') as handle:
            handle.write('1,Duplicate,1.txt\n')
        with self.assertRaisesRegex(ValueError, '重复'):
            manifest_rows(self.root)

    def test_bad_manifest_shows_a_readable_error_not_a_traceback(self):
        from streamlit.testing.v1 import AppTest
        (self.root / 'papers_manifest.csv').write_text('wrong,header\n1,2\n', encoding='utf-8')
        app = AppTest.from_string('from pathlib import Path\nfrom biopaper.workspace_ui import render_workspace\nrender_workspace(Path(' + repr(str(self.root)) + '))').run(timeout=30)
        self.assertFalse(app.exception)
        self.assertEqual(len(app.error), 1)
        self.assertFalse(app.code)
        self.assertFalse(app.json)

    def test_missing_text_isolated_and_can_recover_from_pdf(self):
        rows = manifest_rows(self.root)
        (self.root / 'source.pdf').write_bytes(pdf_bytes('A recoverable source document about kidney perfusion and validation.'))
        rows[0]['pdf_path'] = 'source.pdf'
        with (self.root / 'papers_manifest.csv').open('w', encoding='utf-8', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=['id', 'title', 'text_path', 'pdf_path'])
            writer.writeheader()
            writer.writerows(rows)
        (self.root / '1.txt').unlink()
        _, stats = load_library(self.root)
        self.assertIn('1', stats['document_issues'])
        good = self.store.new_session('unaffected', ['2'])
        self.assertEqual(Workspace(self.root, self.store, regression.QA()).run(good, 'kidney')['answer']['status'], 'answered')
        parse_paper(self.root, '1', tables=False)
        engine, recovered = load_library(self.root)
        self.assertNotIn('1', recovered['document_issues'])
        self.assertTrue(engine.search('recoverable', paper_ids=['1']))

    def test_failed_import_commit_leaves_no_half_imported_files(self):
        target = self.root / 'import-fixture'
        target.mkdir()
        with patch.object(Path, 'replace', side_effect=OSError('fixture commit failure')):
            result = import_pdfs(target, [('paper.pdf', pdf_bytes('A new paper with enough text for a meaningful import.'))])
        self.assertEqual(result[0]['status'], 'error')
        self.assertFalse((target / 'papers_manifest.csv').exists())
        self.assertEqual(list((target / 'papers').glob('*')), [])
        self.assertEqual(list((target / 'work_text').glob('*')), [])
        self.assertEqual(list(target.glob('*.tmp')), [])

    def _large_library(self):
        rows = manifest_rows(self.root)
        for i in range(11, 24):
            path = self.root / (str(i) + '.txt')
            path.write_text('--- Page 1 ---\nkidney perfusion distractor ' + str(i), encoding='utf-8')
            rows.append({'id': str(i), 'title': 'Paper ' + str(i), 'text_path': path.name})
        with (self.root / 'papers_manifest.csv').open('w', encoding='utf-8', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=['id', 'title', 'text_path'])
            writer.writeheader()
            writer.writerows(rows)
        return self.store.new_session('large library', [r['id'] for r in rows])

    def test_full_library_qa_can_search_more_than_12_papers(self):
        session = self._large_library()
        result = Workspace(self.root, self.store, regression.QA()).run(session, 'kidney')
        self.assertEqual(result['answer']['status'], 'answered')
        self.assertGreater(len(result['effective_scope']), 12)

    def test_large_scope_per_paper_analysis_asks_to_narrow(self):
        session = self._large_library()
        result = Workspace(self.root, self.store, regression.QA()).run(session, 'compare kidney', requested='compare')
        self.assertEqual(result['answer']['status'], 'insufficient')
        self.assertIn('最多12篇', result['summary'])
        self.assertFalse(result['matrix'])

    def test_large_session_can_narrow_to_two_papers_for_comparison(self):
        session = self._large_library()
        result = Workspace(self.root, self.store, regression.QA()).run(session, '比较文献1和2 kidney', requested='compare')
        self.assertEqual(result['effective_scope'], ['1', '2'])
        self.assertEqual(len(result['matrix']), 2)


if __name__ == '__main__': unittest.main()
