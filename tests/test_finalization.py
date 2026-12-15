"""Regression tests for answer loss and numerical boundary judgments."""
import unittest
from unittest.mock import patch
from biopaper.citation_checks import quantity_conflicts
from biopaper.workspace_engine import Workspace
import test_workspace_reliability as regression


class QuantifiedBoundary(unittest.TestCase):
    def test_repair_retains_only_originally_verified_facts_and_reindexes_new_rejections(self):
        from biopaper.workspace_engine import verify_repair_additions,retained_answer
        original={'status':'answered','claims':[{'text':'verified fact','citations':['a']},{'text':'old error','citations':['a']}]}
        initial={'unsupported_indices':[1],'support_checks':[{'index':0,'quotes':[{'evidence_id':'a','source_quote':'original source witness'}]}]}
        repaired={'status':'answered','claims':[original['claims'][0],original['claims'][1],{'text':'new unsupported fact','citations':['a']}]}
        with patch('biopaper.workspace_engine.verify_answer',return_value={'unsupported_indices':[0,1],'support_checks':[]}) as verifier:
            candidate,verdict=verify_repair_additions(None,original,initial,repaired,[])
        self.assertEqual([c['text'] for c in verifier.call_args.args[1]['claims']],['old error','new unsupported fact'])
        self.assertEqual(verdict['unsupported_indices'],[1,2])
        self.assertEqual(retained_answer(candidate,verdict)['claims'],[original['claims'][0]])
        self.assertEqual(verdict['support_checks'][0]['quotes'],initial['support_checks'][0]['quotes'])

    def test_negated_extrapolation_is_not_a_measured_result(self):
        source=['Cells were cultured for 3 days.']
        self.assertFalse(quantity_conflicts('有限推论：这些结果不足以证明任何细胞系都只诱导24小时最好。',source,inference=True))
        self.assertTrue(quantity_conflicts('这些结果不足以证明任何细胞系都只诱导24小时最好。',source))

    def test_affirmative_numbers_are_still_checked_in_same_inference(self):
        source=['Cells were cultured for 3 days.']
        for text in ('培养24小时，不能证明已成熟。','不能证明24小时最好，但实际培养48小时。','培养24小时不能保证功能成熟。'):
            self.assertTrue(quantity_conflicts(text,source,inference=True),text)
        self.assertTrue(quantity_conflicts('原文并未测试24小时。',source,inference=True))

    def test_time_only_answer_repairs_extra_dose_without_weakening_units(self):
        from biopaper.workspace_engine import synthesize_answer
        class Gateway:
            calls=0
            def chat(self,instruction,data,purpose):
                self.calls+=1
                text='从day 5到day 18使用Dox。' if self.calls>1 else '从day 5到day 18使用0.5 μg/ml Dox。'
                return {'status':'answered','claims':[{'text':text,'citations':['c']}],'reason':''}
        gateway=Gateway()
        answer=synthesize_answer(gateway,{'standalone_question':'Dox在哪个时间窗使用？'},'qa',
            [{'chunk_id':'c','text':'Dox from day 5 to day 18.'}],[],{'leads':[],'preferences':{}},{'1'})
        self.assertEqual(gateway.calls,2)
        self.assertNotIn('μg',answer['claims'][0]['text'])

    def test_qualifications_stay_scoped_and_return_their_own_pages(self):
        from biopaper.evidence_search import BM25,Chunk
        from biopaper.parameter_retrieval import interpretation_evidence
        import inspect
        # Use the actual engine/chunk contract, with unrelated and outside-scope cautions.
        fields=inspect.signature(Chunk).parameters
        def chunk(id,paper,page,text):
            values={'chunk_id':id,'paper_id':paper,'title':'fixture','page':page,'text':text,'start':0,'section':'discussion'}
            return Chunk(**{k:v for k,v in values.items() if k in fields})
        engine=BM25([chunk('a','1',7,'Dextran uptake may not reflect lumen transport. Unfortunately immature barrier.'),
                     chunk('b','2',8,'Dextran limitations: may not reflect uptake.')])
        found=interpretation_evidence(engine,['dextran uptake'],['1'],'作者如何限制解释？')
        self.assertTrue(found)
        self.assertEqual({c['paper_id'] for c in found},{'1'})
        self.assertEqual({c['page'] for c in found},{7})

    def test_repeated_extra_dose_omits_only_unasked_quantity_then_keeps_time(self):
        from biopaper.workspace_engine import synthesize_answer
        class Gateway:
            calls=0
            def chat(self,*args):
                self.calls+=1
                return {'status':'answered','claims':[{'text':'从day 5到day 18使用0.5 μg/ml Dox；70 kDa示踪物。','citations':['c']}],'reason':''}
        gateway=Gateway();evidence=[{'chunk_id':'c','text':'Dox from day 5 to day 18.'}]
        answer=synthesize_answer(gateway,{'standalone_question':'Dox在哪个时间窗使用？'},'qa',evidence,[],{'leads':[],'preferences':{}},{'1'})
        self.assertEqual(gateway.calls,2);text=answer['claims'][0]['text']
        self.assertIn('day 5到day 18',text);self.assertIn('70 kDa',text);self.assertNotIn('μg/ml',text)
        self.assertEqual(answer['omitted_unrequested_concentrations'],[{'index':0,'count':1}])

    def test_explicitly_requested_dose_is_never_removed(self):
        from biopaper.workspace_engine import synthesize_answer
        class Gateway:
            def chat(self,*args):return {'status':'answered','claims':[{'text':'从day 5到day 18使用0.5 mg/ml Dox。','citations':['c']}],'reason':''}
        answer=synthesize_answer(Gateway(),{'standalone_question':'Dox在哪个时间窗、什么浓度使用？'},'qa',
            [{'chunk_id':'c','text':'Dox 0.5 mg/ml from day 5 to day 18.'}],[],{'leads':[],'preferences':{}},{'1'})
        self.assertIn('0.5 mg/ml',answer['claims'][0]['text']);self.assertNotIn('omitted_unrequested_concentrations',answer)

    def test_empty_refusal_gets_one_bounded_chance_to_explain_supported_boundary(self):
        from biopaper.workspace_engine import synthesize_answer
        class Gateway:
            calls=0
            def chat(self,*args):
                self.calls+=1
                if self.calls==1:return {'status':'insufficient','claims':[],'reason':'Cannot infer a unique value.'}
                return {'status':'answered','claims':[{'text':'Source compared A:B at 1:1.','citations':['c']},
                    {'kind':'inference','text':'Boundary','citations':['c'],'judgment':{'conclusion':'not_established','evidence_id':'c','source_quote':'A:B were mixed at 1:1.','scope':'给三组分唯一最佳比例'}}],'reason':''}
        g=Gateway();answer=synthesize_answer(g,{'standalone_question':'给三组分唯一最佳比例'},'qa',
            [{'chunk_id':'c','text':'A:B were mixed at 1:1.'}],[],{'leads':[],'preferences':{}},{'1'})
        self.assertEqual(g.calls,2);self.assertEqual(answer['status'],'answered');self.assertEqual(answer['claims'][0]['citations'],['c'])

    def test_no_supported_boundary_can_still_remain_insufficient(self):
        from biopaper.workspace_engine import synthesize_answer
        class Gateway:
            calls=0
            def chat(self,*args):self.calls+=1;return {'status':'insufficient','claims':[],'reason':'No relevant evidence.'}
        g=Gateway();answer=synthesize_answer(g,{'standalone_question':'未报告的GPU内存具体值'},'qa',
            [{'chunk_id':'c','text':'Cells were cultured.'}],[],{'leads':[],'preferences':{}},{'1'})
        self.assertEqual(g.calls,2);self.assertEqual(answer['status'],'insufficient');self.assertEqual(answer['claims'],[])


