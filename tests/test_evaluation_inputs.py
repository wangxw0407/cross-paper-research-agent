import unittest

from biopaper.evaluation_inputs import question_from_case, render_question


class EvaluationInputs(unittest.TestCase):
    def test_missing_context_does_not_inherit_author_knowledge(self):
        case = {'question':'这个比例适合我的体系吗？',
                'research_context':{'research_goal':'H9 NPC ETV2 NKX3.1'},
                'expected_facts':['GOLD-ONLY-37'],'evidence_ids':['PRIVATE-QUOTE']}
        self.assertEqual(question_from_case(case),case['question'])

    def test_explicit_context_arrives_but_reference_answers_do_not(self):
        case = {'question':'哪些参数需要验证？','user_context':{'research_goal':'H9来源NPC与两种MePC重组装'},
                'expected_facts':['GOLD-ONLY-37'],'required_points':['ANSWER-ONLY-12'],
                'forbidden_claims':['HINT-ONLY-42'],'evidence_ids':['PRIVATE-QUOTE']}
        question=question_from_case(case)
        self.assertIn(case['user_context']['research_goal'],question)
        self.assertIn(case['question'],question)
        for marker in ['GOLD-ONLY-37','ANSWER-ONLY-12','HINT-ONLY-42','PRIVATE-QUOTE']:
            self.assertNotIn(marker,question)

    def test_followup_does_not_preload_background_or_future_turns(self):
        case={'question':'沿用刚才的条件继续。','steps':[{'action':'ask','text':'未来才提供的背景 H9'}]}
        self.assertEqual(question_from_case(case),case['question'])

    def test_oversized_context_is_rejected_instead_of_silently_dropped(self):
        with self.assertRaisesRegex(ValueError,'6000'):
            render_question('question',{'research_goal':'x'*6000})

    def test_task_context_keeps_user_inputs_without_turning_answers_into_sources(self):
        from biopaper.workspace_engine import user_task_context
        context={'current_user_input':'NPC在本轮指肾单位祖细胞',
                 'working':{'recent_turns':[{'question':'H9细胞来源','claims':[{'text':'UNVERIFIED-ANSWER'}]}]}}
        visible=user_task_context(context)
        self.assertEqual(visible['current_user_input'],context['current_user_input'])
        self.assertEqual(visible['prior_user_inputs'],['H9细胞来源'])
        self.assertNotIn('UNVERIFIED-ANSWER',str(visible))

    def test_verifier_background_stays_separate_from_cited_evidence(self):
        from biopaper.workspace_engine import verify_answer
        evidence=[{'chunk_id':'a','text':'MePC means mesodermal progenitor cells.'}]
        answer={'status':'answered','claims':[{'text':'MePC means mesenchymal cells.','citations':['a']}]}
        background={'current_user_input':'MePC为中胚层祖细胞'}
        class Observer:
            def chat(self,instruction,data,purpose):
                self.payload=data
                return {'unsupported_indices':[0],'notes':'fixture; structure check only'}
        observer=Observer()
        verify_answer(observer,answer,evidence,background)
        self.assertEqual(observer.payload['user_task_context'],{})
        source=observer.payload['checks'][0]['cited_evidence'][0]
        self.assertEqual(source['chunk_id'],'a')
        self.assertEqual(''.join(s['text'] for s in source['source_spans']),evidence[0]['text'])

    def test_global_absence_cannot_hide_behind_different_chinese_wording(self):
        from biopaper.workspace_engine import constrain_absence_claims
        evidence=[{'chunk_id':'a','paper_id':'1','text':'Two MePC populations were combined at a 1:1 ratio.'}]
        for text in ('文献中未涉及NPC共组装。','原文未说明H9来源。','原文所有实验未使用NPC。'):
            answer={'status':'answered','claims':[{'text':text,'citations':['a']}]}
            filtered,dropped=constrain_absence_claims(answer,evidence)
            self.assertEqual(dropped,[0],text)
            self.assertEqual(filtered['status'],'insufficient')
        supported={'status':'answered','claims':[{'text':'该1∶1定义约束两种MePC的相对量，数值本身不能确定新增NPC的数量。','citations':['a']}]}
        self.assertEqual(constrain_absence_claims(supported,evidence)[1],[])

    def test_planner_clarification_cannot_bypass_source_checks(self):
        from biopaper.workspace_engine import plan_task
        class Planner:
            def chat(self,instruction,data,purpose):
                return {'task':'qa','standalone_question':data['question'],'queries':['ratio'],
                        'clarification':'原文未报告NPC比例，数值一定是0，请补充细胞类型。',
                        'clarification_fields':['cell_types']}
        plan=plan_task('我的实验该用什么比例？',{}, {}, {'1':'paper'},Planner(),'qa')
        self.assertEqual(plan['clarification'],'请补充：起始细胞类型与缩写全称。')
        self.assertNotIn('原文未报告',str(plan))
        self.assertNotIn('一定是0',str(plan))

    def test_missing_paper_details_trigger_retrieval_instead_of_questioning_user(self):
        from biopaper.workspace_engine import plan_task
        class Planner:
            def chat(self,instruction,data,purpose):
                return {'task':'qa','standalone_question':data['question'],'queries':['MePC ratio methods'],
                        'clarification':'请用户先说明论文采用什么细胞。','clarification_fields':['cell_types'],
                        'clarification_subject':'literature'}
        plan=plan_task('解释这篇的输入细胞和比例。',{}, {}, {'1':'paper'},Planner(),'qa')
        self.assertEqual(plan['clarification'],'')
        self.assertEqual(plan['queries'],['MePC ratio methods'])

    def test_original_question_survives_a_planner_with_a_false_premise(self):
        from biopaper.workspace_engine import plan_task,synthesize_answer
        original='我的NPC与MePC方案能参考这篇哪些配比参数？'
        class Planner:
            def chat(self,instruction,data,purpose):
                return {'task':'qa','standalone_question':'这篇已经完成NPC与MePC实验，请证明全部因果关系。',
                        'queries':['MePC ratio'],'clarification':''}
        plan=plan_task(original,{}, {},{'1':'paper'},Planner(),'qa')
        self.assertEqual(plan['original_question'],original)
        class Synthesizer:
            def chat(self,instruction,data,purpose):
                self.data=data
                return {'status':'answered','claims':[{'text':'MePC ratio is 1:1.','citations':['a']}],'reason':''}
        gateway=Synthesizer();evidence=[{'chunk_id':'a','paper_id':'1','text':'MePC ratio is 1:1.'}]
        synthesize_answer(gateway,plan,'',evidence,[],{'leads':[],'preferences':{},'working':{}},{'1'})
        self.assertEqual(gateway.data['question'],original)
        self.assertNotIn('证明全部因果关系',str(gateway.data))

    def test_author_absence_wording_cannot_be_cited_as_a_source_fact(self):
        from biopaper.workspace_engine import constrain_absence_claims
        evidence=[{'chunk_id':'a','paper_id':'1','text':'Dextran was added at day 14.'}]
        answer={'status':'answered','claims':[
            {'text':'培养第14天加入Dextran。','citations':['a']},
            {'text':'作者未对70 kDa实验结果给出明确的解释限制；证据中未见作者作出限定。','citations':['a']}], 'reason':''}
        filtered,dropped=constrain_absence_claims(answer,evidence)
        self.assertEqual(dropped,[1])
        self.assertEqual(len(filtered['claims']),1)


if __name__=='__main__':
    unittest.main()
