"""Controlled transport fixture, not a language model."""
class FakeGateway:
    model = 'functional-fixture'
    calls = []
    fail_second = False
    analyst_calls = 0

    def chat(self, instruction, data, purpose):
        if purpose == 'planner':
            return {'task': 'compare', 'standalone_question': data['question'], 'queries': ['kidney perfusion'], 'clarification': ''}
        if purpose == 'analyst':
            self.analyst_calls += 1
            if self.fail_second and self.analyst_calls == 2:
                raise RuntimeError('simulated interruption')
            return {'fields': [{'field': 'method', 'text': 'fixture finding', 'citations': [data['evidence'][0]['chunk_id']]}], 'missing': ''}
        if purpose == 'synthesis':
            return {'status': 'answered', 'claims': [{'text': 'fixture summary', 'citations': [data['evidence'][0]['chunk_id']]}], 'reason': ''}
        if purpose.startswith('verifier'):
            return {'unsupported_indices': [], 'support_checks': [
                {'index': c['index'], 'span_ids': [c['cited_evidence'][0]['source_spans'][0]['span_id']]}
                for c in data['checks']], 'notes': 'fixture only; not semantic evaluation'}
        if purpose == 'rerank':
            return {'ordered_ids': [c['chunk_id'] for c in reversed(data['evidence'])]}
        if purpose == 'repair_queries':
            return {'queries': ['kidney perfusion methods']}
        if purpose == 'coverage':
            # Transport fixture only; semantic coverage is tested separately.
            contract=data.get('contract') or [{'id':'R1','request_quote':data['question'],'requirement':'回答原始问题'}]
            return {'requirements':[{**r,'status':'covered' if data['claims'] else 'missing',
                                     'claim_indices':[0] if data['claims'] else []} for r in contract]}
        raise AssertionError(purpose)

    def embeddings(self, texts):
        # Controlled vectors for transport-independent fusion smoke checking.
        return [[1., 0.] if 'kidney' in t else [0., 1.] for t in texts]
