"""Observable retrieval branches, task routing and actual local HTTP contracts."""
import time
import unittest
from unittest.mock import patch
from biopaper.evidence_search import load_library
from biopaper.workspace_engine import Workspace, retrieve
import test_workspace_reliability as fixture


class TechnicalEvidence(unittest.TestCase):
    setUp = fixture.Reliability.setUp
    tearDown = fixture.Reliability.tearDown

    def test_hybrid_trace_exposes_both_branches_and_fusion_without_labels(self):
        engine, _ = load_library(self.root)
        found, detail = retrieve(engine, ['kidney'], ['1', '2'], fixture.QA(), 'hybrid', top_k=2)
        trace = detail['ranking_trace']
        self.assertEqual([b['kind'] for b in trace['branches']], ['bm25', 'dense'])
        self.assertEqual(trace['rrf_k'], 60)
        self.assertEqual([c['chunk_id'] for c in trace['final_evidence']], [c['chunk_id'] for c in found])
        self.assertTrue(all(c['paper_id'] in {'1', '2'} for b in trace['branches'] for c in b['candidates']))
        self.assertTrue(trace['fused_candidates'])
        self.assertNotIn('required_points', str(trace))

    def test_qa_path_skips_per_paper_agents_and_records_actual_skill(self):
        g = fixture.QA()
        result = Workspace(self.root, self.store, g).run(self.session, 'kidney方法')
        self.assertEqual(result['execution_path']['name'], 'evidence_qa')
        self.assertEqual(result['execution_path']['skills'], ['qa.md'])
        self.assertNotIn('analyst', [p for p, _ in g.seen])
        self.assertTrue(result['execution_path']['fact_verification'])
        self.assertTrue(result['execution_path']['coverage_audit'])

    def test_comparison_path_analyzes_every_selected_document(self):
        g = fixture.QA()
        result = Workspace(self.root, self.store, g).run(self.session, '比较 kidney', requested='compare')
        self.assertEqual(result['execution_path']['name'], 'per_paper_analysis')
        self.assertEqual(result['execution_path']['skills'], ['compare.md'])
        self.assertEqual({r['paper_id'] for r in result['matrix']}, {'1', '2', '10'})
        self.assertEqual(len([p for p, _ in g.seen if p == 'analyst']), 3)
        self.assertEqual(result['execution_path']['max_repair_rounds'], 1)

    def test_fastapi_jobs_idempotency_results_and_sse_replay(self):
        import biopaper.workspace_api as api
        from fastapi.testclient import TestClient
        with patch.object(api, 'ROOT', self.root), patch.object(api, 'Gateway', side_effect=lambda *a, **kw: fixture.QA()):
            with TestClient(api.app) as client:
                self.assertEqual(client.get('/health').json()['status'], 'ok')
                session = client.post('/sessions', json={'title': 'API proof', 'papers': ['1']})
                self.assertEqual(session.status_code, 200)
                sid = session.json()['session_id']
                url = f'/sessions/{sid}/jobs'
                payload = {'question': 'kidney方法'}
                first = client.post(url, json=payload, headers={'Idempotency-Key': 'proof-1'})
                self.assertEqual(first.status_code, 202)
                second = client.post(url, json=payload, headers={'Idempotency-Key': 'proof-1'})
                self.assertEqual(first.json()['job_id'], second.json()['job_id'])
                self.assertFalse(second.json()['created_new'])
                self.assertEqual(client.post(url, json={'question': 'different'}, headers={'Idempotency-Key': 'proof-1'}).status_code, 409)
                jid = first.json()['job_id']
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    state = client.get('/jobs/' + jid).json()['state']
                    if state in ('succeeded', 'failed', 'cancelled'):
                        break
                    time.sleep(.03)
                self.assertEqual(state, 'succeeded')
                answer = client.get('/jobs/' + jid + '/result')
                self.assertEqual(answer.status_code, 200)
                self.assertEqual(answer.json()['effective_scope'], ['1'])
                events = client.get('/jobs/' + jid + '/events')
                self.assertIn('text/event-stream', events.headers['content-type'])
                ids = [int(line[4:]) for line in events.text.splitlines() if line.startswith('id: ')]
                self.assertTrue(ids)
                replay = client.get('/jobs/' + jid + '/events', headers={'Last-Event-ID': str(ids[-1])})
                self.assertNotIn('id: ', replay.text)
                self.assertEqual(len(api.app.state.job_service.store.messages(sid)), 2)


if __name__ == '__main__':
    unittest.main()
