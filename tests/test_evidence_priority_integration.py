import unittest
from biopaper.evidence_search import BM25,Chunk
from biopaper.workspace_engine import retrieve

class FakeGateway:
    retrieval_policy='evidence_priority'
    precision_profile={'profile':'raw30','feedback':False}
    model='test-model'
    vector_backend='numpy'
    def __init__(self,fail=False):self.chat_calls=0;self.fail=fail
    def embeddings(self,texts):return [[1.,.2 if '7' in t else .4] for t in texts]
    def chat(self,instruction,data,purpose):
        self.chat_calls+=1
        if self.fail:raise RuntimeError('model timeout')
        return {'ordered_indices':list(reversed(range(len(data['passages'])))),'witnesses':[]}

class EvidencePriorityIntegration(unittest.TestCase):
    def setUp(self):
        self.engine=BM25([Chunk('1:p1:c0','1','Study',1,'Cells were transferred on day 7.','methods'),
                          Chunk('1:p2:c0','1','Study',2,'Results showed a functional network.','results')])

    def test_explicit_rerank_switch_routes_to_new_client_and_reports_actual_model(self):
        g=FakeGateway();result,detail=retrieve(self.engine,['cell transfer'],['1'],g,mode='hybrid',rerank=True,top_k=5)
        self.assertEqual(detail['ranking']['policy'],'evidence_priority');self.assertEqual(detail['rerank'],'llm')
        self.assertEqual(detail['ranking']['model'],'test-model');self.assertEqual(g.chat_calls,1)
        self.assertEqual({e['chunk_id'] for e in result},{'1:p1:c0','1:p2:c0'})

    def test_unchecked_switch_keeps_original_retrieval_without_new_chat_calls(self):
        g=FakeGateway();result,detail=retrieve(self.engine,['cell transfer'],['1'],g,mode='hybrid',rerank=False,top_k=5)
        self.assertEqual(g.chat_calls,0);self.assertEqual(detail['ranking']['policy'],'legacy')

    def test_failed_optional_ranking_preserves_every_original_source(self):
        base,_=retrieve(self.engine,['cell transfer'],['1'],FakeGateway(),mode='hybrid',rerank=False,top_k=5)
        result,detail=retrieve(self.engine,['cell transfer'],['1'],FakeGateway(fail=True),mode='hybrid',rerank=True,top_k=5)
        self.assertEqual(result,base);self.assertEqual(detail['ranking']['policy'],'legacy_fallback')

if __name__=='__main__':unittest.main()
