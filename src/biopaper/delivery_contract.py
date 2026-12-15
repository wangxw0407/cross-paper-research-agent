"""User-anchored paper coverage and explicit judgment contracts."""
import re

def judgment_requested(question):
    return bool(re.search(r'能(?:否|不能)?(?:直接)?(?:保证|证明|证实|推广|适用)|是否.{0,14}(?:证明|证实|适用|成立|推广)|是不是.{0,14}(?:证明|证实)|(?:证明|证实)我的|唯一(?:最佳|最优)|相当于.{0,60}多少|换算.{0,40}(?:多少|确定|数)|请给.{0,10}确定数',question))

def build_contract(plan,question,selected,titles,compound=None):
    rows=[dict(r) for r in compound or []]
    all_papers=len(selected)>1 and bool(re.search(r'分别|逐篇|每篇|各篇|三篇.{0,12}(?:支持|证据|比较)|(?:这|所选|上述|各)\s*[两二三四五六\d]*篇.{0,12}(?:分别|各自)',question))
    anchor=question[-500:]
    if all_papers:
        # A broad original row plus one per paper; at most 12 papers are analysed.
        if not rows:rows=[{'id':'R1','request_quote':anchor,'requirement':'完整回答原问题要求的内容与证据边界'}]
        for paper in sorted(selected,key=lambda p:(0,int(p)) if p.isdigit() else (1,p)):
            rows.append({'id':'R'+str(len(rows)+1),'request_quote':anchor,
                'requirement':('分别整理文献'+paper+'（'+str(titles.get(paper,paper))[:55]+'）对本问题的支持内容与所问边界')[:180],
                'paper_id':paper,'delivery_kind':'paper_coverage'})
    if judgment_requested(question):
        rows.append({'id':'R'+str(len(rows)+1),'request_quote':anchor,
                     'requirement':'明确回答所问推论是否成立或证据是否足够，给出依据与适用边界；仅复述前提不算完成',
                     'delivery_kind':'judgment'})
    if len(rows)>24:raise ValueError('本轮独立交付要求过多，请缩小范围')
    return rows or None

def enforce_coverage(value,contract,answer,evidence):
    """Only lowers statuses; never manufactures an answer or factual support."""
    definitions={r['id']:r for r in contract or []}
    sources={e['chunk_id']:e for e in evidence or []}
    for row in value['requirements']:
        definition=definitions.get(row['id'],{})
        for key in ('paper_id','delivery_kind'):
            if key in definition:row[key]=definition[key]
        if definition.get('paper_id') and row['status'] in ('covered','bounded'):
            cited={sources[k]['paper_id'] for i in row['claim_indices'] for k in answer['claims'][i]['citations'] if k in sources}
            if definition['paper_id'] not in cited:
                row.update(status='missing',claim_indices=[],gap='本篇未提供可核查结论，其他文献的回答不能替代。',program_guard='per_paper_source_required')

JUDGMENT_INSTRUCTION='''当问题要求判断A是否证明、保证或可推广到B，须额外提供kind=inference的结论，并提供judgment对象：
{"conclusion":"supported|not_established|unknown","evidence_id":"本条所引证据编号","source_quote":"原样摘录8至400字的原文事实前提","scope":"从用户问题中逐字摘录所问对象或命题"}。
not_established表示所引前提不足以建立该推论，不表示已证明该推论为假；unknown用于当前条件不足以作判断。
程序会展示判定、原文前提和所问范围。source_quote逐字出自本条引用的证据，scope逐字出自原始用户问题；不得加入一般常识或“整篇文献没有研究”一类全文缺失断言。
不要给用户未提供的样本、图像或产品下确定结论。'''

def normalize_judgment(claim,evidence=None,question=None):
    value=claim.get('judgment')
    if not value:return
    if claim.get('kind')!='inference' or not isinstance(value,dict):raise ValueError('判断必须是有依据的有限推论')
    labels={'supported':'所引证据支持该推论','not_established':'仅凭所引证据不足以建立该推论','unknown':'当前条件不足，无法确定该推论'}
    if value.get('conclusion') not in labels or not isinstance(value.get('scope'),str) or not 2<=len(value['scope'])<=350:
        raise ValueError('判断须包含有效结论、依据与适用边界')
    from biopaper.citation_checks import pdf_quote_witness
    sources={e['chunk_id']:e for e in evidence or []};key=value.get('evidence_id');quote=value.get('source_quote')
    witness=pdf_quote_witness(quote,sources[key]['text']) if key in claim.get('citations',[]) and key in sources and isinstance(quote,str) and 8<=len(quote)<=1200 else None
    if witness is None:
        raise ValueError('判断依据必须是本条所引证据中的真实原话，不能用全文缺失断言或常识替代')
    if question is not None and value['scope'] not in question:raise ValueError('判断范围必须逐字摘自用户问题，不可添加论文事实')
    quote=witness;value['source_quote']=witness;value['rationale']=witness
    claim['text']='有限推论：'+labels[value['conclusion']]+'。原文前提：“'+quote+'”；针对所问：“'+value['scope']+'”。'
