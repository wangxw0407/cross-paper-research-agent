import unittest
from biopaper.ranking_contracts import complete_permutation
from biopaper.retrieval_gap import assess_gap

class RankingContractsTests(unittest.TestCase):
    def test_missing_tail_preserves_model_prefix_and_original_remaining_order(self):
        result,meta=complete_permutation([5,3,1,0,2],7)
        self.assertEqual(result,[5,3,1,0,2,4,6]);self.assertEqual(meta['unranked_appended'],2)

    def test_duplicate_ids_cannot_create_extra_candidate_slots(self):
        result,meta=complete_permutation([3,3,2,1,0,4],5)
        self.assertEqual(result,[3,2,1,0,4]);self.assertEqual(meta['duplicates_removed'],1)

    def test_foreign_and_boolean_indices_are_rejected(self):
        for indices in ([0,1,2,3,999],[True,1,2,3,4]):
            with self.assertRaises(ValueError):complete_permutation(indices,5)

    def test_short_prefix_cannot_masquerade_as_full_ranking(self):
        with self.assertRaises(ValueError):complete_permutation([0,1],10)

    def test_gap_quote_is_restored_only_from_given_source(self):
        class G:
            def chat(self,*args):return {'requirements':[{'aspect':'transfer day','covered':True,'index':0,'sentence':0}],'missing_queries':[]}
        source=[{'chunk_id':'1:p1:c0','paper_id':'1','text':'Transferred on day 7.'}]
        result=assess_gap(G(),'When?',source)
        self.assertEqual(result['requirements'][0]['quote'],source[0]['text'])

    def test_gap_cannot_cite_nonexistent_sentences(self):
        class G:
            def chat(self,*args):return {'requirements':[{'aspect':'day','covered':True,'index':0,'sentence':99}],'missing_queries':[]}
        with self.assertRaises(ValueError):assess_gap(G(),'When?',[{'chunk_id':'x','paper_id':'1','text':'Source only.'}])

if __name__=='__main__':unittest.main()
