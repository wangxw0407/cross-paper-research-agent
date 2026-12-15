import unittest
from biopaper.evidence_search import BM25,Chunk
from biopaper.parameter_retrieval import temporal_definition_evidence
from biopaper.workspace_engine import retrieve,verify_answer
from biopaper.citation_checks import ordering_conflict,quantity_conflicts,measured_quantities


class TemporalEvidence(unittest.TestCase):
    def test_figure_panels_are_not_treatment_hours(self):
        self.assertFalse(measured_quantities('结果如图4h和Figure 7d所示。'))
        self.assertEqual(measured_quantities('处理4h，结果如图4h所示。'),{('hours',4.0)})
        self.assertFalse(quantity_conflicts('70 kDa阳性细胞百分比，见图4h。',['Figure 4g,h reports 70 kDa dextran uptake.']))
    def test_units_and_sample_days_can_touch_chinese_without_becoming_geometry_days(self):
        self.assertTrue(quantity_conflicts('0.5 μg/ml多西环素。',['Use 0.5 mg/ml doxycycline.']))
        self.assertEqual(measured_quantities('D5-D18期间'),{('hours',120.0),('hours',432.0)})
        self.assertFalse(measured_quantities('3D聚集和2D分化'))
    def test_concentration_unit_changes_are_not_treated_as_equal_numbers(self):
        self.assertTrue(quantity_conflicts('从D5至D18使用0.5 μg/ml。',['Dox 0.5 mg/ml from day 5 to day 18.']))
        self.assertFalse(quantity_conflicts('使用500 μg/ml。',['Use 0.5 mg/ml.']))
        self.assertFalse(quantity_conflicts('使用1 μg/ml。',['Use 1 mg/L.']))
        self.assertFalse(quantity_conflicts('使用100 μg/mL。',['Use 100 μg mL−1.']))
    def test_parallel_stage_does_not_prove_order_even_when_labeled_inference(self):
        sources=['Stage 2: 3D aggregation and Dox induction.']
        claim='有限推论：三维聚集发生在转录因子启动之前，先聚集，随后Dox诱导。'
        self.assertTrue(ordering_conflict(claim,sources))
        self.assertTrue(ordering_conflict('先Dox诱导，然后三维聚集。',sources))
        self.assertFalse(ordering_conflict('聚集和Dox诱导处于同一阶段。',sources))
        self.assertFalse(ordering_conflict('不能据此判断先聚集后诱导。',sources))
        self.assertFalse(ordering_conflict('先在2D中诱导细胞成为MePC，再进行三维聚集。',['Stage 1: mesoderm differentiation. Stage 2: aggregation and Dox induction.']))
        self.assertFalse(ordering_conflict('先聚集，随后Dox诱导。',['Aggregation was completed before Dox induction.']))
        self.assertTrue(ordering_conflict('先聚集，随后Dox诱导。',['Dox induction preceded aggregation.']))
    def test_definition_is_promoted_without_known_protocol_or_answer(self):
        engine=BM25([
            Chunk('definition','a','A',4,'Condition8-Day21: samples were exposed for 8 days, respectively, followed by an additional 13 days without drug.',section='results',end=140),
            Chunk('result','a','A',5,'Condition8-Day21 shows mature cells after 21 days exposure.',section='results',end=80),
            Chunk('foreign','b','B',6,'Condition8-Day21 was induced for 99 days without drug.',section='methods',end=80)])
        q='Condition8-Day21的诱导、撤药和采样时间如何定义？'
        definitions=temporal_definition_evidence(engine,['sampling time'],['a'],q)
        self.assertEqual(definitions[0]['chunk_id'],'definition')
        self.assertTrue(all(e['paper_id']=='a' for e in definitions))
        found,_=retrieve(engine,['sampling time'],['a'],None,question=q)
        self.assertEqual(found[0]['chunk_id'],'definition')
        self.assertEqual(temporal_definition_evidence(engine,['sampling time'],[],q),[])

    def test_rejected_temporal_fact_is_reread_only_with_its_own_sources(self):
        evidence=[{'chunk_id':'a','text':'Intervention lasted 8 days.'},
                  {'chunk_id':'b','text':'Samples were cultured an additional 13 days without drug.'}]
        answer={'status':'answered','claims':[{'text':'干预持续8天。','citations':['a']},{'text':'撤药后额外培养13天。','citations':['b']}]}
        class Judge:
            purposes=[]
            def chat(self,instruction,data,purpose):
                self.purposes.append(purpose)
                if purpose=='verifier':return {'unsupported_indices':[1],'support_checks':[{'index':0,'span_ids':['a::s0']}],'notes':'second duration not stated'}
                assert [c['index'] for c in data['checks']]==[0]
                assert [e['chunk_id'] for e in data['checks'][0]['cited_evidence']]==['b']
                return {'unsupported_indices':[],'support_checks':[{'index':0,'span_ids':['b::s0']}],'notes':'literal thirteen days without drug'}
        g=Judge();verdict=verify_answer(g,answer,evidence)
        self.assertEqual(verdict['unsupported_indices'],[])
        self.assertEqual(g.purposes,['verifier','verifier:recheck'])
        self.assertEqual(verdict['temporal_claim_rechecks'][0]['index'],1)
        self.assertEqual(sorted(c['index'] for c in verdict['support_checks']),[0,1])

    def test_numeric_contradiction_is_never_rescued_by_recheck(self):
        class Judge:
            count=0
            def chat(self,*args):
                self.count+=1
                return {'unsupported_indices':[],'support_checks':[{'index':i,'span_ids':['a::s0']} for i in range(2)]}
        g=Judge();answer={'status':'answered','claims':[{'text':'干预8天。','citations':['a']},{'text':'干预5天。','citations':['a']}]}
        verdict=verify_answer(g,answer,[{'chunk_id':'a','text':'The intervention lasted 5 days.'}])
        self.assertEqual(verdict['unsupported_indices'],[0]);self.assertEqual(g.count,1)


if __name__=='__main__':unittest.main()
