import json
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from biopaper.scope_rules import resolve_turn_scope
from biopaper.evidence_search import BM25, Chunk, expand_evidence, continuation_evidence, load_library
from biopaper.citation_checks import tracer_conflicts, source_spans, named_source_conflict, synchrony_conflict, quantity_conflicts
from biopaper.workspace_engine import verify_answer, analyze_paper, retrieve, synthesize_answer


class SourceReliability(unittest.TestCase):
    names = {'1':['A research title','dECM'], '2':['B research title','Tekguc']}

    def test_uncited_absence_does_not_abort_other_cited_conclusion(self):
        class Draft:
            def chat(self,*args):return {'status':'answered','claims':[
                {'text':'Observed uptake.','citations':['a']},
                {'text':'The paper never reports any control.','citations':[]},
                {'text':'Incorrect citation.','citations':['foreign']}],'reason':''}
        result=synthesize_answer(Draft(),{'standalone_question':'method'},'', [{'chunk_id':'a','text':'Observed uptake.'}],[],
                                 {'leads':[],'preferences':{}},{'1'})
        self.assertEqual([c['text'] for c in result['claims']],['Observed uptake.'])
        self.assertEqual([c['index'] for c in result['excluded_invalid_citations']],[1,2])

    def test_retrieval_keeps_relevant_methods_inside_scope(self):
        chunks=[Chunk('result','1','A',1,'dextran uptake '*25,section='results',end=375),
                Chunk('method','1','A',2,'dextran injection method and input dose.',section='methods',end=40),
                Chunk('other','2','B',3,'dextran injection '*50,section='methods',end=900)]
        found,stats=retrieve(BM25(chunks),['dextran uptake'],['1'],None,top_k=1)
        self.assertEqual({c['chunk_id'] for c in found},{'result','method'})
        self.assertEqual(stats['methods_supplements'],1)

    def test_program_spans_reconstruct_verbatim_source(self):
        source={'chunk_id':'a','text':('First sentence has punctuation. Second sentence contains FITC-dextran 3 kDa. '*30)}
        spans=source_spans(source)
        self.assertEqual(''.join(s['text'] for s in spans),source['text'])
        self.assertEqual(len({s['span_id'] for s in spans}),len(spans))
        self.assertTrue(all(s['evidence_id']=='a' and len(s['text'])<=420 for s in spans))

    def test_timing_diagram_does_not_prove_exact_synchrony(self):
        self.assertTrue(synchrony_conflict('三维聚集与Dox同步启动，而非先后。',['Stage 2: 3D aggregation and Dox induction. Concurrent differentiation of two lineages.']))
        self.assertFalse(synchrony_conflict('三维聚集与Dox同步启动。',['We simultaneously initiated aggregation and Dox induction.']))
        self.assertFalse(synchrony_conflict('三维聚集和Dox属于同一阶段。',['Stage 2: 3D aggregation and Dox induction.']))

    def test_unsupported_numeric_duration_and_unit_equivalence(self):
        self.assertTrue(quantity_conflicts('NPC通常需要10–20天。',['MePCs were cultured for 2 days; Dox was added for 3 days.']))
        self.assertFalse(quantity_conflicts('在第14天加入并处理48小时。',['Treatment started at day 14 and continued for 2 days.']))
        self.assertFalse(quantity_conflicts('直径250 μm。',['The diameter was 250 µm.']))
        self.assertFalse(quantity_conflicts('培养3天，用3 kDa示踪。',['Cultured for three days in 3D, treated for 3 additional days, 3 kilodalton (kDa) dextran.']))

    def test_next_page_context_ignores_short_publisher_footer(self):
        chunks=[Chunk('last','1','A',7,'Scientific method and caveat.',start=0,end=500),
                Chunk('footer','1','A',7,'Downloaded from Wiley. Creative Commons License',start=400,end=600),
                Chunk('continued','1','A',8,'Cautiously interpreted as enhanced function.',start=0,end=100)]
        hits=[{**asdict(chunks[0]),'context_ids':['last']}]
        result=continuation_evidence(BM25(chunks),hits,['limitations'])
        self.assertEqual([r['chunk_id'] for r in result],['continued'])

    def test_named_study_cannot_cite_only_another_paper(self):
        evidence=[{'chunk_id':'a','paper_id':'1','document_names':['dECM']}, {'chunk_id':'b','paper_id':'2','document_names':['Tekguc']}]
        self.assertTrue(named_source_conflict({'text':'Tekguc uses this assay.','citations':['a']},evidence))
        self.assertFalse(named_source_conflict({'text':'Tekguc uses this assay.','citations':['b']},evidence))

    def test_single_paper_analysis_excludes_foreign_name_and_isolates_comparison_task(self):
        e={'chunk_id':'a','paper_id':'1','title':'Matrix paper','page':7,'text':'Culture medium dextran uptake.'}
        engine=BM25([]);engine.paper_names={'1':['dECM'],'2':['Tekguc']}
        class Analyst:
            calls=[]
            def chat(self,instruction,data,purpose):
                self.payload=data
                self.calls.append(purpose)
                name='dECM' if purpose=='analyst:repair' else 'Tekguc'
                return {'fields':[{'field':'method','text':name+' uses culture medium exposure.','citations':['a']}],'missing_fields':[],'missing':''}
        gateway=Analyst()
        row,_=analyze_paper('1',[e],{'task':'compare','standalone_question':'Compare dECM and Tekguc.','queries':['dECM Tekguc dextran'],'dimensions':['method']},'fixture',engine,gateway,'bm25',False,max_rounds=0)
        self.assertEqual(gateway.calls,['analyst'])
        self.assertEqual(row['fields'],[])
        self.assertIn('method',row['missing_fields'])
        self.assertNotIn('Tekguc',gateway.payload['question'])
        self.assertNotIn('Tekguc',str(gateway.payload['search_topics']))
        self.assertIn('dECM',str(gateway.payload['search_topics']))

    def test_verifier_selects_program_span_and_rejects_foreign_span(self):
        evidence=[{'chunk_id':key,'text':'Exact source sentence for '+key+'.'} for key in ('a','b')]
        answer={'status':'answered','claims':[{'text':'a fact','citations':['a']}]}
        class Judge:
            def __init__(self,key):self.key=key
            def chat(self,*args): return {'unsupported_indices':[],'support_checks':[{'index':0,'span_ids':[self.key+'::s0']}]}
        good=verify_answer(Judge('a'),answer,evidence)
        self.assertEqual(good['unsupported_indices'],[])
        self.assertEqual(good['support_checks'][0]['quotes'][0]['source_quote'],evidence[0]['text'])
        self.assertEqual(verify_answer(Judge('b'),answer,evidence)['unsupported_indices'],[0])

    def test_named_first_turn_other_paper_then_experiment(self):
        scope = {'1','2'}
        a = resolve_turn_scope('先说dECM这篇怎样做Dextran实验。', scope, None, ['2'], self.names)
        b = resolve_turn_scope('那另一篇呢？', scope, a, ['1'], self.names)
        c = resolve_turn_scope('这个实验的底物从哪里进入？', scope, b, ['1'], self.names)
        self.assertEqual((a,b,c), (['1'],['2'],['2']))

    def test_alias_not_substring_or_permission_to_expand_scope(self):
        self.assertEqual(resolve_turn_scope('nondECM方法', {'1','2'}, None, None, self.names), ['1','2'])
        with self.assertRaisesRegex(ValueError,'范围外'): resolve_turn_scope('Tekguc这篇', {'1'}, None, None, self.names)
        with self.assertRaisesRegex(ValueError,'指代不明确'): resolve_turn_scope('另一篇呢', {'1','2','3'}, ['1'], None, self.names)
        with self.assertRaisesRegex(ValueError,'多篇'): resolve_turn_scope('dECM这篇', {'1','2'}, None, None, {'1':['dECM'],'2':['dECM']})
        self.assertEqual(resolve_turn_scope('全部文献，不看dECM', {'1','2'}, None, None, self.names), ['2'])

    def test_alias_change_invalidates_plan_without_invalidating_source(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            (root/'papers_manifest.csv').write_text('id,title,text_path\n1,Title,a.txt\n',encoding='utf-8')
            (root/'a.txt').write_text('--- Page 1 ---\nsource text',encoding='utf-8')
            _,before=load_library(root)
            (root/'paper_aliases.json').write_text(json.dumps({'1':['dECM']}),encoding='utf-8')
            _,after=load_library(root)
            self.assertNotEqual(before['fingerprint'],after['fingerprint'])
            self.assertEqual(before['document_versions'],after['document_versions'])

    def test_expansion_prefers_following_methods_and_separately_cites_next_page(self):
        chunks=[Chunk('prev','1','A',1,'caption',start=0,end=1000),
                Chunk('hit','1','A',1,'method starts',start=820,end=2000),
                Chunk('next','1','A',1,'48 hours; delivery is from outside',start=1820,end=3000),
                Chunk('page2','1','A',2,'Tubular function is still immature.',start=0,end=100)]
        engine=BM25(chunks)
        expanded=expand_evidence(engine,[asdict(chunks[1])])
        self.assertIn('48 hours',expanded[0]['text'])
        self.assertNotIn('caption',expanded[0]['text'])
        following=continuation_evidence(engine,expanded,['limitations of function'])
        self.assertEqual(following[0]['page'],2)
        self.assertNotIn('immature',expanded[0]['text'])

    def test_explicit_tracer_pair_conflicts(self):
        source='3 kDa Dextran conjugated with Fluorescein (FITC) and 500 kDa Dextran conjugated with Cyanine 5 (Cy5).'
        self.assertTrue(tracer_conflicts('500 kDa FITC-dextran', [source]))
        self.assertFalse(tracer_conflicts('3 kDa FITC和500 kDa Cy5', [source]))
        self.assertFalse(tracer_conflicts('500 kDa FITC', ['another assay uses FITC dextran 500 kDa']))

    def test_verifier_requires_literal_witness_from_own_citation(self):
        evidence=[{'chunk_id':'a','text':'Direct source contains eight characters.'},
                  {'chunk_id':'b','text':'Only the other source mentions this.'}]
        answer={'status':'answered','claims':[{'text':'a claim','citations':['a']}]}
        class Judge:
            def __init__(self,key,quote): self.key,self.quote=key,quote
            def chat(self,*args): return {'unsupported_indices':[], 'support_checks':[{'index':0,'quotes':[{'evidence_id':self.key,'source_quote':self.quote}]}]}
        for key,quote in [('b',evidence[1]['text']),('a','Fabricated quotation')]:
            self.assertEqual(verify_answer(Judge(key,quote),answer,evidence)['unsupported_indices'],[0])
        verdict=verify_answer(Judge('a',evidence[0]['text']),answer,evidence)
        self.assertEqual(verdict['unsupported_indices'],[])
        class Missing:
            def chat(self,*args): return {'unsupported_indices':[]}
        self.assertEqual(verify_answer(Missing(),answer,evidence)['unsupported_indices'],[0])

    def test_one_fabricated_quote_does_not_remove_other_supported_claim(self):
        evidence=[{'chunk_id':'a','text':'The cells were mixed at a 1:1 ratio.'}]
        answer={'status':'answered','claims':[{'text':text,'citations':['a']} for text in ('Input ratio is 1:1.','Input ratio is 2:1.')]}
        class Judge:
            def chat(self,*args):
                return {'unsupported_indices':[], 'support_checks':[
                    {'index':i,'quotes':[{'evidence_id':'a','source_quote':quote}]} for i,quote in enumerate(
                        ('The cells were mixed at a 1:1 ratio.','The cells were mixed at a 2:1 ratio.'))]}
        result=verify_answer(Judge(),answer,evidence)
        self.assertEqual(result['unsupported_indices'],[1])
        self.assertEqual([c['index'] for c in result['support_checks']],[0])


if __name__=='__main__': unittest.main()
