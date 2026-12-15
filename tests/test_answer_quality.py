import copy
import unittest
from unittest.mock import patch
from biopaper.answer_coverage import audit_coverage
from biopaper.citation_checks import marker_conflicts,marker_groups,synchrony_conflict,necessity_conflict,proposal_result_conflict
from biopaper.workspace_engine import validated_chat,verify_answer,synthesize_answer,constrain_absence_claims
import test_workspace_reliability as regression


class QualityGuards(unittest.TestCase):
    def test_same_phase_does_not_support_concurrency_or_prerequisite(self):
        sources=['Stage 2: 3D aggregation and Dox induction. Concurrent generation of ECs and MCs.']
        self.assertTrue(synchrony_conflict('MePC的3D聚集与Dox诱导同时进行。',sources))
        self.assertTrue(synchrony_conflict('MePC进行3D聚集并同时用Dox诱导。',sources))
        self.assertFalse(synchrony_conflict('三维聚集与Dox诱导处于同一阶段。',sources))
        self.assertFalse(synchrony_conflict('不能据此判断聚集与诱导同时进行。',sources))
        self.assertFalse(synchrony_conflict('聚集和诱导同时进行。',['We initiated Dox induction and aggregation simultaneously.']))
        self.assertTrue(necessity_conflict('必须先聚集完成才能诱导。',sources))
        self.assertFalse(necessity_conflict('必须先聚集完成才能诱导。',['Aggregation is required before induction.']))

    def test_generic_marker_pairs_and_single_positive_are_not_interchangeable(self):
        sources=['Human MECA-32-CD146+ ECs aligned with double positive MECA-32+CD146+ murine ECs.']
        self.assertTrue(marker_conflicts('MECA-32单阳性鼠内皮。',sources))
        self.assertTrue(marker_conflicts('MECA-32+CD146-的内皮。',sources))
        self.assertFalse(marker_conflicts('MECA-32+CD146+鼠内皮与MECA-32-CD146+人内皮。',sources))
        self.assertTrue(marker_conflicts('ABC1+XYZ2-细胞。',['Cells were ABC1+XYZ2+.']))
        self.assertFalse(marker_conflicts('ABC1+XYZ2-细胞。',['No explicit coexpression measured.']))
        self.assertFalse(marker_conflicts('ABC1+XYZ2+细胞。',['ABC1+XYZ2+ cells and ABC1+XYZ2- cells.']))
        self.assertFalse(marker_conflicts('ABC1+XYZ2-细胞。',['ABC1+XYZ2+ cells and ABC1+XYZ2- cells.']))
        self.assertTrue(marker_conflicts('ABC1单阳性细胞。',['ABC1 + XYZ2 + cells.']))
        self.assertFalse(marker_conflicts('ABC1+XYZ2+细胞。',['ABC1 + XYZ2 + cells.']))

    def test_proposal_is_explicit_and_not_claimed_as_existing_experiment(self):
        class Draft:
            def chat(self,*args):return {'status':'answered','claims':[{'kind':'proposal','text':'','citations':['a'],
                'proposal':{'basis':'Static culture lacks perfusion.','variable':'比较7天与14天的流动培养','fixed_conditions':'保持细胞组成及培养基一致','readout':'测量管腔通量','hypothesis':'流动培养可否改善通量，效果尚待验证'}}],'reason':''}
        evidence=[{'chunk_id':'a','text':'Static culture lacks perfusion.'}]
        answer=synthesize_answer(Draft(),{'standalone_question':'提出实验建议'},'',evidence,[],{'leads':[],'preferences':{}},{'1'})
        self.assertTrue(answer['claims'][0]['text'].startswith('待验证建议：'))
        kept,dropped=constrain_absence_claims(answer,evidence)
        self.assertEqual(len(kept['claims']),1);self.assertFalse(dropped)
        class Judge:
            def chat(self,instruction,data,purpose):
                assert data['checks'][0]['text']=='Static culture lacks perfusion.'
                assert data['checks'][0]['proposed_design']['readout']=='测量管腔通量'
                return {'unsupported_indices':[],'support_checks':[{'index':0,'span_ids':['a::s0']}]}
        verdict=verify_answer(Judge(),answer,evidence)
        self.assertFalse(verdict['mechanical_quantity_conflicts'])
        self.assertTrue(proposal_result_conflict('这个建议已经验证有效。'))
        self.assertTrue(proposal_result_conflict('待验证建议：这个建议已经验证有效。'))
        self.assertFalse(proposal_result_conflict('该建议尚未验证，如果实验结果表明流量提高，则支持假设。'))

    def test_known_premise_is_allowed_but_future_result_cannot_be_preclaimed(self):
        class Judge:
            def chat(self,*args):return {'unsupported_indices':[],'support_checks':[{'index':0,'span_ids':['a::s0']}]}
        evidence=[{'chunk_id':'a','text':'结果表明，静态培养缺乏灌注。'}]
        design={'basis':evidence[0]['text'],'variable':'改变流量','fixed_conditions':'固定细胞来源','readout':'测量通量','hypothesis':'流动是否改善通量'}
        answer={'status':'answered','claims':[{'kind':'proposal','text':'待验证建议：'+design['basis'],'citations':['a'],'proposal':design}]}
        self.assertFalse(verify_answer(Judge(),answer,evidence)['mechanical_proposal_conflicts'])
        design['hypothesis']='已经证明该建议改善通量'
        self.assertEqual(verify_answer(Judge(),answer,evidence)['mechanical_proposal_conflicts'],[0])


