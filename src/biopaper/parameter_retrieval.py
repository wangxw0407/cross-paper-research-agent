"""Bounded, query-triggered retrieval of quantitative experimental input methods."""
import re
from biopaper.evidence_search import BM25, expand_evidence


def interpretation_evidence(engine, queries, scope, question='', per_paper=2):
    """Supplement author qualifications for questions about interpretation.

    Search only the allowed papers, using the user's queries rather than answer
    labels. A results-heavy rank can otherwise omit a short caution paragraph on
    the very same page. Keep additions bounded and independently citable.
    """
    if not re.search(r'局限|限制|解释|能否|能不能|是否|证明|limit|caveat|interpret|prove',question,re.I):
        return []
    caution=r'\b(?:unfortunately|cautiously|limitations?|immature|caveats?)\b|\b(?:may|might|does|do|did|cannot|can not)\s+not\b|\bnot\s+(?:necessarily|reflect|prove|establish)\b'
    candidates=[c for c in engine.chunks if (scope is None or c.paper_id in scope)
                and re.search(caution,c.text,re.I) and c.section!='references']
    if not candidates:return []
    index=BM25(candidates);query=' '.join(queries)
    chosen=[]
    for paper in sorted({c.paper_id for c in candidates}):
        ranked=index.search(query,per_paper,[paper])
        chosen.extend(item for item in ranked if item.get('score',0)>0)
    return expand_evidence(engine,chosen)


def input_parameter_evidence(engine,queries,scope,question='',limit=2):
    intent=' '.join([question]+list(queries))
    if not re.search(r'细胞.{0,10}(?:输入|数量|配比|比例)|(?:起始|输入).{0,8}细胞|cell.{0,15}(?:input|number|ratio|count)|(?:mixing|seeding).{0,8}(?:ratio|density)',intent,re.I):
        return []
    amount=r'\b\d+(?:[.,]\d+)?\s*(?:million|thousand|cells\b|[×x]\s*10)|\b\d+(?:\.\d+)?[eE]\+?\d+'
    ratio=r'\b\d+(?:\.\d+)?\s*[:∶]\s*\d+(?:\.\d+)?\b'
    candidates=[]
    for c in engine.chunks:
        if scope is not None and c.paper_id not in scope:continue
        if not re.search('method',c.section,re.I):continue
        # A methods heading/TOC or a bibliography mention is not a procedure.
        if not re.search(r'\b(?:mixed|combined|seeded|plated|resuspended)\b',c.text,re.I):continue
        quantities=list(re.finditer(amount+'|'+ratio,c.text,re.I))
        if not any(re.search(r'\b(?:mixed|combined|seeded|plated|resuspended)\b',c.text[max(0,m.start()-160):m.end()+160],re.I) for m in quantities):continue
        candidates.append(c)
    if not candidates:return []
    index=BM25(candidates)
    query=' '.join(queries)+' cell number cells mixed combined seeded input ratio'
    ranked=index.search(query,50,scope)
    # Prefer absolute input counts used in a mixing operation over ratio-only summaries.
    def local_mixing(text):
        return any(re.search(r'\b(?:mixed|combined)\b',text[max(0,m.start()-160):m.end()+160],re.I) for m in re.finditer(amount,text,re.I))
    ranked.sort(key=lambda c:(not local_mixing(c['text']),-c['score']))
    chosen=[];papers=set()
    for item in ranked:
        if item['paper_id'] in papers:continue
        papers.add(item['paper_id']);chosen.append(item)
        if len(chosen)>=limit:break
    result=expand_evidence(engine,chosen)
    for item in result:item['retrieval_reason']='quantitative_cell_input_methods'
    return result


def comparison_parameter_evidence(engine,queries,scope,question='',limit=2):
    """Retain scoped quantitative paragraphs naming both user-specified groups."""
    if not re.search(r'比例|占比|百分比|效率|percent|fraction|yield|efficiency',question,re.I):return []
    pairs=re.findall(r'([A-Za-z][A-Za-z0-9_.-]{1,30})\s*(?:与|和|versus|vs\.?|and)\s*([A-Za-z][A-Za-z0-9_.-]{1,30})',question,re.I)
    if not pairs:return []
    candidates=[]
    for c in engine.chunks:
        if scope is not None and c.paper_id not in scope:continue
        if not re.search(r'\d+(?:\.\d+)?\s*%',c.text):continue
        if any(all(re.search(r'(?<![A-Za-z0-9])'+re.escape(label)+r'(?![A-Za-z0-9])',c.text,re.I) for label in pair) for pair in pairs):candidates.append(c)
    if not candidates:return []
    ranked=BM25(candidates).search(question+' '+' '.join(queries),50,scope)
    ranked.sort(key=lambda c:(not bool(re.search(r'\b(?:both|each)\b[^.!?\n]{0,100}\d+(?:\.\d+)?\s*%',c['text'],re.I)),-c['score']))
    result=expand_evidence(engine,ranked[:limit])
    for item in result:item['retrieval_reason']='paired_group_quantitative_comparison'
    return result


def temporal_definition_evidence(engine,queries,scope,question='',limit=2):
    """Prefer explicit intervention/withdrawal definitions, without preset values."""
    if not re.search(r'诱导|撤药|采样|时程|时间窗|induction|withdraw|sampling|duration',question,re.I):return []
    labels=re.findall(r'(?<![A-Za-z0-9_])[A-Za-z][A-Za-z0-9_.-]*\d[A-Za-z0-9_.-]*(?![A-Za-z0-9_])',question)
    if not labels:return []
    candidates=[]
    duration=r'\b\d+(?:\.\d+)?\s*(?:days?|hours?|weeks?|minutes?)\b'
    for c in engine.chunks:
        if scope is not None and c.paper_id not in scope:continue
        if not any(re.search(r'(?<![A-Za-z0-9])'+re.escape(label)+r'(?![A-Za-z0-9])',c.text,re.I) for label in labels):continue
        if not re.search(duration,c.text,re.I):continue
        if not re.search(r'without|withdraw|remov|respectively|additional|exposure|induc',c.text,re.I):continue
        candidates.append(c)
    if not candidates:return []
    ranked=BM25(candidates).search(question+' '+' '.join(queries),50,scope)
    def features(item):
        text=item['text']
        return (bool(re.search(r'respectively',text,re.I)) and bool(re.search(r'without|withdraw|remov',text,re.I)),
                min(4,len(re.findall(duration,text,re.I))),item['score'])
    ranked.sort(key=features,reverse=True)
    result=expand_evidence(engine,ranked[:limit])
    for item in result:item['retrieval_reason']='intervention_withdrawal_time_definition'
    return result
