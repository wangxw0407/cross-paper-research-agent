import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from biopaper.answer_coverage import audit_coverage
from biopaper.workspace_engine import validated_chat
from biopaper.workspace_api import TaskInput


class CompletionContract(unittest.TestCase):
    def test_http_402_is_not_retried_or_mislabelled_as_a_different_provider(self):
        import io
        from urllib.error import HTTPError
        from biopaper.model_gateway import Gateway
        from biopaper.ui_shared import error_message
        with tempfile.TemporaryDirectory() as path:
            root=Path(path);(root/'.env').write_text('CHAT_BASE_URL=https://api.deepseek.com\nCHAT_API_KEY=fixture-key\nCHAT_MODEL=deepseek-v4-pro\n',encoding='utf-8')
            gateway=Gateway(root,None)
            failure=HTTPError('https://fixture.invalid',402,'payment required',{},io.BytesIO(b'private error body'))
            with patch('biopaper.model_gateway.urllib.request.urlopen',side_effect=failure) as request:
                with self.assertRaisesRegex(RuntimeError,'余额不足') as caught:gateway.request('/chat/completions',{'model':gateway.model},'planner')
            self.assertEqual(request.call_count,1)
            self.assertNotIn('阿里云',error_message(caught.exception))
            self.assertNotIn('private error body',str(gateway.calls))

    def test_bad_auxiliary_audit_returns_unknown_without_certifying_or_erasing_facts(self):
        from biopaper.workspace_engine import coverage_or_review
        class Broken:
            def chat(self,*args):return {'requirements':[]}
        answer={'status':'answered','claims':[{'text':'已核查事实','citations':['c']}]}
        original=copy.deepcopy(answer)
        contract=[{'id':'R1','request_quote':'培养多久','requirement':'培养时长'}]
        result=coverage_or_review(Broken(),'培养多久？',answer,contract)
        self.assertEqual(answer,original)
        self.assertFalse(result['complete']);self.assertFalse(result['is_model_assessment'])
        self.assertEqual(result['requirements'][0]['status'],'uncertain')
        self.assertEqual(result['requirements'][0]['claim_indices'],[])
        self.assertEqual(result['review_requests'],['培养多久'])

    def test_audit_transport_errors_still_propagate(self):
        from biopaper.workspace_engine import coverage_or_review
        class Disconnected:
            def chat(self,*args):raise RuntimeError('connection failure')
        with self.assertRaises(RuntimeError):coverage_or_review(Disconnected(),'问题',{'claims':[]})

    def test_empty_planner_queries_use_only_its_actual_standalone_question(self):
        from biopaper.workspace_engine import plan_task
        class Planner:
            def chat(self,*args):return {'task':'qa','standalone_question':'这篇文章怎样评价功能？','queries':[],'paper_ids':['1'],'clarification':''}
        result=plan_task('按当前设置再回答一次',{}, {},{'1':'文献1'},Planner())
        self.assertEqual(result['queries'],['这篇文章怎样评价功能？'])
        self.assertEqual(result['paper_ids'],['1'])

    def test_bounded_answer_requires_a_cited_limitation_and_counts_as_complete(self):
        question='图中操作顺序能确定吗？'
        class Audit:
            def chat(self,*args):return {'requirements':[{'id':'R1','request_quote':question,'requirement':'说明图中能确定的操作关系','status':'bounded','claim_indices':[0,1],'gap':''}]}
        answer={'status':'answered','claims':[{'text':'两项操作处于同一阶段。','citations':['c']},{'kind':'inference','text':'仅凭该图不能确定精确先后。','citations':['c']}]}
        result=audit_coverage(Audit(),question,answer,validated_chat)
        self.assertTrue(result['complete']);self.assertFalse(result['missing_requests'])
        self.assertEqual(result['bounded_requests'],[question])
        answer['claims'][1]['text']='已经完整回答。'
        with self.assertRaises(ValueError):audit_coverage(Audit(),question,answer,validated_chat)

    def test_uncertain_is_not_asserted_as_a_definite_omission(self):
        question='请比较两种方法。'
        class Audit:
            def chat(self,*args):return {'requirements':[{'id':'R1','request_quote':question,'requirement':'比较方法','status':'uncertain','claim_indices':[],'gap':'需复核判断'}]}
        r=audit_coverage(Audit(),question,{'claims':[]},validated_chat)
        self.assertFalse(r['complete']);self.assertFalse(r['missing_requests']);self.assertEqual(r['review_requests'],[question])

    def test_api_accepts_configured_provider_models_without_endpoint_or_secret_fields(self):
        value=TaskInput(question='test',model='deepseek-v4-pro',verifier_model='deepseek-v4-pro')
        self.assertEqual(value.model,'deepseek-v4-pro')
        self.assertNotIn('api_key',TaskInput.model_fields)

    def test_model_choices_match_the_official_provider(self):
        from biopaper.model_gateway import available_model_options
        with tempfile.TemporaryDirectory() as p,patch.dict('os.environ',{},clear=True):
            root=Path(p)
            (root/'.env').write_text('CHAT_BASE_URL=https://api.deepseek.com\nCHAT_MODEL=deepseek-v4-pro\n',encoding='utf-8')
            self.assertEqual(available_model_options(root),('deepseek-v4-pro','deepseek-flash'))

    def test_container_contains_all_transitive_local_runtime_modules(self):
        import biopaper.workspace_engine
        package = Path(biopaper.workspace_engine.__file__).parent
        self.assertTrue((package / "resources/skills/qa.md").is_file())
        self.assertTrue((package / "workspace_api.py").is_file())


if __name__=='__main__':unittest.main()


class AuxiliaryFailureWorkflow(unittest.TestCase):
    from test_workspace_reliability import Reliability as _Fixture
    setUp=_Fixture.setUp
    tearDown=_Fixture.tearDown

    def test_empty_audit_and_extra_queries_preserve_verified_answer_and_finish(self):
        from test_workspace_reliability import QA
        from biopaper.workspace_engine import Workspace
        class Gateway(QA):
            def chat(self,instruction,data,purpose):
                if purpose.startswith('coverage'):return {'requirements':[]}
                if purpose.startswith('repair_queries'):return {'queries':['kidney','perfusion','organoid','cells']}
                result=super().chat(instruction,data,purpose)
                if purpose=='planner':result['queries']=[]
                return result
        result=Workspace(self.root,self.store,Gateway()).run(self.session,'概括kidney方法。')
        self.assertEqual(result['answer']['status'],'answered')
        self.assertTrue(result['answer']['claims'])
        self.assertFalse(result['coverage']['complete'])
        self.assertTrue(result['coverage']['audit_error'])
        self.assertEqual(self.store.task(result['task_id'])['status'],'completed')

    def test_null_optional_missing_does_not_discard_valid_paper_analysis(self):
        from support.fake_gateway import FakeGateway
        from biopaper.workspace_engine import Workspace
        class Gateway(FakeGateway):
            def chat(self,instruction,data,purpose):
                result=super().chat(instruction,data,purpose)
                if purpose=='analyst':result['missing']=None
                return result
        result=Workspace(self.root,self.store,Gateway()).run(self.session,'比较kidney方法。',requested='compare')
        self.assertEqual(result['answer']['status'],'answered')
        self.assertEqual(len(result['matrix']),3)
