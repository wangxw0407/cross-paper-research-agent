"""Meaningful state transitions, provenance, isolation and follow-up regressions."""
import unittest,copy
from biopaper.research_memory import ResearchMemory,explicit_updates,augment_question
from biopaper.workspace_engine import Workspace
import test_workspace_reliability as fixture

class ResearchTests(unittest.TestCase):
    setUp=fixture.Reliability.setUp
    tearDown=fixture.Reliability.tearDown
    def test_explicit_environment_replaces_previous_and_preserves_quote(self):
        m=ResearchMemory(self.store);m.apply_input(self.session,'现在只讨论体内体系。','a')
        m.apply_input(self.session,'现在改成只讨论体外培养体系，先不考虑移植。','b')
        state=m.context(self.session)
        self.assertEqual(state['conditions']['研究环境']['value'],'仅讨论体外条件')
        self.assertIn('体外',state['conditions']['研究环境']['source_quote'])
        revision=state['revision'];m.apply_input(self.session,'现在改成只讨论体外培养体系，先不考虑移植。','b')
        self.assertEqual(m.context(self.session)['revision'],revision)
    def test_question_and_paper_statement_do_not_become_user_conditions(self):
        for text in ('是否只讨论体外？','论文说只讨论体外体系。','不是只讨论体外体系。'):
            updates,goal=explicit_updates(text);self.assertEqual(updates,[],text)
    def test_temporary_condition_expires_and_other_session_is_isolated(self):
        m=ResearchMemory(self.store);m.apply_input(self.session,'本次只讨论体外。','a')
        self.assertTrue(m.context(self.session)['conditions'])
        m.apply_input(self.session,'继续说明方法。','b');self.assertFalse(m.context(self.session)['conditions'])
        other=self.store.new_session('other',['1']);self.assertFalse(m.context(other)['conditions'])
    def test_topic_change_hides_old_task_state(self):
        m=ResearchMemory(self.store);m.apply_input(self.session,'现在只讨论体外。','a')
        topic=self.store.add_collection('new topic');self.store.set_session_topic(self.session,topic)
        self.assertFalse(m.context(self.session)['conditions'])
    def test_condition_only_turn_acknowledges_without_paid_model_and_next_plan_receives_state(self):
        Workspace(self.root,self.store,fixture.QA()).run(self.session,'kidney方法')
        g=fixture.QA();result=Workspace(self.root,self.store,g).run(self.session,'现在改成只讨论体外培养体系，先不考虑移植。')
        self.assertTrue(result['memory_update_only']);self.assertFalse(g.seen)
        g=fixture.QA();Workspace(self.root,self.store,g).run(self.session,'在这个限制下解释kidney。')
        history=next(d['history'] for p,d in g.seen if p=='planner')
        self.assertIn('仅讨论体外条件',str(history['research_task']))
        self.assertLessEqual(history['context_characters'],6000)
    def test_unfinished_requirement_survives_and_is_explicitly_inherited(self):
        class Partial(fixture.QA):
            def chat(self,instruction,data,purpose):
                if purpose=='coverage':return {'requirements':[{'id':'R1','request_quote':'kidney方法','requirement':'解释kidney方法','status':'partial','claim_indices':[0],'gap':'少了依据'}]}
                return super().chat(instruction,data,purpose)
        Workspace(self.root,self.store,Partial()).run(self.session,'kidney方法')
        m=ResearchMemory(self.store);state=m.context(self.session)
        self.assertTrue(state['open_items']);question,ids=augment_question('把刚才没答完的补上。',state)
        self.assertIn('kidney方法',question);self.assertTrue(ids)
        result=Workspace(self.root,self.store,fixture.QA()).run(self.session,'把刚才没答完的补上。')
        self.assertTrue(result['memory_info']['inherited_requirement_ids'])
        self.assertFalse(m.context(self.session)['open_items'])
    def test_updated_document_invalidates_pending_items(self):
        m=ResearchMemory(self.store)
        task=self.store.start_task(self.session,{})
        self.store.finish_task(task,{}, {'question':'kidney','summary':'partial','effective_scope':['1'],'document_versions':{'1':'old'},
            'coverage':{'complete':False,'requirements':[{'id':'R1','request_quote':'kidney','requirement':'method','status':'missing'}]}})
        self.assertTrue(m.context(self.session,{'1':'old'},['1'])['open_items'])
        self.assertFalse(m.context(self.session,{'1':'new'},['1'])['open_items'])
    def test_explicit_card_can_be_edited_and_cleared_without_creating_paper_facts(self):
        m=ResearchMemory(self.store);m.replace_user_card(self.session,'比较方法','先结构\n后功能','暂不采用方案A：预算限制','u1')
        state=m.context(self.session);self.assertEqual(len(state['conditions']),2)
        self.assertEqual(state['goal']['origin'],'user_requirement')
        m.replace_user_card(self.session,'','','','u2');self.assertIsNone(m.context(self.session)['goal'])
    def test_rejected_option_can_be_explicitly_allowed_later(self):
        m=ResearchMemory(self.store);m.apply_input(self.session,'先不考虑移植。','a')
        self.assertEqual(m.context(self.session)['rejected_options'][0]['option'],'移植')
        m.apply_input(self.session,'现在可以考虑移植了。','b')
        self.assertFalse(m.context(self.session)['rejected_options'])
        self.assertIn('可以考虑',m.context(self.session)['conditions']['选项:移植']['value'])
    def test_temporary_override_restores_session_condition_next_turn(self):
        m=ResearchMemory(self.store);m.apply_input(self.session,'现在只讨论体外。','a')
        m.apply_input(self.session,'本轮只讨论体内。','b')
        self.assertIn('体内',m.context(self.session)['conditions']['研究环境']['value'])
        m.apply_input(self.session,'继续解释。','c')
        self.assertIn('体外',m.context(self.session)['conditions']['研究环境']['value'])
    def test_feedback_reopens_work_without_using_the_correction_as_evidence(self):
        result=Workspace(self.root,self.store,fixture.QA()).run(self.session,'kidney方法')
        self.store.add_feedback(result['task_id'],'证据不支持','this is my unsupported replacement',0)
        state=ResearchMemory(self.store).context(self.session)
        self.assertEqual(state['open_items'][-1]['origin'],'user_correction_requires_recheck')
        self.assertNotIn('unsupported replacement',str(state))
