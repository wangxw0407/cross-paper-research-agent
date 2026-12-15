"""Optional real PostgreSQL dense backend, with strict eligible-content filtering."""
from dataclasses import asdict
import hashlib,time
import numpy as np

class PgVectorIndex:
    def __init__(self,dsn,signature,mode='exact',explain=False,force_ann_plan=False):
        if not dsn:raise ValueError('使用pgvector需配置PGVECTOR_DSN连接串；当前默认后端不需要数据库。')
        if mode not in ('exact','hnsw'):raise ValueError('PGVECTOR_SEARCH只能为exact或hnsw')
        self.dsn,self.mode,self.explain=dsn,mode,explain
        self.force_ann_plan=bool(force_ann_plan)
        if self.force_ann_plan and mode!='hnsw':raise ValueError('强制ANN计划仅用于hnsw诊断实验')
        self.table='bpa_v_'+hashlib.sha256(signature.encode()).hexdigest()[:24]
        self.lock=int(hashlib.sha256(signature.encode()).hexdigest()[:15],16)
    @staticmethod
    def ids(candidates):
        return [hashlib.sha256((c.chunk_id+'\0'+c.text).encode()).hexdigest() for c in candidates]
    @staticmethod
    def validate(candidates,vectors,queries,k,mode):
        v=np.asarray(vectors,dtype=np.float32);q=np.asarray(queries,dtype=np.float32)
        if (not candidates or v.ndim!=2 or q.ndim!=2 or len(v)!=len(candidates) or not len(q)
            or v.shape[1]!=q.shape[1] or not 1<=v.shape[1]<=16000
            or not np.isfinite(v).all() or not np.isfinite(q).all()
            or np.any(np.linalg.norm(v,axis=1)==0) or np.any(np.linalg.norm(q,axis=1)==0)
            or type(k) is not int or k<1):raise ValueError('pgvector输入的数量、维度或向量数值无效')
        if mode=='hnsw' and v.shape[1]>4000:raise ValueError('半精度HNSW最多4000维，请使用exact或更改向量模型')
        return v,q
    def rank(self,candidates,vectors,queries,k=30):
        v,q=self.validate(candidates,vectors,queries,k,self.mode)
        ids=self.ids(candidates)
        if len(set(ids))!=len(ids):raise ValueError('候选片段编号和内容不能重复')
        try:
            import psycopg
            from psycopg import sql
            from pgvector.psycopg import register_vector
        except ImportError:raise ValueError('未安装可选pgvector客户端，请安装requirements-pgvector-experiment.txt。') from None
        by_id=dict(zip(ids,candidates));papers=sorted({c.paper_id for c in candidates});dims=v.shape[1]
        start=time.perf_counter();inserted=0;fallbacks=0;plans=[]
        try:
            with psycopg.connect(self.dsn,connect_timeout=5,prepare_threshold=None) as conn:
                conn.execute("SET statement_timeout = '60s'")
                if not conn.execute("SELECT extversion FROM pg_extension WHERE extname='vector'").fetchone():
                    raise ValueError('当前数据库未启用vector扩展，请在专用数据库执行CREATE EXTENSION vector。')
                register_vector(conn)
                connect_ms=(time.perf_counter()-start)*1000;sync=time.perf_counter()
                table=sql.Identifier(self.table);index=sql.Identifier(self.table+'_hnsw')
                conn.execute('SELECT pg_advisory_xact_lock(%s)',(self.lock,))
                conn.execute(sql.SQL('CREATE TABLE IF NOT EXISTS {} (item_id text PRIMARY KEY, chunk_id text NOT NULL, paper_id text NOT NULL, embedding vector({}) NOT NULL)').format(table,sql.Literal(dims)))
                present={r[0] for r in conn.execute(sql.SQL('SELECT item_id FROM {} WHERE item_id=ANY(%s)').format(table),(ids,))}
                missing=[i for i,key in enumerate(ids) if key not in present]
                if missing:
                    with conn.cursor().copy(sql.SQL('COPY {} (item_id,chunk_id,paper_id,embedding) FROM STDIN (FORMAT BINARY)').format(table)) as copy:
                        copy.set_types(['text','text','text','vector'])
                        for i in missing:copy.write_row((ids[i],candidates[i].chunk_id,candidates[i].paper_id,v[i]))
                    inserted=len(missing)
                    conn.execute(sql.SQL('ANALYZE {}').format(table))
                if self.mode=='hnsw':
                    conn.execute(sql.SQL('CREATE INDEX IF NOT EXISTS {} ON {} USING hnsw ((embedding::halfvec({})) halfvec_cosine_ops) WITH (m=16, ef_construction=128)').format(index,table,sql.Literal(dims)))
                conn.commit() # Release write synchronization before read-only queries.
                index_ms=(time.perf_counter()-sync)*1000;query_start=time.perf_counter();rankings=[]
                exact=sql.SQL('SELECT item_id, embedding <=> %s AS distance FROM {} WHERE item_id=ANY(%s) AND paper_id=ANY(%s) ORDER BY distance,array_position(%s::text[],item_id) LIMIT %s').format(table)
                for query in q:
                    limit=min(k,len(ids));args=(query,ids,papers,ids,limit);statement=exact
                    if self.mode=='hnsw':
                        if self.force_ann_plan:
                            conn.execute('SET LOCAL enable_seqscan=off')
                            conn.execute('SET LOCAL enable_bitmapscan=off')
                            conn.execute('SET LOCAL enable_sort=off')
                            conn.execute('SET LOCAL jit=off')
                        conn.execute("SET LOCAL hnsw.ef_search=100")
                        conn.execute("SET LOCAL hnsw.iterative_scan='strict_order'")
                        conn.execute("SET LOCAL hnsw.max_scan_tuples=20000")
                        statement=sql.SQL('WITH pool AS MATERIALIZED (SELECT item_id,embedding FROM {} WHERE item_id=ANY(%s) AND paper_id=ANY(%s) ORDER BY embedding::halfvec({}) <=> %s::halfvec({}) LIMIT %s) SELECT item_id,embedding <=> %s AS distance FROM pool ORDER BY distance,array_position(%s::text[],item_id) LIMIT %s').format(table,sql.Literal(dims),sql.Literal(dims))
                        args=(ids,papers,query,min(len(ids),max(60,k*3)),query,ids,limit)
                    rows=conn.execute(statement,args).fetchall()
                    if len(rows)<limit:
                        # Filtered ANN must not silently return fewer eligible rows.
                        rows=conn.execute(exact,(query,ids,papers,ids,limit)).fetchall();fallbacks+=1
                    if len(rows)!=limit or any(key not in by_id or not np.isfinite(distance) for key,distance in rows):
                        raise ValueError('pgvector返回了不完整、范围外或无效结果')
                    rankings.append([{**asdict(by_id[key]),'vector_score':1-float(distance)} for key,distance in rows])
                    if self.explain:
                        plan=conn.execute(sql.SQL('EXPLAIN (FORMAT JSON) ')+statement,args).fetchone()[0]
                        def visit(node):
                            if isinstance(node,dict):
                                if node.get('Index Name'):plans.append(node['Index Name'])
                                for value in node.values():visit(value)
                            elif isinstance(node,list):
                                for value in node:visit(value)
                        visit(plan)
                query_ms=(time.perf_counter()-query_start)*1000
                return rankings,{'backend':'pgvector','search':self.mode,'connect_ms':round(connect_ms,3),'index_ms':round(index_ms,3),
                    'query_ms':round(query_ms,3),'total_ms':round((time.perf_counter()-start)*1000,3),'inserted':inserted,
                    'ann_shortfall_exact_fallbacks':fallbacks,'plan_indexes':sorted(set(plans)),'forced_ann_plan':self.force_ann_plan,
                    'precision':'float32; halfvec HNSW candidates then full vector rerank' if self.mode=='hnsw' else 'float32 exact cosine',
                    'scope_policy':'exact content IDs AND paper IDs; historical versions retained but excluded'}
        except psycopg.Error:
            raise ValueError('PostgreSQL连接或pgvector操作失败；请检查数据库是否运行、扩展、权限、向量维度和服务端日志。') from None
