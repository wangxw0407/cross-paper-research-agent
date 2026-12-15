"""Regression coverage for scope, context memory, repair, atomic completion."""
import csv
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from biopaper.workspace_engine import Workspace, resolve_turn_scope, validated_chat
from biopaper.workspace_store import Store
from biopaper.evidence_search import load_library
from support.fake_gateway import FakeGateway


class QA(FakeGateway):
    def __init__(self):
        self.calls = []
        self.analyst_calls = 0
        self.seen = []

    def chat(self, instruction, data, purpose):
        self.seen.append((purpose, data))
        if purpose == 'planner':
            return {'task': 'qa', 'standalone_question': data['question'], 'queries': ['kidney'], 'paper_ids': [], 'clarification': ''}
        return super().chat(instruction, data, purpose)


class Reliability(unittest.TestCase):
    def setUp(self):
        parent = Path(__file__).parent / '.tmp'
        parent.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=parent)
        self.root = Path(self.temp.name)
        (self.root / 'skills').mkdir()
        for skill in ('qa', 'report', 'compare', 'gaps'):
            (self.root / 'skills' / (skill + '.md')).write_text('fixture', encoding='utf-8')
        with (self.root / 'papers_manifest.csv').open('w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=['id', 'title', 'text_path'])
            writer.writeheader()
            for paper in ('1', '2', '10'):
                (self.root / (paper + '.txt')).write_text('--- Page 1 ---\nkidney perfusion ' + paper, encoding='utf-8')
                writer.writerow({'id': paper, 'title': 'P' + paper, 'text_path': paper + '.txt'})
        self.store = Store(self.root)
        self.session = self.store.new_session('test', ['1', '2', '10'])

    def tearDown(self):
        self.temp.cleanup()

    def run_qa(self, question, gateway=None, **kwargs):
        return Workspace(self.root, self.store, gateway or QA()).run(self.session, question, **kwargs)

    def test_narrow_followup_and_reset(self):
        result = self.run_qa('只看第二篇 kidney')
        self.assertEqual(result['effective_scope'], ['2'])
        self.assertEqual({e['paper_id'] for e in result['evidence']}, {'2'})
        followup = self.run_qa('继续说说 kidney')
        self.assertEqual(followup['effective_scope'], ['2'])
        self.assertEqual(self.run_qa('全部文献 kidney')['effective_scope'], ['1', '2', '10'])

    def test_scope_cannot_escape_and_ordinal_order(self):
        self.assertEqual(resolve_turn_scope('第三篇', ['1', '10', '2'], None), ['10'])
        for question in ('paper 999', '第十二篇'):
            with self.assertRaises(ValueError):
                resolve_turn_scope(question, ['1', '2'], None)
        with self.assertRaises(ValueError):
            resolve_turn_scope('这篇', ['1', '2'], ['1', '2'])

    def test_model_scope_is_hard_filter(self):
        class Narrow(QA):
            def chat(self, instruction, data, purpose):
                value = super().chat(instruction, data, purpose)
                if purpose == 'planner': value['paper_ids'] = ['10']
                return value
        self.assertEqual(self.run_qa('关注特定论文 kidney', Narrow())['effective_scope'], ['10'])

    def test_json_repair_and_bounded_failure(self):
        class Broken:
            count = 0
            def chat(self, *args):
                self.count += 1
                if self.count == 1: raise ValueError('invalid JSON')
                return {'ok': True}
        gateway = Broken()
        self.assertEqual(validated_chat(gateway, '', {}, 'x', lambda v: None), {'ok': True})
        self.assertEqual(gateway.count, 2)
        class AlwaysBroken(Broken):
            def chat(self, *args):
                self.count += 1
                raise ValueError('invalid JSON')
        gateway = AlwaysBroken()
        with self.assertRaises(ValueError): validated_chat(gateway, '', {}, 'x', lambda v: None)
        self.assertEqual(gateway.count, 2)

    def test_transport_failure_not_schema_retry(self):
        class Network:
            count = 0
            def chat(self, *args):
                self.count += 1
                raise RuntimeError('network')
        gateway = Network()
        with self.assertRaises(RuntimeError): validated_chat(gateway, '', {}, 'x', lambda v: None)
        self.assertEqual(gateway.count, 1)

    def test_atomic_finish_rollback_resume_idempotence(self):
        with self.store.db() as db:
            db.execute("CREATE TRIGGER fail_assistant BEFORE INSERT ON messages WHEN NEW.role='assistant' BEGIN SELECT RAISE(ABORT, 'injected'); END;")
        with self.assertRaises(RuntimeError): self.run_qa('kidney')
        task = self.store.tasks(self.session)[0]['id']
        self.assertEqual(self.store.messages(self.session), [])
        self.assertEqual(self.store.task(task)['status'], 'failed')
        with self.store.db() as db: db.execute('DROP TRIGGER fail_assistant')
        gateway = QA()
        result = self.run_qa('kidney', gateway, resume=task)
        self.assertEqual(gateway.seen, [], 'already-generated result must be reused')
        self.assertEqual([m['role'] for m in self.store.messages(self.session)], ['user', 'assistant'])
        self.run_qa('kidney', resume=task)
        self.assertEqual(len(self.store.messages(self.session)), 2)
        self.assertEqual(self.store.task(task)['result'], result)

    def test_preferences_frozen_on_resume(self):
        self.store.set_preference('style', 'old')
        class FailSynthesis(QA):
            def chat(self, instruction, data, purpose):
                if purpose == 'synthesis': raise RuntimeError('interrupted')
                return super().chat(instruction, data, purpose)
        with self.assertRaises(RuntimeError): self.run_qa('kidney', FailSynthesis())
        task = self.store.tasks(self.session)[0]['id']
        self.store.set_preference('style', 'new')
        gateway = QA()
        self.run_qa('kidney', gateway, resume=task)
        data = next(data for purpose, data in gateway.seen if purpose == 'synthesis')
        self.assertEqual(data['preferences']['style'], 'old')

    def test_context_provenance_budget_staleness_and_clear(self):
        self.run_qa('kidney')
        _, stats = load_library(self.root)
        memory = self.store.memory_context(self.session, stats['fingerprint'], budget=1000)
        self.assertLessEqual(memory['context_characters'], 1000)
        self.assertTrue(memory['recent_turns'][0]['claims'][0]['citations'])
        self.assertEqual(self.store.memory_context(self.session, 'changed')['recent_turns'], [])
        other = self.store.new_session('other', ['1'])
        self.assertEqual(self.store.memory_context(other, stats['fingerprint'])['recent_turns'], [])
        self.assertTrue(self.store.analysis_memory(self.session, stats['fingerprint'], 'fixture summary'))
        self.store.delete_session(self.session)
        self.assertEqual(self.store.memory_context(self.session, stats['fingerprint'])['recent_turns'], [])

    def test_uncited_matrix_fields_are_not_facts(self):
        class Uncited(QA):
            def chat(self, instruction, data, purpose):
                value = super().chat(instruction, data, purpose)
                if purpose == 'analyst':
                    value['fields'].append({'field': 'unsupported', 'text': 'An uncited assertion', 'citations': []})
                return value
        result = self.run_qa('compare kidney', Uncited(), requested='compare')
        for row in result['matrix']:
            self.assertIn('unsupported', row['missing_fields'])
            self.assertNotIn('An uncited assertion', json.dumps(row))
            self.assertTrue(all(f['citations'] for f in row['fields']))

    def test_full_workflow_recovers_planner_json(self):
        class BadPlanner(QA):
            broken = False
            def chat(self, instruction, data, purpose):
                if purpose == 'planner' and not self.broken:
                    self.broken = True
                    raise ValueError('invalid JSON')
                if purpose == 'planner:repair': purpose = 'planner'
                return super().chat(instruction, data, purpose)
        self.assertEqual(self.run_qa('kidney', BadPlanner())['answer']['status'], 'answered')


if __name__ == '__main__':
    unittest.main()
