"""Interchangeable dense ranking. Chroma is optional and receives explicit vectors."""
from dataclasses import asdict
from pathlib import Path
import hashlib,json,time,threading
import numpy as np

_LOCK=threading.RLock()

class NumpyIndex:
    def rank(self,candidates,vectors,queries,k=30):
        start=time.perf_counter();v=np.asarray(vectors,dtype=float);q=np.asarray(queries,dtype=float)
        norms=np.linalg.norm(v,axis=1)+1e-12;rankings=[]
        for query in q:
            scores=v@query/(norms*(np.linalg.norm(query)+1e-12))
            indices=np.argsort(-scores,kind='stable')[:k]
            rankings.append([{**asdict(candidates[int(i)]),'vector_score':float(scores[int(i)])} for i in indices])
        return rankings,{'backend':'numpy','index_ms':0,'query_ms':round((time.perf_counter()-start)*1000,3)}

class ChromaIndex:
    def __init__(self,path,model_signature):
        try:import chromadb
        except ImportError:raise ValueError('未安装可选本地索引依赖，请安装requirements-vector-experiment.txt或使用numpy检索。') from None
        self.client=chromadb.PersistentClient(path=str(Path(path).resolve()))
        name='bpa-'+hashlib.sha256(model_signature.encode()).hexdigest()[:24]
        self.collection=self.client.get_or_create_collection(name=name,embedding_function=None,metadata={'hnsw:space':'cosine'})
    @staticmethod
    def ids(candidates):
        return [hashlib.sha256((c.chunk_id+'\0'+c.text).encode()).hexdigest() for c in candidates]
    def rank(self,candidates,vectors,queries,k=30):
        start=time.perf_counter();vectors=np.asarray(vectors,dtype=float);queries=np.asarray(queries,dtype=float)
        if vectors.ndim!=2 or queries.ndim!=2 or vectors.shape[1]!=queries.shape[1] or not np.isfinite(vectors).all() or not np.isfinite(queries).all():raise ValueError('本地向量索引的维度或数值无效')
        ids=self.ids(candidates);by_id=dict(zip(ids,candidates));inserted=0
        with _LOCK:
            # Content-derived IDs prevent stale text being returned under an old ID.
            present=set()
            for offset in range(0,len(ids),256):present.update(self.collection.get(ids=ids[offset:offset+256],include=[])['ids'])
            missing=[i for i,key in enumerate(ids) if key not in present]
            for offset in range(0,len(missing),128):
                batch=missing[offset:offset+128]
                self.collection.upsert(ids=[ids[i] for i in batch],embeddings=vectors[batch].tolist(),
                    documents=[candidates[i].text for i in batch],
                    metadatas=[{'paper_id':candidates[i].paper_id,'chunk_id':candidates[i].chunk_id,'page':candidates[i].page} for i in batch])
                inserted+=len(batch)
            papers=sorted({c.paper_id for c in candidates})
            old=self.collection.get(where={'paper_id':{'$in':papers}},include=[])['ids']
            stale=[key for key in old if key not in by_id]
            for offset in range(0,len(stale),256):self.collection.delete(ids=stale[offset:offset+256])
            index_ms=(time.perf_counter()-start)*1000;query_start=time.perf_counter()
            # Exact eligible IDs enforce both paper scope and current text versions.
            result=self.collection.query(query_embeddings=queries.tolist(),ids=ids,n_results=min(k,len(ids)),include=['distances'])
            rankings=[]
            for keys,distances in zip(result['ids'],result['distances']):
                if any(key not in by_id for key in keys):raise ValueError('本地索引返回了范围外或过期的文献片段')
                rankings.append([{**asdict(by_id[key]),'vector_score':1-float(distance)} for key,distance in zip(keys,distances)])
        return rankings,{'backend':'chroma','index_ms':round(index_ms,3),'query_ms':round((time.perf_counter()-query_start)*1000,3),
                         'inserted':inserted,'removed_stale':len(stale),'embedding_generation':'external_explicit_vectors_only'}

def dense_rankings(candidates,vectors,queries,gateway):
    backend=getattr(gateway,'vector_backend','numpy')
    if backend=='numpy':return NumpyIndex().rank(candidates,vectors,queries)
    if backend=='pgvector':
        from biopaper.pgvector_backend import PgVectorIndex
        signature=json.dumps([str(Path(gateway.root).resolve()),getattr(gateway,'embedding_model','unknown'),len(vectors[0]),getattr(gateway,'embedding_base','')])
        return PgVectorIndex(getattr(gateway,'pgvector_dsn',''),signature,getattr(gateway,'pgvector_search','exact')).rank(candidates,vectors,queries)
    if backend!='chroma':raise ValueError('未知向量存储后端')
    signature=json.dumps([getattr(gateway,'embedding_model','unknown'),len(vectors[0]),getattr(gateway,'embedding_base','')])
    return ChromaIndex(Path(gateway.root)/'workspace_data'/'chroma',signature).rank(candidates,vectors,queries)
