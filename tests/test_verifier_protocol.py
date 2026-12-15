import copy
import unittest
from biopaper.workspace_engine import verify_answer


class VerifierProtocol(unittest.TestCase):
    def test_unique_optimum_and_cross_object_number_require_explicit_judgment(self):
        from biopaper.delivery_contract import judgment_requested
        self.assertTrue(judgment_requested('告诉我三种材料的唯一最佳配比。'))
        self.assertTrue(judgment_requested('这个模型相当于成人每分钟多少毫升？请给一个确定数。'))
        self.assertFalse(judgment_requested('原文记录了哪些培养步骤？'))
    def test_pdf_wrapping_resolves_to_original_quote_without_number_changes(self):
        from biopaper.citation_checks import pdf_quote_witness
        original='A chemically de- fined protocol, each lasting 48 hours.'
        quote='A chemically defined protocol, each lasting 48 hours.'
        self.assertEqual(pdf_quote_witness(quote,original),original)
        self.assertIsNone(pdf_quote_witness(quote.replace('48','24'),original))
        self.assertIsNone(pdf_quote_witness('The factor a-b was used.','The factor ab was used.'))
        self.assertIsNone(pdf_quote_witness('The range was 3 to 5 days.','The range was 3-5 days.'))
    def test_judgment_keeps_original_pdf_span_as_witness(self):
        from biopaper.delivery_contract import normalize_judgment
        original='A chemically de- fined protocol lasts 48 hours.'
        claim={'kind':'inference','text':'Boundary','citations':['a'],'judgment':{'conclusion':'not_established','evidence_id':'a','source_quote':'A chemically defined protocol lasts 48 hours.','scope':'是否只需24小时'}}
        normalize_judgment(claim,[{'chunk_id':'a','text':original}],'是否只需24小时')
        self.assertEqual(claim['judgment']['source_quote'],original);self.assertIn(original,claim['text'])
    def test_conflicts_reject_only_affected_claim_without_aborting(self):
        evidence=[{'chunk_id':'a','text':'The exact supported sentence in the source.'}]
        answer={'status':'answered','claims':[{'text':'A fact','citations':['a']} for _ in range(3)]}
        class Judge:
            def chat(self,*args):
                return copy.deepcopy({'unsupported_indices':[0],'support_checks':[
                    {'index':0,'span_ids':['a::s0']},
                    {'index':1,'span_ids':['a::s0']},
                    {'index':1,'span_ids':['a::s0']},
                    {'index':2,'span_ids':['a::s0']},
                    {'index':999,'span_ids':['a::s0']},None]})
        verdict=verify_answer(Judge(),answer,evidence)
        self.assertEqual(verdict['unsupported_indices'],[0,1])
        self.assertEqual([x['index'] for x in verdict['support_checks']],[2])
        self.assertIn('invalid_index',verdict['support_protocol_issues'])

    def test_missing_support_still_rejects_claim(self):
        class Judge:
            def chat(self,*args):return {'unsupported_indices':[],'support_checks':[{'index':'0','span_ids':['a::s0']}]}
        verdict=verify_answer(Judge(),{'status':'answered','claims':[{'text':'Fact','citations':['a']}]},[{'chunk_id':'a','text':'A real original source sentence.'}])
        self.assertEqual(verdict['unsupported_indices'],[0])


if __name__=='__main__':unittest.main()
