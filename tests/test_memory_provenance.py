"""Behavioral regressions for consumed-memory lineage and explicit scope switches."""
import json
import unittest
from biopaper.workspace_engine import Workspace
import test_workspace_reliability as fixture


class MemoryProvenance(unittest.TestCase):
    setUp = fixture.Reliability.setUp
    tearDown = fixture.Reliability.tearDown

    def ask(self, question='只看第一篇 kidney方法', gateway=None):
        return Workspace(self.root, self.store, gateway or fixture.QA()).run(self.session, question)

    def test_explicit_scope_switch_does_not_send_other_paper_history_to_planner(self):
        first = self.ask()
        for question in ('只看第二篇 kidney方法', '只看第二篇，请说明这篇的kidney方法'):
            with self.subTest(question=question):
                g = fixture.QA()
                second = self.ask(question, g)
                history = next(d['history'] for p, d in g.seen if p == 'planner')
                self.assertTrue(all(set(t['scope']) <= {'2'} for t in history['recent_turns']))
                self.assertEqual(second['effective_scope'], ['2'])

    def test_followup_records_claim_dependencies_that_it_actually_consumed(self):
        first = self.ask()
        second = self.ask('继续说明 kidney方法')
        deps = second.get('memory_dependencies', [])
        self.assertIn(first['task_id'], [d['task_id'] for d in deps])
        self.assertTrue(all(d['claim_hashes'] for d in deps))

    def test_correction_invalidates_derived_answer_and_next_planner_context(self):
        first = self.ask()
        second = self.ask('继续说明 kidney方法')
        self.store.add_feedback(first['task_id'], '证据不支持', 'not source evidence', 0)
        corrected = self.store.corrected_result(self.store.task(second['task_id'])['result'])
        self.assertEqual(corrected['answer']['claims'], [])
        self.assertTrue(corrected.get('memory_dependency_invalidated'))
        g = fixture.QA()
        self.ask('继续说明 kidney方法', g)
        history = next(d['history'] for p, d in g.seen if p == 'planner')
        self.assertNotIn(second['task_id'], [t['task'] for t in history['recent_turns']])
        self.assertNotIn('not source evidence', json.dumps(history))

    def test_correction_invalidates_transitive_dependencies(self):
        first = self.ask()
        second = self.ask('继续说明 kidney方法')
        third = self.ask('再继续说明 kidney方法')
        self.store.add_feedback(first['task_id'], '证据不支持', '', 0)
        for task in (second, third):
            self.assertTrue(self.store.corrected_result(self.store.task(task['task_id'])['result']).get('memory_dependency_invalidated'))

    def test_unrelated_document_history_remains_usable_after_correction(self):
        first = self.ask()
        other = self.ask('只看第二篇 kidney方法')
        self.store.add_feedback(first['task_id'], '证据不支持', '', 0)
        corrected = self.store.corrected_result(self.store.task(other['task_id'])['result'])
        self.assertTrue(corrected['answer']['claims'])
        self.assertFalse(corrected.get('memory_dependency_invalidated'))

    def test_saved_raw_result_is_preserved_for_audit(self):
        first = self.ask()
        second = self.ask('继续说明 kidney方法')
        raw_before = self.store.task(second['task_id'])['result']
        self.store.add_feedback(first['task_id'], '证据不支持', '', 0)
        self.store.corrected_result(self.store.task(second['task_id'])['result'])
        self.assertEqual(raw_before, self.store.task(second['task_id'])['result'])

    def test_legacy_result_without_lineage_is_conservatively_quarantined(self):
        first = self.ask()
        second = self.ask('继续说明 kidney方法')
        legacy = self.store.task(second['task_id'])['result']
        legacy.pop('memory_dependencies', None)
        legacy['memory_info']['recalled_tasks'] = []
        with self.store.db() as db:
            db.execute('UPDATE tasks SET result=? WHERE id=?', (json.dumps(legacy), second['task_id']))
        self.store.add_feedback(first['task_id'], '证据不支持', '', 0)
        self.assertTrue(self.store.corrected_result(legacy).get('memory_dependency_invalidated'))


if __name__ == '__main__':
    unittest.main()
