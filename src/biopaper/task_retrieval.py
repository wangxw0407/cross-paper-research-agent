"""Explicit opt-in task-adaptive retrieval. The v55 workflow default is unchanged."""
import time
from biopaper.retrieval_experiments import MultiGranularityIndex,compact_evidence
from biopaper.retrieval_ranker import candidate_pool,rerank_pool,preserve_task_evidence

def task_profile(task):
    """Use only the planner task, never question IDs, answers, or reference pages."""
    return 'parent_child' if task in ('compare','report','gaps') else 'v55'

class TaskAdaptiveRetriever:
    def __init__(self,engine,gateway):
        self.engine,self.gateway=engine,gateway
        self.index=None

    def rank(self,question,queries,scope,task,baseline,top_k=5):
        """Rank caller-prepared legacy evidence; do not change its retrieval inputs.

        The experiment replays frozen legacy evidence. A live caller must prepare
        evidence using its current retrieval stage; reported frozen-set metrics
        are not a benchmark of that caller's complete live pipeline.
        """
        if not 1<=top_k<=8:raise ValueError('top_k must be in 1..8')
        if not scope:raise ValueError('An explicit nonempty literature scope is required')
        if any(e['paper_id'] not in scope for e in baseline):raise ValueError('Baseline evidence escaped scope')
        began=time.perf_counter();profile=task_profile(task)
        detail={'profile':profile,'experimental':True,'production_default_modified':False,
                'candidate_limit':30,'evaluated_top_k':5,'task':task,'baseline_source':'caller_prepared'}
        try:
            if profile=='parent_child':
                if self.index is None:self.index=MultiGranularityIndex(self.engine)
                pool=self.index.pool(queries,scope,self.gateway,'parent_child_raw',False,extra=baseline)
            else:
                pool=candidate_pool(self.engine,queries,scope,self.gateway,extra=baseline,limit=30)
            ranked=rerank_pool(self.gateway,question,pool)
            prefix=compact_evidence(preserve_task_evidence(self.engine,baseline,ranked,top_k),top_k=top_k)
            seen={e['chunk_id'] for e in prefix}
            # Keep all prior supplements after the measured top-k prefix.
            result=prefix+[e for e in baseline if e['chunk_id'] not in seen]
            detail.update(status='completed',candidates=len(pool),prefix_characters=sum(len(e['text']) for e in prefix))
        except (ValueError,RuntimeError) as error:
            result=baseline;detail.update(status='legacy_fallback',reason=str(error))
        if any(e['paper_id'] not in scope for e in result):raise ValueError('Retrieved evidence escaped scope')
        detail.update(elapsed_ms=round((time.perf_counter()-began)*1000))
        return result,detail
