import io,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from biopaper.evidence_search import BM25,Chunk
from biopaper.retrieval_ranker import candidate_pool,diverse_pages,weighted_rrf,rewrite_queries,preserve_task_evidence,retain_baseline
from biopaper.model_gateway import Gateway
from support.metrics import metrics

class Vectors:
    def embeddings(self,texts):return [[1.,0.] for t in texts]

class RankingChecks(unittest.TestCase):
    def test_reranking_cannot_discard_or_shorten_original_evidence(self):
        old=[{'chunk_id':'a','text':'full original expanded context','context_ids':['a','b']},
             {'chunk_id':'z','text':'secondary same-page evidence','context_ids':['z']}]
        prefix=[{'chunk_id':'a','text':'shorter'}, {'chunk_id':'c','text':'new relevant evidence'}]
        result=retain_baseline(prefix,old)
        self.assertEqual([e['chunk_id'] for e in result],['a','c','z'])
        self.assertEqual(result[0],old[0]);self.assertEqual(result[-1],old[1])
        result[0]['text']='changed';self.assertEqual(old[0]['text'],'full original expanded context')

    def test_integrated_policy_preserves_scope_and_original_sources_and_degrades_honestly(self):
        from biopaper.workspace_engine import retrieve
        chunks=[Chunk(str(i),'p' if i<10 else 'outside','Paper',i+1,'kidney study evidence '+str(i),end=23) for i in range(12)]
        engine=BM25(chunks)
        class Dedicated(Vectors):
            retrieval_policy='preserved_rerank'
            def rerank_documents(self,q,docs):return [{'index':i,'relevance_score':i} for i in reversed(range(len(docs)))]
        original=retrieve(engine,['kidney'],['p'],Vectors(),'hybrid',top_k=5,question='kidney')[0]
        chosen,detail=retrieve(engine,['kidney'],['p'],Dedicated(),'hybrid',rerank=True,top_k=5,question='kidney')
        by={e['chunk_id']:e for e in chosen}
        self.assertTrue(all(by[e['chunk_id']]['text']==e['text'] for e in original))
        self.assertEqual({e['paper_id'] for e in chosen},{'p'})
        self.assertEqual(detail['ranking']['policy'],'preserved_rerank')
        with patch.object(Dedicated,'rerank_documents',side_effect=RuntimeError('connection failure')):
            fallback,failed=retrieve(engine,['kidney'],['p'],Dedicated(),'hybrid',rerank=True,top_k=5,question='kidney')
        self.assertEqual(fallback,original);self.assertEqual(failed['ranking']['policy'],'legacy_fallback')
        self.assertEqual(failed['rerank'],'off')
        with patch.object(Dedicated,'rerank_documents',side_effect=AssertionError('Default must not call reranker')):
            default,detail=retrieve(engine,['kidney'],['p'],Dedicated(),'hybrid',top_k=5,question='kidney')
        self.assertEqual(default,original);self.assertEqual(detail['ranking']['policy'],'legacy')

    def test_task_evidence_preservation_is_bounded_and_keeps_other_pages(self):
        engine=BM25([])
        hit=lambda page,reason='':{'chunk_id':str(page),'paper_id':'p','page':page,'title':'P','text':'verbatim '+str(page),'retrieval_reason':reason,'context_ids':[str(page)]}
        baseline=[hit(p,'quantitative_cell_input_methods') for p in [7,8,9]]
        result=preserve_task_evidence(engine,baseline,[hit(p) for p in [1,2,3,4,5]],5)
        self.assertEqual([r['page'] for r in result],[7,8,1,2,3])
    def test_supplement_survives_candidate_cutoff_and_scope_is_enforced(self):
        chunks=[Chunk(str(i),'a','A',i+1,'scientific passage '+str(i)) for i in range(40)]
        engine=BM25(chunks);extra={'chunk_id':'39','paper_id':'a','title':'A','page':40,'text':chunks[-1].text}
        pool=candidate_pool(engine,['unmatchedword'],['a'],Vectors(),extra=[extra])
        self.assertEqual(len(pool),30);self.assertIn('39',{c['chunk_id'] for c in pool})
        with self.assertRaises(ValueError):candidate_pool(engine,['x'],['a'],Vectors(),extra=[{**extra,'paper_id':'b','chunk_id':'outside'}])

    def test_diversity_preserves_verbatim_text_and_distinct_pages(self):
        chunks=[Chunk('a','p','P',1,'first evidence.',start=0,end=15),
                Chunk('b','p','P',1,'second evidence.',start=16,end=32),Chunk('c','p','P',2,'another page.',end=13)]
        engine=BM25(chunks)
        hits=[{'chunk_id':c.chunk_id,'paper_id':c.paper_id,'title':c.title,'page':c.page,'text':c.text} for c in chunks]
        result=diverse_pages(engine,hits,2)
        self.assertEqual([r['page'] for r in result],[1,2])
        self.assertIn('first evidence.',result[0]['text']);self.assertIn('second evidence.',result[0]['text'])

    def test_weighted_fusion_does_not_mutate_inputs(self):
        a={'chunk_id':'a'};b={'chunk_id':'b'}
        result=weighted_rrf([[a,b],[b,a]],[2.,1.])
        self.assertEqual(result[0]['chunk_id'],'a');self.assertNotIn('fusion_score',a)

    def test_page_hit_cannot_masquerade_as_reference_quote_coverage(self):
        refs=[{'paper_id':'p','page':1,'quote':'The treatment lasted eight days.'}]
        result=metrics([{'paper_id':'p','page':1,'text':'An unrelated introduction.'}],refs)
        self.assertEqual(result['page_recall'],1);self.assertEqual(result['quote_recall'],0)

    def test_five_slots_cannot_cover_six_distinct_reference_pages(self):
        refs=[{'paper_id':'p','page':i,'quote':str(i)} for i in range(1,7)]
        hits=[{'paper_id':'p','page':i,'text':str(i)} for i in range(1,6)]
        result=metrics(hits,refs);self.assertEqual(result['page_recall'],5/6);self.assertEqual(result['page_recall_ceiling'],5/6)

    def test_query_refinement_restores_explicit_inputs_without_gold(self):
        class Rewriter:
            seen=None
            def chat(self,instruction,data,purpose):self.seen=data;return {'queries':['dextran assay protocol']}
        gateway=Rewriter();value=rewrite_queries(gateway,'70 kDa Dextran怎样处理？',{'p':'Paper'})
        self.assertIn('70 kDa',value['queries'][0]);self.assertEqual(set(gateway.seen),{'question','available_titles'})

