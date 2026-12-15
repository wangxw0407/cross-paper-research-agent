"""V0.4 behavior tests: real locks/SQLite, targeted retrieval, and derived PDFs."""
import csv
import hashlib
import json
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import test_workspace_reliability as regression
QA = regression.QA
from biopaper.workspace_store import Store, TaskBusyError
from biopaper.workspace_engine import Workspace, analyze_paper, constrain_absence_claims
from biopaper.evidence_search import load_library, Chunk, BM25, expand_evidence, chunk_document
from biopaper.document_parser import parse_paper, load_parsed, page_preview, block_reading_order
from biopaper.model_gateway import Gateway
from support.evaluation_metrics import score_ledger


class Upgrade(unittest.TestCase):
    setUp = regression.Reliability.setUp
    tearDown = regression.Reliability.tearDown
    run_qa = regression.Reliability.run_qa
    def test_topic_recall_is_scoped_and_versioned(self):
        self.store.set_session_topic(self.session, 'topic-a')
        result = self.run_qa('kidney perfusion')
        versions = result['document_versions']
        sibling = self.store.new_session('same topic', ['1', '2', '10'], 'topic-a')
        outsider = self.store.new_session('different topic', ['1', '2', '10'], 'topic-b')
        limited = self.store.new_session('same topic narrow', ['2'], 'topic-a')
        self.assertTrue(self.store.analysis_memory(sibling, 'changed-global', 'kidney', versions=versions))
        self.assertFalse(self.store.analysis_memory(outsider, result['fingerprint'], 'kidney', versions=versions))
        self.assertFalse(self.store.analysis_memory(limited, result['fingerprint'], 'kidney', versions=versions))
        changed = {**versions, '1': 'changed'}
        self.assertFalse(self.store.analysis_memory(sibling, 'changed-global', 'kidney', versions=changed))
        self.assertTrue(self.store.analysis_memory(sibling, 'changed-global', 'kidney', versions={**versions, '999': 'new-doc'}))

    def test_cross_session_continuation_uses_recalled_focus(self):
        self.store.set_session_topic(self.session, 'topic-a')
        self.run_qa('只看文献2 kidney')
        sibling = self.store.new_session('next day', ['1', '2', '10'], 'topic-a')
        gateway = QA()
        result = Workspace(self.root, self.store, gateway).run(sibling, '继续这篇 kidney')
        self.assertEqual(result['effective_scope'], ['2'])
        self.assertTrue(result['memory_info']['recalled_tasks'])

    def test_corrections_suppress_memory_and_cascade_delete(self):
        result = self.run_qa('kidney')
        self.store.add_feedback(result['task_id'], '证据不支持', 'This must be checked again', 0)
        context = self.store.memory_context(self.session, result['fingerprint'])
        self.assertFalse(context['recent_turns'][0]['claims'])
        self.assertFalse(self.store.analysis_memory(self.session, result['fingerprint'], 'kidney'))
        self.assertEqual(len(self.store.feedback(self.session)), 1)
        self.store.delete_session(self.session)
        with self.store.db() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM corrections').fetchone()[0], 0)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM feedback').fetchone()[0], 0)

    def test_topic_preferences_do_not_change_global(self):
        self.store.set_preference('focus', 'global')
        self.store.set_preference('focus', 'topic-specific', 'a')
        self.assertEqual(self.store.preferences('a')['focus'], 'topic-specific')
        self.assertEqual(self.store.preferences('b')['focus'], 'global')
        self.store.set_preference('focus', '', 'a')
        self.assertEqual(self.store.preferences('a')['focus'], 'global')

    def test_correction_replacement_is_a_link_not_new_fact(self):
        original = self.run_qa('kidney original')
        replacement = self.run_qa('kidney checked again')
        self.store.add_feedback(original['task_id'], '证据不支持', 'replacement available', 0, replacement['task_id'])
        self.assertEqual(self.store.corrections(original['task_id'])[0]['replacement_task'], replacement['task_id'])
        recalled = self.store.analysis_memory(self.session, replacement['fingerprint'], 'kidney')
        self.assertEqual([r['task'] for r in recalled], [replacement['task_id']])

    def test_real_os_lock_blocks_threads_and_releases(self):
        errors = []
        def attempt():
            try:
                self.run_qa('kidney')
            except TaskBusyError:
                errors.append('busy')
        with self.store.session_lock(self.session):
            thread = threading.Thread(target=attempt)
            thread.start()
            thread.join(5)
            self.assertFalse(thread.is_alive())
            self.assertEqual(errors, ['busy'])
            self.assertEqual(self.store.tasks(self.session), [])
        self.assertEqual(self.run_qa('kidney')['answer']['status'], 'answered')

    def test_gap_directed_supplement_is_bounded_and_deduplicated(self):
        a = {'chunk_id': '1:p1:c0', 'paper_id': '1', 'page': 1, 'title': 'A', 'text': 'kidney methods'}
        b = {**a, 'chunk_id': '1:p2:c0', 'page': 2, 'text': 'validation perfusion'}
        class Extractor:
            calls = 0
            def chat(self, instruction, data, purpose):
                self.calls += 1
                found = len(data['evidence']) > 1
                return {'fields': [{'field': 'validation', 'text': 'validated', 'citations': [b['chunk_id']]}] if found else [],
                        'missing': '' if found else 'validation absent', 'missing_fields': [] if found else ['validation']}
        plan = {'queries': ['kidney'], 'standalone_question': 'validation?', 'dimensions': ['validation']}
        gateway = Extractor()
        with patch('biopaper.workspace_engine.retrieve', return_value=([a, b], {'mode': 'fixture'})) as search:
            row, evidence = analyze_paper('1', [a], plan, '', None, gateway, 'bm25', False)
        self.assertEqual(len(evidence), 2)
        self.assertEqual(row['coverage']['status'], 'covered')
        self.assertEqual(search.call_args.args[2], ['1'])
        self.assertEqual(row['supplement_rounds'][0]['new_chunks'], 1)
        with patch('biopaper.workspace_engine.retrieve', return_value=([a], {'mode': 'fixture'})) as search:
            row, evidence = analyze_paper('1', [a], plan, '', None, Extractor(), 'bm25', False)
        self.assertEqual(search.call_count, 1)
        self.assertEqual(row['coverage']['status'], 'incomplete')

    def test_parallel_analysts_checkpoint_success_when_another_fails(self):
        class Parallel(QA):
            guard = threading.Lock()
            active = 0
            maximum = 0
            failed = True
            def chat(self, instruction, data, purpose):
                if purpose == 'planner':
                    return {'task': 'compare', 'standalone_question': data['question'], 'queries': ['kidney'], 'dimensions': ['method'], 'paper_ids': ['1', '2'], 'clarification': ''}
                if purpose == 'analyst':
                    with self.guard:
                        self.active += 1
                        self.maximum = max(self.maximum, self.active)
                    try:
                        time.sleep(.04)
                        if self.failed and data['evidence'][0]['paper_id'] == '2':
                            raise RuntimeError('one paper interrupted')
                        return {'fields': [{'field': 'method', 'text': 'kidney', 'citations': [data['evidence'][0]['chunk_id']]}], 'missing': '', 'missing_fields': []}
                    finally:
                        with self.guard: self.active -= 1
                return super().chat(instruction, data, purpose)
        gateway = Parallel()
        with self.assertRaises(RuntimeError):
            self.run_qa('compare kidney', gateway)
        task_id = self.store.tasks(self.session)[0]['id']
        self.assertEqual([m['paper_id'] for m in self.store.task(task_id)['checkpoint']['matrix']], ['1'])
        self.assertEqual(gateway.maximum, 2)
        gateway.failed = False
        result = self.run_qa('compare kidney', gateway, resume=task_id)
        self.assertEqual(len(result['matrix']), 2)
        self.assertEqual(len(self.store.messages(self.session)), 2)

    def test_dense_memory_recall_handles_lexical_mismatch(self):
        result = self.run_qa('kidney')
        class Vectors:
            def embeddings(self, texts):
                return [[1., 0.] for t in texts]
        self.assertFalse(self.store.analysis_memory(self.session, result['fingerprint'], 'zzznomatch'))
        memories = self.store.analysis_memory(self.session, result['fingerprint'], 'zzznomatch', gateway=Vectors())
        self.assertEqual(memories[0]['task'], result['task_id'])

    def test_answer_repair_resumes_without_repeating_retrieval_or_generation(self):
        a = {'chunk_id': '1:p1:c0', 'paper_id': '1', 'page': 1, 'title': 'A', 'text': 'Initial incomplete evidence'}
        b = {**a, 'chunk_id': '1:p2:c0', 'page': 2, 'text': 'Supplement supports final answer'}
        class Repair(QA):
            verifications = 0
            syntheses = 0
            def chat(self, instruction, data, purpose):
                if purpose == 'synthesis':
                    self.syntheses += 1
                    return {'status': 'answered', 'claims': [{'text': 'claim', 'citations': [data['evidence'][-1]['chunk_id']]}], 'reason': ''}
                if purpose == 'verifier':
                    self.verifications += 1
                    if self.verifications == 1: return {'unsupported_indices': [0], 'notes': 'need more evidence'}
                    if self.verifications == 2: raise RuntimeError('interrupted final check')
                    return super().chat(instruction, data, purpose)
                return super().chat(instruction, data, purpose)
        gateway = Repair()
        with patch('biopaper.workspace_engine.retrieve', side_effect=[([a], {}), ([b], {})]) as retrieval:
            with self.assertRaises(RuntimeError): self.run_qa('只看文献1 kidney', gateway)
            task = self.store.tasks(self.session)[0]['id']
            result = self.run_qa('只看文献1 kidney', gateway, resume=task)
        self.assertEqual(retrieval.call_count, 2)
        self.assertEqual(gateway.syntheses, 2)
        self.assertEqual(gateway.verifications, 3)
        self.assertEqual(result['answer']['claims'][0]['citations'], ['1:p2:c0'])
        self.assertEqual(result['answer_repair']['new_chunks'], 1)

    def test_repair_uses_feedback_even_without_new_retrieval_hits(self):
        a={'chunk_id':'1:p1:c0','paper_id':'1','page':1,'title':'A','text':'Known source evidence supports corrected answer'}
        class Correct(QA):
            synthesis_inputs=[]
            def chat(self,instruction,data,purpose):
                if purpose=='synthesis':
                    self.synthesis_inputs.append(data)
                    return {'status':'answered','claims':[{'text':'wrong' if len(self.synthesis_inputs)==1 else 'corrected','citations':['1:p1:c0']}],'reason':''}
                if purpose=='verifier' and data['checks'][0]['text']=='wrong':
                    return {'unsupported_indices':[0],'notes':'incorrect condition'}
                return super().chat(instruction,data,purpose)
        gateway=Correct()
        with patch('biopaper.workspace_engine.retrieve',return_value=([a],{})):
            result=self.run_qa('只看文献1 kidney',gateway)
        self.assertEqual(result['answer']['claims'][0]['text'],'corrected')
        self.assertEqual(result['answer_repair']['new_chunks'],0)
        self.assertEqual(gateway.synthesis_inputs[1]['verification_feedback']['rejected_claims'],['wrong'])

    def test_unverified_reason_cannot_bypass_claim_grounding(self):
        class Partial(QA):
            def chat(self, instruction, data, purpose):
                value = super().chat(instruction, data, purpose)
                if purpose == 'synthesis': value['reason'] = 'Both datasets are English, which the source never said.'
                if purpose == 'verifier': value['reason_supported'] = False
                return value
        result = self.run_qa('kidney', Partial())
        self.assertEqual(result['answer']['status'], 'answered')
        self.assertNotIn('English', result['answer']['reason'])
        self.assertIn(result['answer']['reason'], result['summary'])

    def test_gap_supplement_stops_after_two_rounds(self):
        def item(n):
            return {'chunk_id': f'1:p{n}:c0', 'paper_id': '1', 'page': n, 'title': 'A', 'text': 'partial information'}
        class Missing:
            def chat(self, *args):
                return {'fields': [], 'missing_fields': ['result'], 'missing': 'not found'}
        plan = {'queries': ['method'], 'standalone_question': 'result?', 'dimensions': ['result']}
        with patch('biopaper.workspace_engine.retrieve', side_effect=[([item(2)], {}), ([item(3)], {})]) as search:
            row, pieces = analyze_paper('1', [item(1)], plan, '', None, Missing(), 'bm25', False)
        self.assertEqual(search.call_count, 2)
        self.assertEqual(len(row['supplement_rounds']), 2)
        self.assertEqual(row['coverage']['status'], 'incomplete')

    def test_derived_pdf_parse_preserves_source_and_invalidates(self):
        import fitz
        path = self.root / 'fixture.pdf'
        document = fitz.open()
        page = document.new_page()
        page.insert_text((40, 50), 'METHODS')
        page.insert_text((40, 100), 'kidney source in left column')
        page.insert_text((330, 100), 'validation in right column')
        document.save(path)
        document.close()
        original = hashlib.sha256(path.read_bytes()).hexdigest()
        with (self.root / 'papers_manifest.csv').open(encoding='utf-8') as handle:
            rows = list(csv.DictReader(handle))
        rows[0]['pdf_path'] = 'fixture.pdf'
        with (self.root / 'papers_manifest.csv').open('w', newline='', encoding='utf-8') as handle:
            writer = csv.DictWriter(handle, fieldnames=['id', 'title', 'text_path', 'pdf_path'])
            writer.writeheader()
            writer.writerows(rows)
        _, before = load_library(self.root)
        result = parse_paper(self.root, '1')
        self.assertIn('kidney source', result['pages'][0]['text'])
        self.assertTrue(page_preview(self.root, '1', 1).startswith(b'\x89PNG'))
        with self.assertRaises(ValueError): page_preview(self.root, '1', 99)
        self.assertEqual(original, hashlib.sha256(path.read_bytes()).hexdigest())
        _, after = load_library(self.root)
        self.assertNotEqual(before['document_versions']['1'], after['document_versions']['1'])
        self.assertEqual(before['document_versions']['2'], after['document_versions']['2'])
        (self.root / '1.txt').write_text('--- Page 1 ---\nchanged source', encoding='utf-8')
        self.assertIsNone(load_parsed(self.root, rows[0], (self.root / '1.txt').read_bytes()))

    def test_context_expansion_stays_on_same_page_and_contains_match(self):
        chunks = chunk_document('--- Page 1 ---\n' + 'alpha beta gamma. ' * 150 + '\n--- Page 2 ---\nother page', '1', 'A')
        engine = BM25(chunks)
        hits = engine.search('alpha', 2)
        expanded = expand_evidence(engine, hits)
        for item in expanded:
            self.assertLessEqual(len(item['text']), 2600)
            self.assertIn(item['matched_text'], item['text'])
            self.assertNotIn('other page', item['text'])
        self.assertEqual(expanded[0]['page'], 1)

    def test_human_review_ledger_preserves_unknown(self):
        result = self.run_qa('kidney')
        labels = self.store.review(result['task_id'])
        labels['answer_correct'], labels['citation_supported'] = True, False
        self.store.review(result['task_id'], labels)
        ledger = self.root / 'ledger.jsonl'
        ledger.write_text('\n'.join(json.dumps(r) for r in self.store.evaluation_records(self.session)), encoding='utf-8')
        scores = score_ledger(ledger)
        self.assertEqual(scores['metrics']['answer_correct']['pass_rate'], 1)
        self.assertEqual(scores['metrics']['citation_supported']['pass_rate'], 0)
        self.assertIsNone(scores['metrics']['memory_correct']['pass_rate'])


