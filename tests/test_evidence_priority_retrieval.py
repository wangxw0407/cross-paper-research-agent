import unittest
from unittest.mock import patch
from dataclasses import asdict
from biopaper.evidence_search import Chunk,BM25
from biopaper.evidence_priority_retrieval import EvidencePriorityRetriever,corpus_identity

class EvidencePriorityTests(unittest.TestCase):
    def setUp(self):
        self.chunk=Chunk('1:p1:c0','1','Title',1,'The cells were transferred on day 7.')
        self.engine=BM25([self.chunk]);self.baseline=[asdict(self.chunk)]

    def test_contexts_cannot_be_reused_after_source_changes(self):
        bundle={'corpus_identity':corpus_identity(self.engine),'contexts':{}}
        changed=BM25([Chunk(self.chunk.chunk_id,'1','Title',1,'Changed original source.')])
        with self.assertRaisesRegex(ValueError,'different source version'):
            EvidencePriorityRetriever(changed,object(),profile='context30',context_bundle=bundle)

    def test_optional_model_failure_retains_all_original_sources(self):
        retriever=EvidencePriorityRetriever(self.engine,object())
        with patch('biopaper.evidence_priority_retrieval.candidate_pool',side_effect=RuntimeError('timeout')):
            result,detail=retriever.rank('question',['query'],['1'],self.baseline)
        self.assertEqual(result,self.baseline);self.assertEqual(detail['status'],'legacy_fallback')

    def test_scope_validation_happens_before_model_requests(self):
        retriever=EvidencePriorityRetriever(self.engine,object())
        with self.assertRaisesRegex(ValueError,'scope'):
            retriever.rank('question',['query'],['2'],self.baseline)

    def test_alternative_provider_requires_explicit_transport(self):
        with self.assertRaisesRegex(ValueError,'own explicitly configured'):
            EvidencePriorityRetriever(self.engine,object(),ranker='qwen')

    def test_optional_gap_failure_retains_already_ranked_evidence(self):
        second=Chunk('1:p2:c0','1','Title',2,'Specific supporting result.')
        engine=BM25([self.chunk,second])
        class G:
            def chat(self,*args):raise RuntimeError('optional gap grader timeout')
        retriever=EvidencePriorityRetriever(engine,G(),feedback=True)
        ranking=[asdict(second),asdict(self.chunk)]
        with patch('biopaper.evidence_priority_retrieval.candidate_pool',return_value=ranking),patch('biopaper.evidence_priority_retrieval.rank_with',return_value=ranking):
            result,detail=retriever.rank('question',['query'],['1'],self.baseline)
        self.assertEqual(result[0]['chunk_id'],second.chunk_id)
        self.assertEqual(detail['feedback_status'],'original_ranked_evidence_retained')
        self.assertEqual(detail['status'],'completed')

if __name__=='__main__':unittest.main()