class RerankTransport(unittest.TestCase):
    def make(self,path):
        root=Path(path);(root/'.env').write_text('CHAT_BASE_URL=https://api.deepseek.com\nCHAT_API_KEY=chat-fixture-key\nCHAT_MODEL=deepseek-v4-pro\nEMBEDDING_BASE_URL=https://llmapi.paratera.com/v1\nEMBEDDING_API_KEY=embedding-fixture-key\n',encoding='utf-8')
        return Gateway(root,None)
    def test_reranker_uses_school_credential_and_its_own_endpoint(self):
        with tempfile.TemporaryDirectory() as directory:
            gateway=self.make(directory)
            response={'results':[{'index':1,'relevance_score':.9},{'index':0,'relevance_score':.1}],'usage':{'total_tokens':10}}
            with patch('biopaper.model_gateway.urllib.request.urlopen',return_value=io.BytesIO(json.dumps(response).encode())) as request:
                order=gateway.rerank_documents('question',['one','two'])
            sent=request.call_args.args[0]
            self.assertEqual(sent.full_url,'https://llmapi.paratera.com/v1/p002/rerank')
            self.assertEqual(sent.get_header('Authorization'),'Bearer embedding-fixture-key')
            self.assertEqual(order[0]['index'],1)

    def test_policy_falls_back_on_other_provider_and_is_in_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            (root/'model_settings.json').write_text('{"retrieval_policy":"preserved_rerank"}',encoding='utf-8')
            self.assertEqual(Gateway(root,None).configuration()['retrieval_policy'],'legacy')
            gateway=self.make(directory)
            self.assertEqual(gateway.configuration()['retrieval_policy'],'preserved_rerank')

    def test_school_profile_ui_does_not_stack_a_second_llm_reranker(self):
        from streamlit.testing.v1 import AppTest
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            self.make(directory)
            (root/'model_settings.json').write_text('{"retrieval_policy":"preserved_rerank"}',encoding='utf-8')
            script='from pathlib import Path\nfrom biopaper.ui_analysis import analysis_settings\n'+f'analysis_settings(Path({root.as_posix()!r}))\n'
            app=AppTest.from_string(script).run()
            self.assertFalse(app.exception)
            self.assertTrue(any('默认保留原检索' in c.value for c in app.caption))
            self.assertFalse(app.session_state['ws_saved_options']['rerank'])
            self.assertEqual(len(app.checkbox),1)
            app.checkbox[0].check().run()
            self.assertTrue(app.session_state['ws_saved_options']['rerank'])
    def test_duplicate_or_nonfinite_results_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            gateway=self.make(directory)
            for rows in [[{'index':0,'relevance_score':1},{'index':0,'relevance_score':.5}],
                         [{'index':0,'relevance_score':float('nan')},{'index':1,'relevance_score':1}]]:
                gateway.request=lambda *args:{'results':rows}
                with self.assertRaises(ValueError):gateway.rerank_documents('q',['one','two'])

if __name__=='__main__':unittest.main()
