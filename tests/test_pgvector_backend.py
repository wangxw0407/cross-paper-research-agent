import os,json,uuid,unittest,tempfile
from pathlib import Path
from dataclasses import dataclass
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from biopaper.pgvector_backend import PgVectorIndex

@dataclass
class Piece:
    chunk_id:str;paper_id:str;title:str;page:int;text:str

class PgValidation(unittest.TestCase):
    def test_input_dimension_nonfinite_and_zero_vectors_fail_before_connecting(self):
        c=[Piece('a','1','A',1,'text')]
        for v,q in [([[0,0]],[[1,0]]),([[1,float('nan')]],[[1,0]]),([[1,0]],[[1,0,0]])]:
            with self.assertRaises(ValueError):PgVectorIndex.validate(c,v,q,5,'exact')
        with self.assertRaises(ValueError):PgVectorIndex.validate(c,[np.ones(4001)],[np.ones(4001)],5,'hnsw')
    def test_configuration_never_exposes_database_password(self):
        from biopaper.model_gateway import Gateway
        scratch=Path(__file__).parent/'.tmp';scratch.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as p:
            root=Path(p);(root/'.env').write_text('VECTOR_STORE_BACKEND=pgvector\nPGVECTOR_DSN=postgresql://name:private-password@127.0.0.1/db\n',encoding='utf8')
            g=Gateway(root,None);config=json.dumps(g.configuration())
            self.assertNotIn('private-password',config);self.assertNotIn('postgresql://',config)
            self.assertEqual(g.pgvector_search,'exact');self.assertIn('target_hash',config)

try:import psycopg
except ImportError:psycopg=None

@unittest.skipUnless(psycopg and os.environ.get('PGVECTOR_TEST_DSN'),'optional actual database test; run in isolated pgvector environment')
class PgIntegration(unittest.TestCase):
    def setUp(self):
        self.dsn=os.environ['PGVECTOR_TEST_DSN'];self.signature='fixture-'+uuid.uuid4().hex
        self.c=[Piece('a','1','A',1,'old'),Piece('b','2','B',1,'other')];self.v=[[1.,0.],[0.,1.]]
    def index(self,mode='exact'):return PgVectorIndex(self.dsn,self.signature,mode)
    def test_scope_versions_and_reopen(self):
        a,d=self.index().rank(self.c,self.v,[[1.,0.]],2);self.assertEqual(d['inserted'],2)
        a,d=self.index().rank(self.c[1:],self.v[1:],[[1.,0.]],1);self.assertEqual(a[0][0]['paper_id'],'2')
        old=PgVectorIndex.ids(self.c[:1])[0];self.c[0].text='updated'
        a,d=self.index().rank(self.c,self.v,[[1.,0.]],2);self.assertEqual(d['inserted'],1);self.assertEqual(a[0][0]['text'],'updated')
        a,d=self.index().rank(self.c,self.v,[[1.,0.]],2);self.assertEqual(d['inserted'],0)
        self.assertNotEqual(old,PgVectorIndex.ids(self.c[:1])[0])
    def test_concurrent_sync_does_not_duplicate_content(self):
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:self.index().rank(self.c,self.v,[[1.,0.]],2),range(2)))
        self.assertEqual(sum(d['inserted'] for a,d in results),2)
        self.assertTrue(all(len(a[0])==2 for a,d in results))
    def test_storage_dimension_error_is_rolled_back_and_sanitized(self):
        self.index().rank(self.c,self.v,[[1.,0.]],2)
        new=[Piece('c','3','C',1,'changed')]
        with self.assertRaisesRegex(ValueError,'PostgreSQL连接或pgvector操作失败'):
            self.index().rank(new,[[1.,0.,0.]],[[1.,0.,0.]],1)
        a,d=self.index().rank(self.c,self.v,[[1.,0.]],2);self.assertEqual(d['inserted'],0);self.assertEqual(len(a[0]),2)
    def test_2048_dimension_half_index_and_full_precision_rerank(self):
        rng=np.random.default_rng(7);v=rng.normal(size=(2,2048));q=v[0]
        a,d=self.index('hnsw').rank(self.c,v,[q],2)
        self.assertEqual(a[0][0]['chunk_id'],'a');self.assertEqual(d['precision'],'float32; halfvec HNSW candidates then full vector rerank')
        a,d=self.index('hnsw').rank(self.c[1:],v[1:],[q],2);self.assertEqual(len(a[0]),1);self.assertEqual(a[0][0]['paper_id'],'2')
    def test_real_gateway_backend_routing_and_model_namespace_isolation(self):
        from biopaper.vector_backends import dense_rankings
        from types import SimpleNamespace
        g=SimpleNamespace(root=self.signature,vector_backend='pgvector',pgvector_dsn=self.dsn,pgvector_search='exact',embedding_model='first',embedding_base='fixture')
        a,d=dense_rankings(self.c,self.v,[[1.,0.]],g);self.assertEqual(a[0][0]['chunk_id'],'a')
        g.embedding_model='second'
        a,d=dense_rankings(self.c,self.v[::-1],[[1.,0.]],g);self.assertEqual(a[0][0]['chunk_id'],'b');self.assertEqual(d['inserted'],2)
        g.embedding_model='first'
        a,d=dense_rankings(self.c,self.v,[[1.,0.]],g);self.assertEqual(a[0][0]['chunk_id'],'a');self.assertEqual(d['inserted'],0)