class AnswerRetention(unittest.TestCase):
    setUp=regression.Reliability.setUp
    tearDown=regression.Reliability.tearDown

    def test_discarded_extra_does_not_rewrite_a_complete_retained_answer(self):
        class Gateway(regression.QA):
            def chat(self,instruction,data,purpose):
                result=super().chat(instruction,data,purpose)
                if purpose=='synthesis':
                    result['claims'].append({'text':'该论文未报告一个未询问的实验。','citations':[data['evidence'][0]['chunk_id']]})
                return result
        gateway=Gateway()
        result=Workspace(self.root,self.store,gateway).run(self.session,'kidney')
        self.assertTrue(result['coverage']['complete'])
        self.assertEqual(len(result['answer']['claims']),1)
        self.assertEqual(len([p for p,d in gateway.seen if p=='synthesis']),1)
        self.assertIsNone(result['answer_repair'])
        self.assertTrue(result['program_checks']['excluded_absence_assertions'])

    def test_repeated_questions_have_distinct_feedback_choices_and_save_to_target(self):
        from streamlit.testing.v1 import AppTest
        first=Workspace(self.root,self.store,regression.QA()).run(self.session,'kidney')
        second=Workspace(self.root,self.store,regression.QA()).run(self.session,'kidney')
        script='from pathlib import Path\nfrom biopaper.workspace_ui import render_workspace\nrender_workspace(Path('+repr(str(self.root))+'))'
        app=AppTest.from_string(script)
        app.session_state['ws_nav']='反馈与评估'
        app.run(timeout=30)
        choices=app.selectbox(key='ws_review_task')
        self.assertEqual(len(choices.options),len(set(choices.options)))
        choices.set_value(first['task_id']).run()
        next(b for b in app.button if b.label=='保存反馈').click().run()
        self.assertFalse(app.exception)
        self.assertEqual([f['task'] for f in self.store.feedback(self.session)],[first['task_id']])

    def test_rejected_extra_does_not_rewrite_a_complete_retained_answer(self):
        class Gateway(regression.QA):
            def chat(self,instruction,data,purpose):
                result=super().chat(instruction,data,purpose)
                if purpose=='synthesis':result['claims'].append({'text':'unsupported extra','citations':[data['evidence'][0]['chunk_id']]})
                return result
        gateway=Gateway()
        with patch('biopaper.workspace_engine.verify_answer',return_value={'unsupported_indices':[1],'notes':'extra rejected'}):
            result=Workspace(self.root,self.store,gateway).run(self.session,'kidney')
        self.assertEqual(len(result['answer']['claims']),1)
        self.assertTrue(result['coverage']['complete'])
        self.assertIsNone(result['answer_repair'])
