import unittest
from unittest.mock import patch
from biopaper.evidence_search import BM25,Chunk
from biopaper.task_retrieval import task_profile,TaskAdaptiveRetriever

class TaskRetrieval(unittest.TestCase):
    def setUp(self):
        self.engine=BM25([Chunk('1:p1:c0','1','Example',1,'Original source.')])
        self.baseline=[vars(self.engine.chunks[0])]
        self.adapter=TaskAdaptiveRetriever(self.engine,object())

    def test_routing_uses_task_and_unknown_tasks_stay_on_existing_path(self):
        for task in ['compare','report','gaps']:self.assertEqual(task_profile(task),'parent_child')
        for task in ['qa','unknown','I05','Q01']:self.assertEqual(task_profile(task),'v55')

    def test_failed_optional_ranking_preserves_original_evidence(self):
        with patch('biopaper.task_retrieval.candidate_pool',side_effect=RuntimeError('service timeout')):
            result,detail=self.adapter.rank('question',['query'],['1'],'qa',self.baseline)
        self.assertEqual(result,self.baseline)
        self.assertEqual(detail['status'],'legacy_fallback')
        self.assertIsNone(self.adapter.index)

    def test_out_of_scope_baseline_is_rejected_before_network_or_index_work(self):
        with self.assertRaisesRegex(ValueError,'escaped scope'):
            self.adapter.rank('question',['query'],['2'],'compare',self.baseline)
        self.assertIsNone(self.adapter.index)

    def test_empty_scope_cannot_expand_to_entire_library(self):
        with self.assertRaisesRegex(ValueError,'nonempty'):
            self.adapter.rank('question',['query'],[],'qa',self.baseline)

if __name__=='__main__':unittest.main()