class CoverageAudit(unittest.TestCase):
    def test_repeating_a_premise_cannot_certify_a_guarantee_question(self):
        question='原文使用A产品，这能保证我的B产品有效吗？'
        class Audit:
            def chat(self,*args):return {'requirements':[{'id':'R1','request_quote':question,'requirement':'判断是否能保证B有效','status':'covered','claim_indices':[0]}]}
        answer={'claims':[{'kind':'fact','text':'原文使用A产品，稀释比例1:300。','citations':['a']}]}
        checked=audit_coverage(Audit(),question,answer,validated_chat)
        self.assertFalse(checked['complete']);self.assertEqual(checked['requirements'][0]['status'],'partial')
        self.assertIn('推论',checked['requirements'][0]['gap'])
        self.assertEqual(len(answer['claims']),1)  # The guard never invents a boundary answer.
        answer['claims'][0]['text']='有限推论：所引原文的A产品条件不能保证另一B产品有效。'
        self.assertTrue(audit_coverage(Audit(),question,answer,validated_chat)['complete'])

    question='起始细胞是什么？培养多久？'
    claims=[{'text':'起始细胞为NPC。','citations':['a']}]
    requirements=[{'id':'R1','request_quote':'起始细胞是什么','requirement':'起始细胞','status':'covered','claim_indices':[0]},
                  {'id':'R2','request_quote':'培养多久','requirement':'培养时长','status':'missing','claim_indices':[]}]

    def run_audit(self,value,contract=None):
        class Audit:
            def chat(self,*args):return copy.deepcopy(value)
        return audit_coverage(Audit(),self.question,{'status':'answered','claims':self.claims},validated_chat,contract)

    def test_missing_subquestion_is_retained_in_final_contract(self):
        result=self.run_audit({'requirements':self.requirements})
        self.assertFalse(result['complete']);self.assertEqual(result['missing_requests'],['培养多久'])
        with self.assertRaises(ValueError):self.run_audit({'requirements':self.requirements[:1]},result['requirements'])

    def test_foreign_question_or_deleted_claim_cannot_count_as_covered(self):
        wrong=copy.deepcopy(self.requirements);wrong[0]['request_quote']='GPU显存'
        with self.assertRaises(ValueError):self.run_audit({'requirements':wrong})

    def test_two_requested_proposals_cannot_be_one_combined_or_duplicated_claim(self):
        question='请提出两条可检验的后续问题。'
        row={'id':'R1','request_quote':'提出两条可检验的后续问题','requirement':'提出两条后续问题','status':'covered','claim_indices':[0]}
        class Audit:
            def chat(self,*args):return {'requirements':[copy.deepcopy(row)]}
        claim={'kind':'proposal','text':'同时改变剂量和流量，检测分化。','citations':['a']}
        for claims in ([claim],[claim,claim]):
            result=audit_coverage(Audit(),question,{'status':'answered','claims':claims},validated_chat)
            self.assertFalse(result['complete'])
            self.assertEqual(result['proposal_count_check']['actual'],1)
        wrong=copy.deepcopy(self.requirements);wrong[1].update(status='covered',claim_indices=[1])
        with self.assertRaises(ValueError):self.run_audit({'requirements':wrong})


class FinalCoverageWorkflow(unittest.TestCase):
    setUp=regression.Reliability.setUp
    tearDown=regression.Reliability.tearDown
    run_qa=regression.Reliability.run_qa

    def test_pruned_answer_is_rechecked_and_repair_is_bounded(self):
        class Gateway(regression.QA):
            def chat(self,instruction,data,purpose):
                if purpose=='synthesis':
                    self.seen.append((purpose,data))
                    return {'status':'answered','claims':[{'text':'source is NPC','citations':[data['evidence'][0]['chunk_id']]},
                        {'text':'duration is unknown','citations':[data['evidence'][0]['chunk_id']]}],'reason':''}
                if purpose=='coverage':
                    self.seen.append((purpose,data))
                    return {'requirements':[{'id':'R1','request_quote':'source','requirement':'source','status':'covered','claim_indices':[0]},
                                            {'id':'R2','request_quote':'duration','requirement':'duration','status':'missing','claim_indices':[]}]}
                return super().chat(instruction,data,purpose)
        gateway=Gateway()
        def reject_duration(gateway,answer,*args,**kwargs):
            return {'unsupported_indices':[i for i,c in enumerate(answer.get('claims',[])) if 'duration' in c['text']],
                    'support_checks':[],'notes':'duration not supported'}
        with patch('biopaper.workspace_engine.verify_answer',side_effect=reject_duration):
            result=self.run_qa('kidney source and duration',gateway)
        self.assertFalse(result['coverage']['complete'])
        self.assertIn('duration',result['answer']['reason'])
        coverage_inputs=[d for p,d in gateway.seen if p=='coverage']
        self.assertEqual(len(coverage_inputs),2)
        self.assertTrue(all(len(d['claims'])==1 for d in coverage_inputs))
        self.assertEqual(len([p for p,d in gateway.seen if p=='synthesis']),2)


if __name__=='__main__':unittest.main()
