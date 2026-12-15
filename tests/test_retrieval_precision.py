import unittest
from dataclasses import asdict
from biopaper.evidence_search import BM25,Chunk,chunk_document
from biopaper.retrieval_precision import PrecisionIndex,validate_context_rows,rank_with

class FakeVectors:
    def embeddings(self,texts):return [[1.,.2 if 'transfer' in s.lower() else .5] for s in texts]

class PrecisionTests(unittest.TestCase):
    def setUp(self):
        self.a=Chunk('1:p1:c0','1','Study A',1,'Cells were transferred on day 7.','methods')
        self.b=Chunk('2:p1:c0','2','Study B',1,'Unrelated background on culture.','introduction')
        self.engine=BM25([self.a,self.b])

    def test_context_witness_cannot_come_from_a_different_paper(self):
        rows=[{'id':self.a.chunk_id,'context':'This passage concerns transfer timing.','witnesses':[{'page':1,'quote':self.b.text}]}]
        with self.assertRaisesRegex(ValueError,'same paper'):
            validate_context_rows(rows,[self.a],{('1',1):self.a.text,('2',1):self.b.text})

    def test_context_cannot_introduce_absent_numeric_conditions(self):
        rows=[{'id':self.a.chunk_id,'context':'Transfer occurs on day 999.','witnesses':[{'page':1,'quote':self.a.text}]}]
        with self.assertRaisesRegex(ValueError,'number absent'):
            validate_context_rows(rows,[self.a],{('1',1):self.a.text})

    def test_context_search_keeps_original_evidence_and_hard_scope(self):
        contexts={self.a.chunk_id:{'context':'Renal transfer protocol.'},self.b.chunk_id:{'context':'Other study.'}}
        idx=PrecisionIndex(self.engine,contexts)
        found=idx.pool(['renal'],['1'],FakeVectors(),30,True)
        self.assertTrue(found);self.assertTrue(all(r['paper_id']=='1' for r in found))
        self.assertEqual(found[0]['text'],self.a.text)
        self.assertNotIn('Renal transfer protocol',found[0]['text'])

    def test_evidence_window_can_find_late_source_without_using_reference_labels(self):
        text='General background and tissue culture. '*110+'\n\nCells were transferred on day 7 for dextran permeability measurement. '+'Additional details. '*25
        chunks=chunk_document('--- Page 3 ---\n'+text,'1','Study',1200,180)
        idx=PrecisionIndex(BM25(chunks));window=idx.evidence_window(asdict(chunks[0]),['dextran permeability transfer'])
        self.assertIn('dextran permeability',window['text']);self.assertLessEqual(len(window['text']),1800)
        self.assertEqual(window['page'],3);self.assertEqual(window['paper_id'],'1')
        self.assertTrue(window['context_ids'])

    def test_llm_cannot_rank_fabricated_evidence_ids(self):
        class Fake:
            def chat(self,*args):return {'ordered_indices':[999],'witnesses':[]}
        with self.assertRaisesRegex(ValueError,'permutation'):
            rank_with(Fake(),None,'question',[asdict(self.a)],'llm')

    def test_llm_support_quote_must_appear_in_passage(self):
        class Fake:
            def chat(inner,*args):return {'ordered_indices':[0],'witnesses':[{'index':0,'sentence':999}]}
        with self.assertRaisesRegex(ValueError,'witness'):
            rank_with(Fake(),None,'question',[asdict(self.a)],'llm')

    def test_empty_scope_is_never_reinterpreted_as_entire_library(self):
        with self.assertRaisesRegex(ValueError,'scope'):
            PrecisionIndex(self.engine).pool(['transfer'],[],FakeVectors())

if __name__=='__main__':unittest.main()
