"""Mechanical witnesses supplement semantic review; they do not prove correctness."""
import re
import unicodedata


def normalize_quote(text):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', text).replace('\u00ad', ''))


def pdf_quote_witness(quote,source):
    """Resolve a PDF word-wrap quote to an actual contiguous original span.

    Only alphabetic hyphen+whitespace wrapping is ignored, alongside existing
    Unicode/whitespace normalization. Numbers, ranges and ordinary hyphens stay.
    """
    def mapped(text):
        chars=[];positions=[]
        for i,char in enumerate(text):
            for normalized in unicodedata.normalize('NFKC',char).replace('\u00ad',''):
                chars.append(normalized);positions.append(i)
        text=''.join(chars);wrapped={m.start()+1 for m in re.finditer(r'[A-Za-z][-‐‑]\s+[a-z]',text)}
        kept=[i for i,c in enumerate(chars) if not c.isspace() and i not in wrapped]
        return ''.join(chars[i] for i in kept),[positions[i] for i in kept]
    needle,_=mapped(quote);haystack,positions=mapped(source)
    if not needle:return None
    start=haystack.find(needle)
    if start<0:return None
    return source[positions[start]:positions[start+len(needle)-1]+1]


def source_spans(evidence, size=420):
    """Program-owned verbatim spans. Models select IDs instead of copying source."""
    text, start, spans = evidence['text'], 0, []
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            boundaries = [m.end() for m in re.finditer(r'[.!?。]\s+|\n',text[start:end]) if m.end() >= size//2]
            if boundaries: end = start + boundaries[-1]
            else:
                space = text.rfind(' ',start+size//2,end)
                if space>start: end=space+1
        spans.append({'span_id':evidence['chunk_id']+'::s'+str(len(spans)), 'evidence_id':evidence['chunk_id'], 'text':text[start:end]})
        start=end
    return spans


def named_source_conflict(claim, evidence, paper_names=None):
    aliases={}
    names=paper_names if paper_names is not None else {e.get('paper_id'):e.get('document_names',[]) for e in evidence}
    for paper,labels in names.items():
        for name in labels:
            if len(name)<3: continue
            pattern=re.escape(name)
            if name[0].isascii() and name[0].isalnum(): pattern=r'(?<![A-Za-z0-9_])'+pattern
            if name[-1].isascii() and name[-1].isalnum(): pattern+=r'(?![A-Za-z0-9_])'
            if re.search(pattern,claim['text'],re.I): aliases.setdefault(name.casefold(),set()).add(paper)
    cited={e.get('paper_id') for e in evidence if e['chunk_id'] in claim['citations']}
    return any(not papers & cited for papers in aliases.values())


def synchrony_conflict(text, sources):
    if re.search(r'(?:不能|不足以|不应|无法|不代表|未必).{0,24}(?:同步|同时|先后)',text):return False
    if not re.search(r'同步启动|同步发生|同时启动|精确同步|而非先后|严格时序|同时进行|同步进行|并行开展|同时用|simultaneous|concurrent',text,re.I): return False
    if not re.search(r'聚集|组装|aggregat',text,re.I): return False
    return not any(re.search(r'[^.!?\n]*(?:simultaneous\w*|concurrent\w*|at the same time)[^.!?\n]*',s,re.I)
                   and any(re.search(r'aggregat',m.group(),re.I) for m in re.finditer(r'[^.!?\n]*(?:simultaneous\w*|concurrent\w*|at the same time)[^.!?\n]*',s,re.I)) for s in sources)


def necessity_conflict(text,sources):
    """A stage diagram does not establish that an operation is a prerequisite."""
    if re.search(r'(?:不能|不足以|不应|无法|不代表).{0,24}(?:必须|必要|只有)',text):return False
    if not re.search(r'聚集|组装|aggregat',text,re.I):return False
    if not re.search(r'必须|必要条件|只有.{0,30}才|不可缺少|prerequisite|necessary|must\b',text,re.I):return False
    return not any(re.search(r'aggregat[^.!?\n]*(?:necessary|required|essential|prerequisite|must)|(?:necessary|required|essential|prerequisite|must)[^.!?\n]*aggregat',s,re.I) for s in sources)


def ordering_conflict(text,sources):
    """Joint stage labels do not prove an order between aggregation and induction."""
    if re.search(r'(?:不能|不足以|不应|无法|不代表).{0,30}(?:先|之前|之后|顺序|先后)',text):return False
    aggregation=r'(?:聚集|组装|aggregat\w*)'
    intervention=r'(?:Dox\w*|doxycycline|转录因子.{0,10}(?:诱导|启动|激活)|TF.{0,15}(?:induction|activation)|transcription factors?.{0,25}(?:induction|activation)|induction of (?:the )?transcription factors?)'
    def directions(value):
        forward=[aggregation+r'[^。;；.!?\n]{0,80}(?:先于|早于|before|prior to|followed by|then)[^。;；.!?\n]{0,60}'+intervention,
                 aggregation+r'[^。;；.!?\n]{0,60}'+intervention+r'[^。;；.!?\n]{0,10}(?:之前|以前)',
                 r'先[^。;；.!?\n]{0,40}'+aggregation+r'[^。;；.!?\n]{0,40}(?:随后|然后|再|之后)[^。;；.!?\n]{0,40}'+intervention,
                 r'(?:after|following)[^。;；.!?\n]{0,40}'+aggregation+r'[^。;；.!?\n]{0,60}'+intervention,
                 intervention+r'[^。;；.!?\n]{0,40}(?:after|following)[^。;；.!?\n]{0,40}'+aggregation]
        reverse=[intervention+r'[^。;；.!?\n]{0,80}(?:先于|早于|before|prior to|preceded|followed by|then)[^。;；.!?\n]{0,60}'+aggregation,
                 intervention+r'[^。;；.!?\n]{0,60}'+aggregation+r'[^。;；.!?\n]{0,10}(?:之前|以前)',
                 r'先[^。;；.!?\n]{0,40}'+intervention+r'[^。;；.!?\n]{0,40}(?:随后|然后|再|之后)[^。;；.!?\n]{0,40}'+aggregation,
                 r'(?:after|following)[^。;；.!?\n]{0,40}'+intervention+r'[^。;；.!?\n]{0,60}'+aggregation,
                 aggregation+r'[^。;；.!?\n]{0,40}(?:after|following)[^。;；.!?\n]{0,40}'+intervention]
        return {name for name,patterns in [('aggregation_first',forward),('induction_first',reverse)] if any(re.search(pattern,value,re.I) for pattern in patterns)}
    stated=directions(text)
    if not stated:return False
    supported=set().union(*(directions(s) for s in sources))
    return not stated<=supported


def marker_groups(text):
    """Parse explicit adjacent marker signs; unfamiliar prose remains a semantic check."""
    text=unicodedata.normalize('NFKC',text).replace('−','-')
    text=re.sub(r'(?<=[A-Za-z])-\s+(?=\d)','-',text)
    hits=list(re.finditer(r'(?<![A-Za-z0-9])([A-Za-z][A-Za-z0-9]*(?:-\d+)?)\s*(单阳性|阳性|阴性|[+-])(?=\s|[A-Z]|[^A-Za-z0-9]|$)',text))
    groups=[];current={};previous=None
    for hit in hits:
        bridge=text[previous.end():hit.start()] if previous else ''
        if previous and (len(bridge)>18 or re.search(r'[。;；\n]|\b(?:while|whereas|with)\b',bridge,re.I)):
            if len(current)>1:groups.append(current)
            current={}
        name=re.sub(r'[-\s]','',hit.group(1)).casefold()
        if name in current:
            # A repeated marker starts another population; do not overwrite signs
            # across lists such as A+B+ cells and A+B- cells.
            if len(current)>1:groups.append(current)
            current={}
        current[name]='-' if hit.group(2) in ('-','阴性') else '+'
        previous=hit
    if len(current)>1:groups.append(current)
    return groups


def marker_conflicts(text,sources):
    """Reject explicit sign combinations contradicted by cited combinations."""
    expected=[g for source in sources for g in marker_groups(source)]
    for stated in marker_groups(text):
        alternatives=[g for g in expected if set(stated)<=set(g)]
        if alternatives and not any(all(g[k]==v for k,v in stated.items()) for g in alternatives):return True
    for hit in re.finditer(r'([A-Za-z][A-Za-z0-9-]+)\s*单阳性|单阳性\s*([A-Za-z][A-Za-z0-9-]+)\+',text):
        name=re.sub('-','',hit.group(1) or hit.group(2)).casefold()
        alternatives=[g for g in expected if g.get(name)=='+']
        if alternatives and all(sum(v=='+' for v in g.values())>1 for g in alternatives):return True
    return False


def proposal_result_conflict(text):
    for hit in re.finditer(r'(?:已经|已)(?:获验证|验证|证实|证明|实现)|结果表明|(?:本文|论文|研究)证明',text):
        prefix=text[max(0,hit.start()-18):hit.start()]
        if not re.search(r'尚未|并未|不能|不应|不代表|未曾|如果|假如|若|假设',prefix):return True
    return False


def measured_quantities(text):
    text=unicodedata.normalize('NFKC',text).replace('μ','u').replace('µ','u').replace('−','-')
    # Figure 4h / 图4h is a panel identifier, not a duration of four hours.
    # Leave unlabelled "4h" intact: that can be a real measured duration.
    text=re.sub(r'(?:(?<![A-Za-z0-9_])Fig(?:ure)?s?\.?|图)\s*S?\d+[A-Za-z]?(?:\s*[,–-]\s*[A-Za-z])?', '', text, flags=re.I)
    text=re.sub(r'(?<![A-Za-z0-9_])\d+D(?![A-Za-z0-9_])','',text)  # 2D/3D are culture geometry, not days.
    text=re.sub(r'kilodaltons?(?:\s*\(kDa\))?','kDa',text,flags=re.I)
    text=re.sub(r'\b(additional|consecutive|extra|more)\s+(?=days?\b|hours?\b|weeks?\b)','',text,flags=re.I)
    numbers={'one':1,'two':2,'three':3,'four':4,'five':5,'six':6,'seven':7,'eight':8,'nine':9,'ten':10}
    text=re.sub(r'\b('+'|'.join(numbers)+r')\b(?=\s+(?:days?|hours?|weeks?)\b)',lambda m:str(numbers[m.group().lower()]),text,flags=re.I)
    values=set()
    concentrations=r'(?<![\d.])(\d+(?:\.\d+)?)\s*(ng|ug|mg|g)\s*(?:(?:/|per)\s*(ml|l)(?![A-Za-z0-9_])|(ml|l)\s*\^?\s*-1)'
    for m in re.finditer(concentrations,text,re.I):
        mass={'ng':0.001,'ug':1.,'mg':1000.,'g':1000000.}[m.group(2).lower()]
        volume=1. if (m.group(3) or m.group(4)).lower()=='ml' else 1000.
        values.add(('ug_per_ml',round(float(m.group(1))*mass/volume,9)))
    units={'天':24,'日':24,'day':24,'days':24,'d':24,'h':1,'小时':1,'hour':1,'hours':1,'周':168,'week':168,'weeks':168}
    pattern=r'(?<![\d.])(\d+(?:\.\d+)?)(?:\s*[–—~至到-]\s*(\d+(?:\.\d+)?))?\s*[-‐‑]?\s*(天|日|days?(?![A-Za-z0-9_])|d(?![A-Za-z0-9_])|h(?![A-Za-z0-9_])|小时|hours?(?![A-Za-z0-9_])|周|weeks?(?![A-Za-z0-9_])|um(?![A-Za-z0-9_])|kDa(?![A-Za-z0-9_])|%)'
    for m in re.finditer(pattern,text,re.I):
        unit=m.group(3).lower(); kind='hours' if unit in units else unit
        for number in (m.group(1),m.group(2)):
            if number: values.add((kind,round(float(number)*units.get(unit,1),6)))
    for m in re.finditer(r'(?<![A-Za-z0-9_])(?:day|D)\s*(\d+(?:\.\d+)?)(?![A-Za-z0-9_])',text,re.I): values.add(('hours',float(m.group(1))*24))
    return values


def quantity_conflicts(claim,sources,*,inference=False):
    if inference:
        # A negated extrapolation is not a reported measurement. Only exclude the
        # proposition governed by an explicit epistemic negation; affirmative
        # clauses and quantities before that negation remain checked. The source
        # verifier still has to validate the inference itself.
        parts=re.split(r'[。；;！？\n，,]|但是|然而|但|实际上',claim)
        checked=[]
        for part in parts:
            negation=re.search(r'(?:不能|无法|不足以|不应|不可以).{0,12}(?:证明|认定|推出|推断|保证|确定|断言)|不(?:代表|意味着|等于|足以证明)|cannot\s+(?:prove|infer|guarantee|establish|conclude)',part,re.I)
            checked.append(part[:negation.start()] if negation else part)
        claim='；'.join(checked)
    stated=measured_quantities(claim)
    supported=set().union(*(measured_quantities(s) for s in sources))
    return bool(stated-supported)


def allocation_conflicts(claim,sources):
    """Multiwell vessel specifications do not establish per-well allocations."""
    targets=[(r'每孔|单孔|单个\s*\d+\s*孔|per[- ]well|each well',r'per[- ]well|each well|每孔|单孔'),
             (r'每(?:个|颗)(?:类器官|VO)|per organoid|each organoid',r'per organoid|each organoid|per VO|each VO|每(?:个|颗)类器官')]
    for stated,support in targets:
        if any(re.search(support,s,re.I) for s in sources):continue
        for match in re.finditer(stated,claim,re.I):
            prefix=re.split(r'[。；;，,]',claim[:match.start()])[-1][-50:]
            if re.search(r'(?:不能|无法|不可|不应|不足以).{0,16}(?:推算|确定|推断|计算)|不是|并非|不代表|cannot.{0,15}(?:infer|derive|determine)|not\s*$',prefix,re.I):continue
            return True
    return False


def tracer_pairs(text):
    """Recognize explicit nearby mass/fluorophore pairs, ignoring unfamiliar syntax."""
    text = unicodedata.normalize('NFKC', text)
    masses = list(re.finditer(r'(?<![\d.])(\d+(?:\.\d+)?)\s*(kDa|kilodalton(?:\s*\(kDa\))?|Da)\b', text, re.I))
    labels = list(re.finditer(r'\b(?:FITC|Cy[357]|TRITC|Cyanine\s*[357])\b', text, re.I))
    result = {}
    for mass in masses:
        nearby = []
        for label in labels:
            left, right = sorted((mass.start(), label.start()))
            between = text[left:right]
            if right - left > 100 or re.search(r'[。;；\n]', between): continue
            if any(left < other.start() < right for other in masses if other is not mass): continue
            bridge = text[mass.end():label.start()] if label.start() >= mass.end() else None
            direct_after = bridge is not None and re.fullmatch(r'[\s(),\-–—]*(?:(?:dextran|conjugated|with|of|fluorescein|isothiocyanate|labelled|labeled|fluorescence)[\s(),\-–—]*)*', bridge, re.I)
            nearby.append((0 if direct_after else 1, max(label.start()-mass.end(), mass.start()-label.end(), 0), label))
        if not nearby: continue
        label = min(nearby, key=lambda p:(p[0],p[1]))[2].group().upper().replace('CYANINE', 'CY').replace(' ', '')
        unit = 'kDa' if mass.group(2).lower().startswith(('kda','kilodalton')) else 'Da'
        result.setdefault((float(mass.group(1)),unit),set()).add(label)
    return result


def tracer_conflicts(claim, sources):
    expected = {}
    for source in sources:
        for mass, labels in tracer_pairs(source).items(): expected.setdefault(mass,set()).update(labels)
    return any(mass in expected and not labels <= expected[mass] for mass,labels in tracer_pairs(claim).items())
