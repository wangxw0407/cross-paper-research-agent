import unittest
from biopaper.evidence_search import BM25,Chunk
from biopaper.parameter_retrieval import input_parameter_evidence,comparison_parameter_evidence
from biopaper.citation_checks import allocation_conflicts


class Parameters(unittest.TestCase):
    def test_vessel_size_is_not_per_well_or_per_organoid_allocation(self):
        source=['120000 cells were combined and cultured in 12-well plates.']
        self.assertTrue(allocation_conflicts('每孔输入120000个细胞。',source))
        self.assertTrue(allocation_conflicts('每颗类器官有120000个细胞。',source))
        self.assertFalse(allocation_conflicts('该批次合并120000个细胞，使用12孔板。',source))
        self.assertFalse(allocation_conflicts('每孔有120000个细胞。',['120000 cells were seeded per well.']))
        self.assertFalse(allocation_conflicts('批次输入120000个，不能据此推算每孔或每颗类器官的细胞数。',source))
        self.assertTrue(allocation_conflicts('不能推算每颗类器官的量，但每孔输入120000个。',source))
    def setUp(self):
        self.engine=BM25([
            Chunk('summary','a','A',1,'Cells mixed at a 1:1 ratio.',section='results'),
            Chunk('toc','a','A',2,'STAR METHODS cell input ratio generation protocol.',section='methods'),
            Chunk('actual','a','A',8,'120000 cells from each population were combined and cultured in a suspension batch.',section='methods',end=110),
            Chunk('foreign','b','B',9,'2 million cells were combined and cultured.',section='methods',end=60)])

    def test_input_question_retrieves_quantitative_procedure_without_expected_value(self):
        result=input_parameter_evidence(self.engine,['cell mixing ratio'],['a'])
        self.assertEqual([c['chunk_id'] for c in result],['actual'])
        self.assertIn('120000',result[0]['text'])

    def test_unrelated_question_does_not_add_cell_inputs(self):
        self.assertEqual(input_parameter_evidence(self.engine,['fluorescent tracer'],['a']),[])

    def test_empty_scope_does_not_expand_to_all_documents(self):
        self.assertEqual(input_parameter_evidence(self.engine,['cell number'],[]),[])

    def test_original_question_can_trigger_parameter_search(self):
        self.assertTrue(input_parameter_evidence(self.engine,['population assembly'],['a'],'起始细胞输入数量如何定义？'))

    def test_unrelated_count_and_distant_mixing_do_not_form_one_method(self):
        engine=BM25([Chunk('unrelated','a','A',1,'2 million cells were injected. '+'background '*60+'Islets were combined with organoids.',section='methods')])
        self.assertEqual(input_parameter_evidence(engine,['cell input ratio'],['a']),[])

    def test_group_comparison_retrieves_joint_percentage_without_known_answer(self):
        engine=BM25([Chunk('both','a','A',1,'GroupA and GroupB both yielded 37% positive cells.',section='results',end=60),
                     Chunk('one','a','A',2,'GroupA and GroupB have different phenotypes. GroupB declined to 12%.',section='results',end=80),
                     Chunk('foreign','b','B',3,'GroupA and GroupB both yielded 99%.',section='results',end=40)])
        result=comparison_parameter_evidence(engine,['cell fraction'],['a'],'GroupA与GroupB的阳性比例分别是多少？',limit=1)
        self.assertEqual([r['chunk_id'] for r in result],['both'])
        self.assertEqual(comparison_parameter_evidence(engine,['cell fraction'],[],'GroupA与GroupB的比例？'),[])


if __name__=='__main__':unittest.main()
