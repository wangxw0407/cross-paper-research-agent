"""Regression cases discovered during real-use review, no paid calls."""
import json
import unittest
from pathlib import Path
import test_workspace_reliability as regression
from biopaper.workspace_engine import Workspace, planner_memory, verify_answer
from biopaper.scope_rules import resolve_turn_scope
from biopaper.evidence_search import load_library
from biopaper.document_parser import parse_paper


class Hardening(unittest.TestCase):
    setUp = regression.Reliability.setUp
    tearDown = regression.Reliability.tearDown
    run_qa = regression.Reliability.run_qa

    def test_lists_ordinals_and_exclusions(self):
        cases = {
            '不要看文献2': ['1', '10'],
            '文献1和2一起比较': ['1', '2'],
            '全部但不包括文献2': ['1', '10'],
            'papers 1, 2 and 10': ['1', '2', '10'],
            'all papers except paper 2': ['1', '10'],
            '排除第1篇和第2篇': ['10'],
            '第1和第3篇': ['1', '10'],
            '文献一、二': ['1', '2'],
            '除了文献2，还看文献1': ['1', '2'],
            '除文献2之外全部': ['1', '10'],
            '不要看全部，只看文献2': ['2'],
        }
        for question, expected in cases.items():
            with self.subTest(question=question):
                self.assertEqual(resolve_turn_scope(question, ['1', '2', '10'], None), expected)
        for question in ('排除全部', '不要看全部', '排除文献999'):
            with self.assertRaises(ValueError): resolve_turn_scope(question, ['1', '2', '10'], None)
        with self.assertRaises(ValueError): resolve_turn_scope('不要看这篇', ['1', '2'], ['1'])

    def test_exclusion_wins_over_model_and_filters_evidence(self):
        class Opposite(regression.QA):
            def chat(self, instruction, data, purpose):
                value = super().chat(instruction, data, purpose)
                if purpose == 'planner': value['paper_ids'] = ['2']
                return value
        result = self.run_qa('全部但不包括文献2 kidney', Opposite())
        self.assertEqual(result['effective_scope'], ['1', '10'])
        self.assertNotIn('2', {e['paper_id'] for e in result['evidence']})

    def test_old_recalled_analysis_reaches_planner_after_30_turns(self):
        _, stats = load_library(self.root)
        first = None
        for i in range(35):
            question = 'membrane calibration' if i == 0 else f'unrelated discussion {i}'
            key = self.store.start_task(self.session, {})
            first = first or key
            result = {'task_id': key, 'question': question, 'summary': question,
                      'effective_scope': ['1'], 'fingerprint': stats['fingerprint'],
                      'document_versions': {'1': stats['document_versions']['1']},
                      'answer': {'status': 'answered', 'claims': [{'text': question, 'citations': ['1:p1:c0']}]}}
            self.store.finish_task(key, {}, result)
        gateway = regression.QA()
        result = self.run_qa('继续membrane calibration的方法', gateway)
        history = next(data['history'] for purpose, data in gateway.seen if purpose == 'planner')
        self.assertIn(first, [m['task'] for m in history['topic_leads']])
        self.assertNotIn(first, [m['task'] for m in history['recent_turns']])
        self.assertGreaterEqual(result['memory_info']['omitted_turns'], 5)

    def test_planner_context_budget_keeps_complete_turns_and_recall(self):
        working = {'focus': ['1'], 'recent_turns': [{'task': str(i), 'claims': [{'text': 'x' * 1000, 'citations': ['a']}]} for i in range(20)],
                   'omitted_turns': 0, 'character_budget': 6000, 'context_characters': 0}
        leads = [{'task': 'older', 'question': 'Relevant remembered question', 'scope': ['1'], 'dimensions': ['method'], 'open_questions': []}]
        context = planner_memory(working, leads)
        self.assertLessEqual(len(json.dumps(context, ensure_ascii=False)), 6000)
        self.assertEqual(context['recent_turns'][-1]['task'], '19')
        self.assertEqual(len(context['recent_turns'][-1]['claims'][0]['text']), 1000)
        self.assertEqual(context['topic_leads'][0]['task'], 'older')

    def test_verifier_cannot_borrow_uncited_evidence(self):
        evidence = [{'chunk_id': 'a', 'text': 'method A'}, {'chunk_id': 'b', 'text': 'Latency 120 ms'}]
        answer = {'status': 'answered', 'claims': [{'text': 'Latency 120 ms', 'citations': ['a']}]}
        class Judge:
            def chat(self, instruction, data, purpose):
                self.captured = data
                return {'unsupported_indices': [0], 'notes': 'cited passage does not support latency'}
        judge = Judge()
        self.assertEqual(verify_answer(judge, answer, evidence)['unsupported_indices'], [0])
        self.assertEqual([e['chunk_id'] for e in judge.captured['checks'][0]['cited_evidence']], ['a'])
        self.assertEqual(judge.captured['checks'][0]['cited_evidence'][0]['source_spans'][0]['text'],'method A')
        self.assertNotIn('Latency 120 ms', str(judge.captured['checks'][0]['cited_evidence']))

    def test_corrupt_chunk_cache_recovers_from_source(self):
        _, stats = load_library(self.root)
        cache = self.root / '.retrieval_cache' / (stats['fingerprint'] + '.json')
        cache.write_text('not valid JSON', encoding='utf-8')
        engine, recovered = load_library(self.root)
        self.assertFalse(recovered['cache_hit'])
        self.assertTrue(engine.search('kidney'))
        self.assertIsInstance(json.loads(cache.read_text(encoding='utf-8')), list)

    def test_changed_pdf_blocks_stale_text_only_for_affected_scope(self):
        import csv
        import fitz
        pdf = self.root / 'source.pdf'
        doc = fitz.open()
        doc.new_page().insert_text((50, 50), 'kidney original source')
        doc.save(pdf)
        doc.close()
        with (self.root / 'papers_manifest.csv').open(encoding='utf-8') as f:
            rows = list(csv.DictReader(f))
        rows[0]['pdf_path'] = 'source.pdf'
        with (self.root / 'papers_manifest.csv').open('w', encoding='utf-8', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=['id', 'title', 'text_path', 'pdf_path'])
            writer.writeheader()
            writer.writerows(rows)
        parse_paper(self.root, '1', tables=False)
        _, before = load_library(self.root)
        with fitz.open(pdf) as changed:
            changed.new_page().insert_text((50, 50), 'changed source')
            changed.saveIncr()
        engine, after = load_library(self.root)
        self.assertIn('1', after['document_issues'])
        self.assertNotIn('1', {c.paper_id for c in engine.chunks})
        self.assertEqual(before['document_versions']['2'], after['document_versions']['2'])
        gateway = regression.QA()
        session = self.store.new_session('stale', ['1'])
        with self.assertRaisesRegex(ValueError, '需更新'):
            Workspace(self.root, self.store, gateway).run(session, 'kidney')
        self.assertFalse(gateway.seen)
        session = self.store.new_session('unaffected', ['2'])
        self.assertEqual(Workspace(self.root, self.store, regression.QA()).run(session, 'kidney')['answer']['status'], 'answered')


if __name__ == '__main__':
    unittest.main()
