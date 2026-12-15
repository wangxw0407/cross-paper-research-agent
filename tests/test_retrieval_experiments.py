import unittest
from biopaper.evidence_search import BM25, Chunk
from biopaper.retrieval_experiments import MultiGranularityIndex, contextual_text, compact_evidence, coverage_select, mmr_select


class FakeVectors:
    def embeddings(self, texts):
        return [[1., .1 if 'kidney' in t.lower() else 1.] for t in texts]


class RetrievalExperiments(unittest.TestCase):
    def setUp(self):
        self.a=Chunk('1:p1:c0','1','Kidney protocol',1,'Cells assembled at day 7. Later samples were assessed for function.','methods')
        self.b=Chunk('2:p1:c0','2','Other study',1,'Cells were assembled. This is a different study.','results')
        self.engine=BM25([self.a,self.b]);self.index=MultiGranularityIndex(self.engine)

    def test_contextual_bm25_matches_document_context_but_returns_original_source(self):
        found=self.index.lexical('kidney protocol',['1'],'metadata')
        self.assertEqual(found[0]['chunk_id'],self.a.chunk_id)
        self.assertEqual(found[0]['text'],self.a.text)
        self.assertNotIn('Document:',found[0]['text'])

    def test_children_map_to_original_parent_and_cannot_escape_scope(self):
        found=self.index.lexical('assembled',['1'],'parent_child')
        self.assertTrue(found)
        self.assertTrue(all(x['paper_id']=='1' and x['chunk_id']==self.a.chunk_id for x in found))
        self.assertTrue(found[0]['matched_child_id'].startswith(self.a.chunk_id+':child:'))

    def test_pool_uses_same_parent_unit_and_is_bounded(self):
        pool=self.index.pool(['kidney'],['1'],FakeVectors(),'metadata',True,limit=1)
        self.assertEqual(len(pool),1);self.assertEqual(pool[0]['text'],self.a.text)
        self.assertEqual(pool[0]['chunk_id'],self.a.chunk_id)
        self.assertNotIn('context_ids',pool[0])
        self.assertEqual(self.index.pool(['kidney'],[],FakeVectors()),[])

    def test_coverage_keeps_model_top_hit_and_does_not_fabricate_missing_papers(self):
        ranked=[vars(self.a),vars(self.b)]
        found=coverage_select(ranked,self.index.parents,FakeVectors(),['kidney'],['1','2','999'])
        self.assertEqual(found[0]['chunk_id'],self.a.chunk_id)
        self.assertEqual({e['paper_id'] for e in found},{'1','2'})

    def test_context_budget_is_shared_and_original_text_is_not_mutated(self):
        item={**vars(self.a),'text':'x'*3000}
        result=compact_evidence([item]*10)
        self.assertEqual(len(result),5);self.assertEqual(sum(len(e['text']) for e in result),10000)
        self.assertEqual(len(item['text']),3000)

    def test_selectors_never_spend_two_positions_on_same_page(self):
        duplicate={**vars(self.a),'chunk_id':'1:p1:c99'}
        parents={**self.index.parents,duplicate['chunk_id']:self.a}
        ranked=[vars(self.a),duplicate,vars(self.b)]
        for result in [coverage_select(ranked,parents,FakeVectors(),['kidney'],['1','2']),
                       mmr_select(ranked,parents,FakeVectors())]:
            self.assertEqual(len(result),2)
            self.assertEqual({(r['paper_id'],r['page']) for r in result},{('1',1),('2',1)})

    def test_metrics_use_first_five_and_deduplicate_reference_pages(self):
        from support.evaluation_metrics import measurements
        items=[vars(self.b)]*5+[vars(self.a)]
        refs=[{'paper_id':'1','page':1,'quote':'Cells assembled'},
              {'paper_id':'1','page':1,'quote':'day 7'},
              {'paper_id':'2','page':1,'quote':'different study'}]
        m=measurements(items,refs)
        self.assertEqual(m['page_recall'],.5)
        self.assertEqual(m['mrr'],1.)
        self.assertEqual(m['quote_recall'],1/3)

    def test_index_module_cannot_read_gold_files_or_case_identifiers(self):
        import inspect; import ast; import biopaper.retrieval_experiments as retrieval_experiments
        tree=ast.parse(inspect.getsource(retrieval_experiments))
        names={node.id for node in ast.walk(tree) if isinstance(node,ast.Name)}
        self.assertFalse(names & {'open','Path','suite','reference_pages','reference_id','case_id'})

    def test_context_contains_no_synthesized_scientific_assertions(self):
        self.assertEqual(contextual_text(self.a),'Document: Kidney protocol\nSection: methods\nPassage:\n'+self.a.text)


if __name__=='__main__':unittest.main()
