import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from biopaper.grounded_answer import provider_config
from biopaper.model_gateway import Gateway
from biopaper.workspace_store import Store


class Response(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self,*args): self.close()


class ProviderSplit(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.env=patch.dict('os.environ',{},clear=True);self.env.start()
        self.addCleanup(self.tmp.cleanup);self.addCleanup(self.env.stop)

    def configure(self,text):
        (self.root/'.env').write_text(text,encoding='utf-8')

    def test_new_chat_endpoint_cannot_receive_legacy_secret(self):
        self.configure('DASHSCOPE_API_KEY=legacy\nCHAT_BASE_URL=https://school.test/v1\n')
        with self.assertRaisesRegex(ValueError,'CHAT_API_KEY'):provider_config(self.root)
        self.assertEqual(provider_config(self.root,'embedding')[0],'legacy')

    def test_chat_and_embedding_send_independent_credentials(self):
        self.configure('CHAT_MODEL=platform-id\nCHAT_API_KEY=school\nCHAT_BASE_URL=https://school.test/v1/\nDASHSCOPE_API_KEY=legacy\nDASHSCOPE_BASE_URL=https://old.test/v1\n')
        gateway=Gateway(self.root,None);requests=[]
        def respond(req,**kwargs):
            requests.append((req.full_url,req.get_header('Authorization')))
            return Response(b'{"usage":{}}')
        with patch('biopaper.model_gateway.urllib.request.urlopen',side_effect=respond):
            gateway.request('/chat/completions',{'model':'chat'},'planner')
            gateway.request('/embeddings',{'model':'embed'},'embedding')
        self.assertEqual(requests,[('https://school.test/v1/chat/completions','Bearer school'),('https://old.test/v1/embeddings','Bearer legacy')])
        self.assertNotIn('Bearer',str(gateway.configuration()))

    def test_custom_model_migrates_ui_defaults_and_disables_schema_assumption(self):
        (self.root/'model_settings.json').write_text(json.dumps({'generation_model':'qwen4-max','verification_model':'qwen-plus','output_mode':'json_schema'}))
        self.configure('CHAT_MODEL=exact-platform-id\nCHAT_BASE_URL=https://school.test/v1\nCHAT_API_KEY=school\n')
        gateway=Gateway(self.root,None)
        self.assertEqual((gateway.model,gateway.verifier_model,gateway.output_mode),('exact-platform-id','exact-platform-id','json_object'))
        before=gateway.configuration()
        self.configure('CHAT_MODEL=exact-platform-id\nCHAT_BASE_URL=https://other.test/v1\nCHAT_API_KEY=school\n')
        self.assertNotEqual(before,Gateway(self.root,None).configuration())

    def test_native_embedding_dimensions_and_model_cache_isolation(self):
        self.configure('DASHSCOPE_API_KEY=fixture\nEMBEDDING_DIMENSIONS=3\nEMBEDDING_SEND_DIMENSIONS=false\n')
        store=Store(self.root);payloads=[]
        def service(route,payload,purpose):
            payloads.append(payload)
            return {'data':[{'index':i,'embedding':[1.,2.,3.]} for i in range(len(payload['input']))]}
        first=Gateway(self.root,store,embedding_model='embed-A');first.request=service
        self.assertEqual(first.embeddings(['text']),[[1.,2.,3.]])
        first.embeddings(['text'])
        second=Gateway(self.root,store,embedding_model='embed-B');second.request=service
        second.embeddings(['text'])
        self.assertEqual(len(payloads),2)
        self.assertTrue(all('dimensions' not in p for p in payloads))
        self.assertFalse(first.valid_vector([1.,2.]))

    def test_new_endpoint_requires_exact_model_before_any_request(self):
        self.configure('CHAT_BASE_URL=https://school.test/v1\nCHAT_API_KEY=school\n')
        with self.assertRaisesRegex(ValueError,'CHAT_MODEL'):Gateway(self.root,None)

    def test_embedding_batches_follow_provider_setting(self):
        self.configure('DASHSCOPE_API_KEY=fixture\nEMBEDDING_DIMENSIONS=3\nEMBEDDING_BATCH_SIZE=2\n')
        g=Gateway(self.root,Store(self.root));sizes=[]
        def service(route,payload,purpose):
            sizes.append(len(payload['input']))
            return {'data':[{'index':i,'embedding':[1.,2.,3.]} for i,_ in enumerate(payload['input'])]}
        g.request=service
        self.assertEqual(len(g.embeddings(['a','b','c','d','e'])),5)
        self.assertEqual(sizes,[2,2,1])

    def test_deepseek_thinking_matches_recorded_setting_and_uses_final_content(self):
        for enabled in (False,True):
            gateway=Gateway(self.root,None,model='deepseek-v4-pro',enable_thinking=enabled)
            payloads=[]
            def request(route,payload,purpose):
                payloads.append(payload)
                return {'choices':[{'message':{'content':'{"ok":true}','reasoning_content':'not an answer'},'finish_reason':'stop'}]}
            gateway.request=request
            self.assertEqual(gateway.chat('JSON',{}),{'ok':True})
            self.assertEqual(payloads[0]['thinking']['type'],'enabled' if enabled else 'disabled')
            self.assertNotIn('enable_thinking',payloads[0])


if __name__=='__main__':unittest.main()
