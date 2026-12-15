import copy,tempfile,unittest
from pathlib import Path
from biopaper.task_planning import normalize_contract,planned_tasks,compound_contract,explicit_deliverable
from biopaper.workspace_engine import plan_task,Workspace
from biopaper.scope_rules import resolve_turn_scope
from biopaper.response_schemas import response_format
import test_workspace_reliability as fixtures

class PlanningContract(unittest.TestCase):
    question='比较两篇，然后整理报告。'
    def plan(self):
        return {'task':'report','decision':'proceed','clarification':'','subtasks':[
          {'id':'S1','task':'compare','request_quote':'比较两篇','depends_on':[]},
          {'id':'S2','task':'report','request_quote':'整理报告','depends_on':['S1']}]}
    def test_native_plan_is_a_validated_order_not_an_invented_fact(self):
        p=self.plan();normalize_contract(p,self.question,{})
        self.assertTrue(p['native_subtasks']);self.assertEqual(planned_tasks(p),['compare','report'])
        rows=compound_contract(p,self.question)
        self.assertEqual([r['request_quote'] for r in rows],['比较两篇','整理报告'])
        self.assertEqual([r['id'] for r in rows],['R1','R2'])
    def test_invalid_future_dependencies_cycles_and_fabricated_quotes_fail(self):
        for mutation in ('future','self','quote','missing_main'):
            p=self.plan()
            if mutation=='future':p['subtasks'][0]['depends_on']=['S2']
            if mutation=='self':p['subtasks'][0]['depends_on']=['S1']
            if mutation=='quote':p['subtasks'][0]['request_quote']='原文已经证明功能成熟'
            if mutation=='missing_main':p['subtasks'][1]['task']='gaps'
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):normalize_contract(p,self.question,{})
    def test_clarification_is_an_action_and_legacy_response_is_migrated_transparently(self):
        class Gateway:
            calls=0
            def chat(self,*args):
                self.calls+=1
                return {'task':'clarification','standalone_question':'分析目标是什么','queries':[],
                        'clarification':'请补充想解决的问题','clarification_fields':['evaluation_goal'],'clarification_subject':'user'}
        g=Gateway();p=plan_task('帮我分析一下',{}, {},{'1':'P'},g)
        self.assertEqual(g.calls,1);self.assertEqual(p['decision'],'clarify');self.assertEqual(p['task'],'qa')
        self.assertFalse(p['native_subtasks']);self.assertEqual(p['subtasks'],[])
        self.assertIn('目标',p['clarification'])
    def test_model_cannot_emit_a_fifth_task_in_the_schema(self):
        schema=response_format('planner',{'selected_papers':{'1':'P'}})['json_schema']['schema']['properties']
        self.assertNotIn('clarification',schema['task']['enum'])
        self.assertEqual(schema['decision']['enum'],['proceed','clarify'])
        self.assertIn('depends_on',schema['subtasks']['items']['properties'])
    def test_followup_anchors_use_only_actual_prior_user_inputs(self):
        p=self.plan();prior=self.question
        normalize_contract(p,'按刚才的要求继续。',{'recent_turns':[{'question':prior}]})
        rows=compound_contract(p,'按刚才的要求继续。')
        self.assertTrue(all(r['request_quote']=='按刚才的要求继续。' for r in rows))
    def test_old_single_task_plan_is_not_falsely_labeled_native_decomposition(self):
        p={'task':'qa','clarification':''};normalize_contract(p,'培养多久？',{})
        self.assertFalse(p['native_subtasks']);self.assertIsNone(compound_contract(p,'培养多久？'))
    def test_explicit_requests_cannot_be_swallowed_and_negations_are_not_commands(self):
        q='请输出阅读报告，正文必须逐项比较，并单独回答培养多久。'
        p={'task':'report','decision':'proceed','clarification':'','subtasks':[
            {'id':'S1','task':'report','request_quote':q,'depends_on':[]}]}
        with self.assertRaisesRegex(ValueError,'compare'):normalize_contract(copy.deepcopy(p),q,{},scope_size=2)
        q='请输出阅读报告，不需要逐项比较，也不用单独回答。'
        p['subtasks'][0]['request_quote']=q
        normalize_contract(p,q,{},scope_size=2)
        self.assertEqual(planned_tasks(p),['report'])
    def test_reading_is_not_an_extra_question_task(self):
        q='先逐篇阅读文献4和8，再写报告。'
        p={'task':'report','decision':'proceed','clarification':'','subtasks':[
            {'id':'S1','task':'qa','request_quote':'逐篇阅读文献4和8','depends_on':[]},
            {'id':'S2','task':'report','request_quote':'写报告','depends_on':['S1']}]}
        with self.assertRaisesRegex(ValueError,'内部准备'):normalize_contract(p,q,{},scope_size=2)
    def test_delivery_constraint_is_not_a_mention_of_report_contents(self):
        self.assertEqual(explicit_deliverable('我需要带后续问题的对照报告：先比较，再提出假设。'),'report')
        self.assertIsNone(explicit_deliverable('我需要报告中的实验数值。'))
        self.assertEqual(explicit_deliverable('我需要报告，但重点是后续研究。'),'gaps')
        q='我需要完整报告：比较两篇。';p=self.plan();p['task']='compare'
        p['subtasks']=[{'id':'S1','task':'compare','request_quote':'比较两篇','depends_on':[]}]
        with self.assertRaisesRegex(ValueError,'交付report'):normalize_contract(p,q,{},scope_size=2)