class GatewayLogging(unittest.TestCase):
    def setUp(self):
        # Transport fixtures must not inherit the user's live routing settings.
        self.route=patch.dict('os.environ',{'MODEL_NETWORK_ROUTE':'system'});self.route.start();self.addCleanup(self.route.stop)
    def test_whole_paper_absence_requires_author_quote(self):
        evidence = [{'chunk_id': '1:p1:c0', 'paper_id': '1', 'text': 'Latency was 120 milliseconds. GPU memory use was not reported.'}]
        answer = {'status': 'answered', 'claims': [
            {'text': 'Latency was 120 milliseconds.', 'citations': ['1:p1:c0']},
            {'text': 'Neither paper reports hardware and runtime settings.', 'citations': ['1:p1:c0']}], 'reason': ''}
        filtered, excluded = constrain_absence_claims(answer, evidence)
        self.assertEqual(excluded, [1])
        self.assertEqual(len(filtered['claims']), 1)
        answer['claims'] = [{'text': 'GPU memory use was not reported.', 'source_quote': 'GPU memory use was not reported.', 'citations': ['1:p1:c0']}]
        filtered, excluded = constrain_absence_claims(answer, evidence)
        self.assertFalse(excluded)
        self.assertIn('原文明确说明', filtered['claims'][0]['text'])
        answer['claims'][0]['source_quote'] = 'Fabricated quote not in source.'
        self.assertEqual(constrain_absence_claims(answer, evidence)[0]['status'], 'insufficient')

    def test_connection_reset_is_bounded_and_logged(self):
        import io
        class Response(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *args): self.close()
        gateway = Gateway(Path('.'), None)
        with patch('biopaper.model_gateway.provider_config', return_value=('fake-key', 'https://example.test/v1')), patch('biopaper.model_gateway.urllib.request.urlopen', side_effect=[ConnectionResetError(10054, 'reset'), Response(b'{"ok":true}')]):
            self.assertTrue(gateway.request('/test', {'model': 'fixture'}, 'test')['ok'])
        self.assertEqual([r['status'] for r in gateway.calls], ['error', 'success'])

    def test_arrearage_is_explained_without_retry_or_leaking_body(self):
        from urllib.error import HTTPError
        import io
        gateway = Gateway(Path('.'), None)
        failure = HTTPError('', 400, '', {}, io.BytesIO(b'{"error":{"code":"Arrearage","message":"private details"}}'))
        with patch('biopaper.model_gateway.provider_config', return_value=('fake-key', 'https://example.test/v1')), patch('biopaper.model_gateway.urllib.request.urlopen', side_effect=failure) as request:
            with self.assertRaisesRegex(RuntimeError, 'Arrearage'):
                gateway.request('/test', {'model': 'fixture'}, 'test')
        self.assertEqual(request.call_count, 1)
        self.assertEqual(gateway.calls[0]['provider_code'], 'Arrearage')
        self.assertNotIn('private details', json.dumps(gateway.calls))

    def test_failed_attempt_and_success_are_both_recorded(self):
        from urllib.error import HTTPError
        import io
        class Response(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *args): self.close()
        gateway = Gateway(Path('.'), None)
        response = Response(b'{"usage":{"total_tokens":5},"ok":true}')
        with patch('biopaper.model_gateway.provider_config', return_value=('fake-key', 'https://example.test/v1')), patch('biopaper.model_gateway.urllib.request.urlopen', side_effect=[HTTPError('', 429, '', {}, None), response]), patch('biopaper.model_gateway.time.sleep'):
            self.assertTrue(gateway.request('/test', {'model': 'fixture'}, 'test')['ok'])
        self.assertEqual([r['status'] for r in gateway.calls], ['error', 'success'])
        self.assertTrue(gateway.calls[0]['usage_unknown'])
        self.assertNotIn('fake-key', json.dumps(gateway.calls))


if __name__ == '__main__':
    unittest.main()
