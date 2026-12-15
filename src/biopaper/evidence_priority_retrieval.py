"""Reusable opt-in evidence-first retrieval; does not change the v55 default."""
import hashlib,time,json
from pathlib import Path
from biopaper.retrieval_precision import PrecisionIndex,rank_with,final_evidence
from biopaper.retrieval_ranker import candidate_pool,weighted_rrf
from biopaper.retrieval_gap import assess_gap

def corpus_identity(engine):
    digest=hashlib.sha256()
    for c in engine.chunks:digest.update((c.chunk_id+'\0'+c.paper_id+'\0'+str(c.page)+'\0'+c.text+'\n').encode())
    return digest.hexdigest()

def load_precision_profile(root):
    path=Path(root)/'retrieval_profile.json'
    if not path.exists():return None
    value=json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(value,dict) or type(value.get('enabled'))is not bool:raise ValueError('检索排序配置无效')
    if not value['enabled']:return None
    if value.get('profile') not in ('raw30','raw50','raw100') or value.get('ranker')!='llm' or type(value.get('feedback',False))is not bool:
        raise ValueError('当前在线配置只支持已验证的原文证据排序')
    return value

class EvidencePriorityRetriever:
    def __init__(self,engine,gateway,profile='raw30',ranker='llm',context_bundle=None,rerank_transport=None,feedback=False):
        if profile not in ('raw30','raw50','raw100','context30','context50','context100','context_window50'):
            raise ValueError('Unknown tested retrieval representation')
        if ranker not in ('llm','glm','qwen'):raise ValueError('Unknown ranker')
        if profile.startswith('context'):
            if not context_bundle or context_bundle.get('corpus_identity')!=corpus_identity(engine):raise ValueError('Context index is absent or belongs to a different source version')
        if ranker=='qwen' and rerank_transport is None:raise ValueError('Qwen requires its own explicitly configured reranking transport')
        self.engine,self.gateway,self.profile,self.ranker=engine,gateway,profile,ranker
        self.transport=rerank_transport;self.index=PrecisionIndex(engine,context_bundle['contexts'] if context_bundle else None)
        self.feedback=bool(feedback)

    def rank(self,question,queries,scope,baseline):
        if not scope:raise ValueError('An explicit nonempty literature scope is required')
        if any(e['paper_id'] not in scope for e in baseline):raise ValueError('Baseline source escaped scope')
        began=time.perf_counter();limit=100 if self.profile.endswith('100') else 50 if self.profile.endswith('50') else 30
        detail={'profile':self.profile,'ranker':self.ranker,'candidate_limit':limit,'final_top_k':5,'final_character_budget':10000,
            'opt_in':True,'default_workflow_modified':False}
        try:
            if self.profile=='raw30':pool=candidate_pool(self.engine,queries,scope,self.gateway,extra=baseline,limit=30)
            else:pool=self.index.pool(queries,scope,self.gateway,limit,self.profile.startswith('context'),baseline)
            if 'window' in self.profile:pool=[self.index.evidence_window(e,queries) for e in pool]
            ranking=rank_with(self.gateway,self.transport,question,pool,self.ranker)
            prefix=final_evidence(self.engine,baseline,ranking)
            if self.feedback:
                try:
                    decision=assess_gap(self.gateway,question,prefix)
                    if decision['missing_queries'] and any(not r['covered'] for r in decision['requirements']):
                        extra=self.index.pool(decision['missing_queries'],scope,self.gateway,limit,self.profile.startswith('context'),baseline)
                        combined=weighted_rrf([pool,extra],[1.,1.])[:limit]
                        if 'window' in self.profile:combined=[self.index.evidence_window(e,queries+decision['missing_queries']) for e in combined]
                        prefix=final_evidence(self.engine,baseline,rank_with(self.gateway,self.transport,question,combined,self.ranker))
                        detail.update(feedback_status='completed',extra_retrieval_rounds=1)
                    else:detail.update(feedback_status='no_gap',extra_retrieval_rounds=0)
                except (ValueError,RuntimeError) as error:
                    detail.update(feedback_status='original_ranked_evidence_retained',feedback_error=str(error),extra_retrieval_rounds=0)
            seen={e['chunk_id'] for e in prefix}
            result=prefix+[e for e in baseline if e['chunk_id'] not in seen]
            if any(e['paper_id'] not in scope for e in result):raise ValueError('Ranked source escaped scope')
            detail.update(status='completed',candidates=len(pool),prefix_characters=sum(len(e['text']) for e in prefix),
                candidate_trace=[{'chunk_id':e['chunk_id'],'paper_id':e['paper_id'],'page':e['page'],'rank':i+1,
                                  'score':e.get('rerank_score'),'score_semantics':e.get('score_semantics','provider relevance')} for i,e in enumerate(ranking)])
        except (ValueError,RuntimeError) as error:
            result=baseline;detail.update(status='legacy_fallback',reason=str(error))
        detail['elapsed_ms']=round((time.perf_counter()-began)*1000)
        return result,detail

    def retrieve(self,question,queries,scope):
        from biopaper.workspace_engine import retrieve
        baseline,_=retrieve(self.engine,queries,scope,self.gateway,mode='hybrid',rerank=False,top_k=5,question=question)
        return self.rank(question,queries,scope,baseline)
