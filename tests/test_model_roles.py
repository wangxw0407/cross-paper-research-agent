import json
import tempfile
import unittest
from pathlib import Path
from biopaper.model_gateway import Gateway, model_settings
from biopaper.response_schemas import response_format
import test_workspace_reliability as regression


class ModelRoles(unittest.TestCase):
    def test_schema_restricts_source_ids_without_encoding_answers(self):
        schema=response_format('synthesis',{'allowed_ids':['paper:span1']})['json_schema']['schema']
        self.assertEqual(schema['properties']['claims']['items']['properties']['citations']['items']['enum'],['paper:span1'])
        self.assertNotIn('3 days',str(schema))
        judge=response_format('verifier:repair',{'checks':[{'cited_evidence':[{'source_spans':[{'span_id':'a::s0'}]}]}]})
        self.assertEqual(judge['json_schema']['schema']['properties']['support_checks']['items']['properties']['span_ids']['items']['enum'],['a::s0'])

    def test_roles_and_repair_use_selected_model(self):
        with tempfile.TemporaryDirectory() as folder:
            gateway=Gateway(Path(folder),None,model='qwen-plus',verifier_model='qwen4-max')
            payloads=[]
            def request(route,payload,purpose):
                payloads.append((purpose,payload))
                return {'choices':[{'message':{'content':'{"ok":true}'},'finish_reason':'stop'}]}
            gateway.request=request
            for purpose in ('planner','synthesis','verifier','verifier:repair','synthesis:repair'):
                gateway.chat('instruction',{},purpose)
            self.assertEqual([p['model'] for _,p in payloads],['qwen-plus','qwen-plus','qwen4-max','qwen4-max','qwen-plus'])
            self.assertTrue(all(p['enable_thinking'] is False for _,p in payloads))

    def test_project_defaults_and_explicit_override(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            (root/'model_settings.json').write_text(json.dumps({'generation_model':'qwen4-max','verification_model':'qwen-plus'}),encoding='utf-8')
            default=Gateway(root,None)
            self.assertEqual((default.model,default.verifier_model),('qwen4-max','qwen-plus'))
            explicit=Gateway(root,None,model='qwen-turbo')
            self.assertEqual((explicit.model,explicit.verifier_model),('qwen-turbo','qwen-turbo'))
            self.assertNotEqual(default.configuration(),explicit.configuration())

    def test_array_response_remains_a_format_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            gateway=Gateway(Path(folder),None)
            gateway.request=lambda *args:{'choices':[{'message':{'content':'[{"ok":true}]'}}]}
            with self.assertRaises(ValueError):gateway.chat('json',{})

    def test_settings_show_both_models_and_preserve_old_session_options(self):
        from streamlit.testing.v1 import AppTest
        with tempfile.TemporaryDirectory() as folder:
            script='from pathlib import Path\nimport streamlit as st\nfrom biopaper.ui_analysis import analysis_settings\n'+f'analysis_settings(Path({Path(folder).as_posix()!r}))\n'
            app=AppTest.from_string(script)
            app.session_state['ws_saved_options']={'mode':'bm25','model':'qwen-turbo','rerank':True}
            app.run()
            self.assertFalse(app.exception)
            model=next(s for s in app.selectbox if s.label=='回答模型')
            judge=next(s for s in app.selectbox if s.label=='核查模型')
            self.assertIn('通义千问 Max',model.options)
            model.select('qwen4-max');judge.select('qwen-plus');app.run()
            self.assertFalse(app.exception)
            self.assertEqual(app.session_state['ws_saved_options']['model'],'qwen4-max')
            self.assertEqual(app.session_state['ws_saved_options']['verifier_model'],'qwen-plus')
            (Path(folder)/'model_settings.json').write_text(json.dumps({'generation_model':'qwen4-max','verification_model':'qwen4-max','profile_revision':'rollout1'}),encoding='utf-8')
            app.run()
            self.assertEqual(app.session_state['ws_saved_options']['verifier_model'],'qwen4-max')
            next(s for s in app.selectbox if s.label=='核查模型').select('qwen-plus');app.run()
            self.assertEqual(app.session_state['ws_saved_options']['verifier_model'],'qwen-plus')


class ConfiguredProviderModels(unittest.TestCase):
    def test_custom_chat_and_verifier_remain_selected_in_the_ui(self):
        from streamlit.testing.v1 import AppTest
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder, patch.dict('os.environ', {
            'CHAT_BASE_URL': 'https://api.deepseek.com/v1',
            'CHAT_MODEL': 'configured-chat', 'CHAT_VERIFIER_MODEL': 'configured-review'}):
            root = Path(folder)
            (root / '.env').write_text(
                'CHAT_BASE_URL=https://api.deepseek.com/v1\n'
                'CHAT_MODEL=configured-chat\n'
                'CHAT_VERIFIER_MODEL=configured-review\n', encoding='utf-8')
            script = ('from pathlib import Path\n'
                      'from biopaper.ui_analysis import analysis_settings\n'
                      f'analysis_settings(Path({root.as_posix()!r}))\n')
            app = AppTest.from_string(script).run(timeout=15)
            self.assertFalse(app.exception)
            self.assertEqual(app.session_state['ws_saved_options']['model'], 'configured-chat')
            self.assertEqual(app.session_state['ws_saved_options']['verifier_model'], 'configured-review')


class RoleResume(unittest.TestCase):
    setUp=regression.Reliability.setUp
    tearDown=regression.Reliability.tearDown
    run_qa=regression.Reliability.run_qa

    def test_changed_verifier_cannot_reuse_completed_task_as_same_request(self):
        class Split(regression.QA):
            verifier='qwen-plus'
            def configuration(self):return {'generation_model':self.model,'verification_model':self.verifier}
        gateway=Split()
        first=self.run_qa('kidney',gateway)
        gateway.verifier='qwen4-max'
        with self.assertRaises(ValueError):self.run_qa('kidney',gateway,resume=first['task_id'])


if __name__=='__main__':unittest.main()
