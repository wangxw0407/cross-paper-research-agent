import unittest,tempfile
from pathlib import Path
from dataclasses import dataclass
import numpy as np
from biopaper.vector_backends import NumpyIndex,ChromaIndex
from biopaper.model_gateway import Gateway

@dataclass
class Piece:
    chunk_id:str;paper_id:str;title:str;page:int;text:str

class MatrixTests(unittest.TestCase):
    def test_matrix_reuse_is_exact_bounded_and_invalidates_changed_text(self):
        scratch=Path(__file__).parent/'.tmp';scratch.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as p:
            root=Path(p);(root/'.env').write_text('CHAT_BASE_URL=https://fixture.invalid\nCHAT_MODEL=fixture\nCHAT_API_KEY=fake\nEMBEDDING_BASE_URL=https://fixture.invalid\nEMBEDDING_API_KEY=fake\n',encoding='utf8')
            g=Gateway(root,None);calls=[]
            def embed(texts):calls.append(texts);return [[float(len(t)),1.] for t in texts]
            g.embeddings=embed;pieces=[Piece('a','1','A',1,'text')]
            first=g.candidate_vectors(pieces);second=g.candidate_vectors(pieces)
            self.assertIs(first,second);self.assertEqual(len(calls),1)
            pieces[0].text='new text';third=g.candidate_vectors(pieces);self.assertFalse(np.array_equal(first,third))
            g.matrix_cache_budget=1;g._matrix_cache.clear();g.candidate_vectors(pieces);self.assertFalse(g._matrix_cache)

try:import chromadb
except ImportError:chromadb=None

@unittest.skipUnless(chromadb,'optional Chroma dependency tested in isolated environment')
class ChromaTests(unittest.TestCase):
    def test_scope_current_content_updates_and_persistence(self):
        scratch=Path(__file__).parent/'.tmp';scratch.mkdir(exist_ok=True)
        # The embedded Rust client keeps its DB open for the process lifetime on
        # Windows. Preserve this isolated directory for inspection after exit.
        p=tempfile.mkdtemp(prefix='chroma-test-',dir=scratch)
        if p:
            pieces=[Piece('a','1','A',1,'old'),Piece('b','2','B',1,'other')];vectors=[[1.,0.],[0.,1.]]
            index=ChromaIndex(Path(p),'fixture')
            _,detail=index.rank(pieces,vectors,[[1.,0.]],2);self.assertEqual(detail['inserted'],2)
            found,_=index.rank(pieces[1:],vectors[1:],[[1.,0.]],1);self.assertEqual(found[0][0]['paper_id'],'2')
            old=ChromaIndex.ids(pieces[:1])[0];pieces[0].text='updated'
            found,detail=index.rank(pieces,vectors,[[1.,0.]],2)
            self.assertEqual(detail['removed_stale'],1);self.assertNotIn(old,index.collection.get(include=[])['ids'])
            reopened=ChromaIndex(Path(p),'fixture');found,detail=reopened.rank(pieces,vectors,[[1.,0.]],2)
            self.assertEqual(detail['inserted'],0);self.assertEqual(found[0][0]['text'],'updated')
            numpy,_=NumpyIndex().rank(pieces,vectors,[[1.,0.]],2)
            self.assertEqual([x['chunk_id'] for x in found[0]],[x['chunk_id'] for x in numpy[0]])