class PairScope(unittest.TestCase):
    def test_one_subtask_mention_does_not_erase_the_unique_pair(self):
        q='先说明文献4的方法，再比较两篇证据。'
        self.assertEqual(resolve_turn_scope(q,['4','8'],None,['4','8']),['4','8'])
        self.assertEqual(resolve_turn_scope(q,['4','8','12'],['4','8'],['4','8']),['4','8'])
    def test_pair_never_relies_on_a_model_guess_or_escapes_a_user_restriction(self):
        with self.assertRaises(ValueError):resolve_turn_scope('请比较两篇。',['4','8','12'],None,['4','8'])
        self.assertEqual(resolve_turn_scope('只用文献4，不需要比较两篇。',['4','8'],None,['4','8']),['4'])
        with self.assertRaises(ValueError):resolve_turn_scope('文献40和这两篇有什么不同？',['4','8'],None,['40'])

class CompoundPipeline(unittest.TestCase):
    setUp=fixtures.Reliability.setUp
    tearDown=fixtures.Reliability.tearDown
    def test_all_task_specs_reach_synthesis_and_completeness_cannot_drop_the_extra_task(self):
        question='比较文献1和2，再整理阅读报告，最后提出一条后续研究问题。'
        class Compound(fixtures.QA):
            def chat(self,instruction,data,purpose):
                if purpose=='planner':
                    self.seen.append((purpose,data))
                    return {'task':'report','decision':'proceed','standalone_question':question,'queries':['kidney'],
                      'paper_ids':['1','2'],'dimensions':[],'clarification':'','subtasks':[
                        {'id':'S1','task':'compare','request_quote':'比较文献1和2','depends_on':[]},
                        {'id':'S2','task':'report','request_quote':'整理阅读报告','depends_on':['S1']},
                        {'id':'S3','task':'gaps','request_quote':'提出一条后续研究问题','depends_on':['S2']}]}
                return super().chat(instruction,data,purpose)
        g=Compound();result=Workspace(self.root,self.store,g).run(self.session,question)
        synthesis=next(d for p,d in g.seen if p=='synthesis')
        self.assertEqual([s['task'] for s in synthesis['task_plan']],['compare','report','gaps'])
        for name in ('跨文献比较','整理阅读报告','提出待验证研究问题'):self.assertIn(name,synthesis['skill'])
        checks=[d for p,d in g.seen if p=='coverage']
        self.assertEqual([r['request_quote'] for r in checks[0]['contract']],
                         ['比较文献1和2','整理阅读报告','提出一条后续研究问题'])
        # The fixture only answers a fact. A plan alone must never certify that
        # the requested future research question has actually been answered.
        self.assertFalse(result['coverage']['complete'])

if __name__=='__main__':unittest.main()
