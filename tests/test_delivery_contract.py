import unittest
from biopaper.delivery_contract import build_contract,normalize_judgment
from biopaper.answer_coverage import audit_coverage
from biopaper.workspace_engine import validated_chat,synthesize_answer,verify_answer

class DeliveryTests(unittest.TestCase):
    def test_one_paper_cannot_satisfy_all_three_paper_requirements(self):
        question='请分别整理三篇文献的支持内容。'
        contract=build_contract({'task':'report'},question,['1','2','3'],{'1':'A','2':'B','3':'C'})
        class G:
            def chat(self,*args):return {'requirements':[{**{k:r[k] for k in ('id','request_quote','requirement')},'status':'covered','claim_indices':[0]} for r in contract]}
        answer={'status':'answered','claims':[{'text':'A facts','citations':['a']}]}
        result=audit_coverage(G(),question,answer,validated_chat,contract,[{'chunk_id':'a','paper_id':'1'}])
        self.assertFalse(result['complete'])
        self.assertEqual([r['paper_id'] for r in result['requirements'] if r['status']=='missing'],['2','3'])
    def test_selecting_multiple_papers_alone_does_not_require_every_paper_in_answer(self):
        self.assertIsNone(build_contract({'task':'qa'},'哪种方法适合查参数？',['1','2'],{'1':'A','2':'B'}))
    def test_judgment_is_normalized_and_does_not_claim_falsehood(self):
        c={'kind':'inference','citations':['a'],'judgment':{'conclusion':'not_established','evidence_id':'a','source_quote':'A condition was tested.','scope':'另一种条件有效'}}
        normalize_judgment(c,[{'chunk_id':'a','text':'A condition was tested.'}],'能保证另一种条件有效吗？');self.assertIn('不足以建立',c['text']);self.assertNotIn('已证明不成立',c['text'])
    def test_missing_explicit_judgment_gets_one_bounded_format_repair(self):
        class G:
            calls=0
            def chat(self,instruction,data,purpose):
                self.calls+=1;c={'kind':'fact','text':'仅有A条件的实验','citations':['a']}
                if self.calls>1:c={'kind':'inference','citations':['a'],'judgment':{'conclusion':'not_established','evidence_id':'a','source_quote':'A condition was tested.','scope':'另一种条件有效'}}
                return {'status':'answered','claims':[c],'reason':''}
        g=G();r=synthesize_answer(g,{'task':'qa','standalone_question':'能保证另一种条件有效吗？'},'qa',[{'chunk_id':'a','text':'A condition was tested.'}],[],{'preferences':{},'leads':[]},{'1'})
        self.assertEqual(g.calls,2);self.assertEqual(r['claims'][0]['judgment']['conclusion'],'not_established')
    def test_judgment_rejects_fabricated_premise_and_scope(self):
        evidence=[{'chunk_id':'a','text':'A condition was tested.'}]
        c={'kind':'inference','citations':['a'],'judgment':{'conclusion':'supported','evidence_id':'a','source_quote':'B condition works everywhere.','scope':'B有效'}}
        with self.assertRaises(ValueError):normalize_judgment(c,evidence,'B有效吗？')
        c['judgment'].update(source_quote='A condition was tested.',scope='擅自新增的用户命题')
        with self.assertRaises(ValueError):normalize_judgment(c,evidence,'B有效吗？')
    def test_mixed_verifier_partitions_background_and_remaps_indices(self):
        background={'current_user_input':'My new experiment'}
        class G:
            seen=[]
            def chat(self,i,d,p):
                self.seen.append(d)
                checks=d['checks']
                if checks[0]['kind']=='fact':
                    return {'unsupported_indices':[],'support_checks':[{'index':0,'span_ids':[checks[0]['cited_evidence'][0]['source_spans'][0]['span_id']]}],'notes':''}
                return {'unsupported_indices':[0],'support_checks':[],'notes':'unsupported inference'}
        answer={'status':'answered','claims':[{'kind':'inference','text':'A supports B','citations':['a']},{'kind':'fact','text':'A condition was tested.','citations':['a']}]}
        g=G();v=verify_answer(g,answer,[{'chunk_id':'a','text':'A condition was tested.'}],background)
        self.assertEqual(v['unsupported_indices'],[0]);self.assertEqual(v['support_checks'][0]['index'],1)
        self.assertEqual(g.seen[0]['user_task_context'],{});self.assertEqual(g.seen[1]['user_task_context'],background)
    def test_decision_checks_implication_independently_of_generator(self):
        evidence=[{'chunk_id':'a','text':'A condition was tested.'}]
        c={'kind':'inference','citations':['a'],'judgment':{'conclusion':'supported','evidence_id':'a','source_quote':'A condition was tested.','scope':'B有效'}}
        normalize_judgment(c,evidence,'B有效吗？')
        class G:
            def chat(self,i,d,p):
                self.purpose=p
                return {'relations':[{'index':0,'relationship':'not_established'}]}
        g=G();v=verify_answer(g,{'status':'answered','claims':[c]},evidence)
        self.assertEqual(g.purpose,'judgment_verifier');self.assertEqual(v['unsupported_indices'],[0])
        c['judgment']['conclusion']='not_established';normalize_judgment(c,evidence,'B有效吗？')
        v=verify_answer(g,{'status':'answered','claims':[c]},evidence)
        self.assertEqual(v['unsupported_indices'],[]);self.assertEqual(v['support_checks'][0]['index'],0)
        self.assertEqual(v['support_checks'][0]['quotes'][0]['source_quote'],'A condition was tested.')
        self.assertEqual(v['support_checks'][0]['witness_policy'],'program_matched_verbatim_premise')
    def test_malformed_auxiliary_decision_fails_closed_without_crashing_task(self):
        c={'kind':'inference','citations':['a'],'judgment':{'conclusion':'unknown','evidence_id':'a','source_quote':'A condition was tested.','scope':'B有效'}}
        class G:
            calls=0
            def chat(self,*args):self.calls+=1;return {}
        g=G();v=verify_answer(g,{'status':'answered','claims':[c]},[{'chunk_id':'a','text':'A condition was tested.'}])
        self.assertEqual(g.calls,2);self.assertEqual(v['unsupported_indices'],[0]);self.assertTrue(v['relation_format_failure'])
