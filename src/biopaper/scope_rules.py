"""Deterministic document allowlists, including lists, ordinals, and exclusions."""
import re

NUMBER = r'(?:\d+|[一二三四五六七八九十]+)'
JOIN = r'(?:、|，|,|/|和|与|及|and|&)'
LABEL = r'(?:文献\s*(?:ID\s*)?|papers?\s*(?:ID\s*)?)'
IDS = LABEL + NUMBER + r'(?:\s*' + JOIN + r'\s*(?:' + LABEL + r')?' + NUMBER + r')*'
ORDINAL = r'第\s*' + NUMBER + r'(?:\s*' + JOIN + r'\s*(?:第\s*)?' + NUMBER + r')*\s*篇'
REFERENCE = r'(?:' + IDS + '|' + ORDINAL + ')'
EXCLUDE = r'(?:排除|不包括|不包含|(?:不要|别|不)看|excluding|exclude|except)\s*' + REFERENCE + r'(?:\s*' + JOIN + r'\s*' + REFERENCE + r')*'
CN = {'一': 1, '二': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9, '十': 10, '十一': 11, '十二': 12}


def paper_order(values):
    return sorted(values, key=lambda x: (0, int(x)) if x.isdigit() else (1, x))


def uses_context_reference(question):
    return bool(re.search(r'这篇|该篇|另一篇|(?:这|那)?两篇|二者|两者|this paper|the other paper|both papers|these two papers',question,re.I))


def title_mentions(text, paper_names):
    """Keep maximal title spans while preserving independent mentions."""
    name_matches = {}
    for paper, names in (paper_names or {}).items():
        for name in names:
            if not isinstance(name, str) or len(name.strip()) < 3:
                continue
            pattern = re.escape(name.strip())
            if name[0].isascii() and name[0].isalnum(): pattern = r'(?<![A-Za-z0-9_])' + pattern
            if name[-1].isascii() and name[-1].isalnum(): pattern += r'(?![A-Za-z0-9_])'
            for match in re.finditer(pattern, text, re.I):
                name_matches.setdefault(match.span(), set()).add(paper)
    # Resolve nested titles per occurrence. A separate mention of the
    # shorter title still participates in the same scope checks.
    longest = {}
    right = -1
    for start, end in sorted(name_matches, key=lambda span: (span[0], -span[1])):
        if end <= right:
            continue
        right = end
        ids = name_matches[start, end]
        longest[start, end] = ids
    return longest


def mask_other_titles(text, paper_names, current):
    spans = title_mentions(text, paper_names)
    chars = list(text)
    for (start, end), papers in spans.items():
        if current not in papers:
            chars[start:end] = ' ' * (end - start)
    return ''.join(chars)


def resolve_turn_scope(question, base, focus, model_ids=None, paper_names=None):
    order = paper_order(base)
    # The only selected document is an unambiguous referent even on turn one.
    # A model's guessed subset must not resolve ambiguity in a multi-paper scope.
    single_reference = focus if focus and len(focus) == 1 else (order if not focus and len(order) == 1 else None)

    def references(text):
        found = set()
        for match in re.finditer(REFERENCE, text, re.I):
            group = match.group()
            ordinal = group.startswith('第')
            clean = re.sub(LABEL, '', group, flags=re.I)
            numbers = re.findall(NUMBER, clean)
            for value in numbers:
                number = int(value) if value.isdigit() else CN.get(value, 0)
                if ordinal:
                    if not 1 <= number <= len(order):
                        raise ValueError('文献序号不在当前会话范围内')
                    found.add(order[number - 1])
                else:
                    found.add(str(number))
        if not found <= set(base):
            raise ValueError('不能查询当前会话范围外的文献，请新建会话选择范围')
        return found

    # Remove complete exclusion clauses before collecting positive references.
    exclusions = set()
    def remove(match):
        exclusions.update(references(match.group()))
        return ' '
    positive_text = re.sub(EXCLUDE, remove, question, flags=re.I)
    if re.search(r'排除全部|不包括所有文献|exclude all papers', positive_text, re.I):
        raise ValueError('排除后没有可查询文献，请重新指定范围。')
    if re.search(r'(?:不要|别|不)看(?:这|该)篇|exclude this paper', positive_text, re.I):
        if not single_reference:
            raise ValueError('“这篇”指代不明确，请指定文献编号')
        exclusions.update(single_reference)
        positive_text = re.sub(r'(?:不要|别|不)看(?:这|该)篇|exclude this paper', ' ', positive_text, flags=re.I)
    # "除文献2之外" is different from "除了文献2，还看文献1" (addition).
    positive_text = re.sub(r'除(?:了)?\s*' + REFERENCE + r'\s*(?:以外|之外|外)', remove, positive_text, flags=re.I)
    # Names come from bibliographic metadata, never from a model's guess.
    named = set()
    name_matches = title_mentions(positive_text, paper_names)
    for (start, end), ids in name_matches.items():
        if re.search(r'(?:排除|不要看|不看|别看|exclude)\s*$', positive_text[:start], re.I):
            exclusions.update(ids)
        else:
            named.update(ids)
    if any(len(ids) > 1 for ids in name_matches.values()):
        raise ValueError('文献别称对应多篇论文，请指定文献编号或完整标题')
    if not (named | exclusions) <= set(base):
        raise ValueError('不能查询当前会话范围外的文献，请新建会话选择范围')
    included = references(positive_text) | named
    if len(included) == 1 and re.search(r'不只|不仅|not only', positive_text, re.I) and not re.search(r'全部|all papers', positive_text, re.I):
        raise ValueError('请明确还要包含哪些文献，避免把“不只看”误解为“只看”。')
    all_requested = bool(re.search(r'全部|所有文献|所有论文|all papers', positive_text, re.I))
    pair_requested=bool(re.search(r'(?:这|那)?两篇|二者|两者|both papers|these two papers',positive_text,re.I))
    pair=set(focus) if focus and len(focus)==2 else (set(order) if len(order)==2 else None)
    reference_spans=[m.span() for m in re.finditer(REFERENCE,positive_text,re.I)]+list(name_matches)
    only_explicit=any(re.search(r'(?:只|仅)(?:允许)?(?:用|看|根据|分析|解释|讨论|查询|阅读)?\s*$',positive_text[:start],re.I) for start,end in reference_spans)
    if re.search(r'(?:不|不要|别)(?:看)?\s*(?:全部|所有)', positive_text):
        all_requested = False
        if not included and not exclusions:
            raise ValueError('请指定要保留或排除的文献编号。')
    if all_requested:
        chosen = set(order)
    elif pair_requested and not only_explicit:
        # A mention in one subtask must not erase the known pair in another.
        # Only actual focus or an exactly-two-paper base can resolve this, not
        # the model's guess; explicit "only paper X" stays restrictive.
        if pair is None or not included<=pair:
            raise ValueError('“两篇”指代不明确，请指定要比较的文献编号')
        chosen=pair
    elif included:
        chosen = included
    elif re.search(r'另一篇|另外一篇|the other paper', positive_text, re.I):
        alternatives = set(order) - set(single_reference or [])
        if not single_reference or len(alternatives) != 1:
            raise ValueError('“另一篇”指代不明确，请指定文献编号')
        chosen = alternatives
    elif re.search(r'这篇|该篇|this paper', positive_text, re.I):
        if not single_reference:
            raise ValueError('“这篇”指代不明确，请指定文献编号')
        chosen = set(single_reference)
    elif re.search(r'这个实验|该实验|this experiment', positive_text, re.I) and single_reference:
        chosen = set(single_reference)
    elif exclusions:
        chosen = set(focus or order)
    elif model_ids:
        chosen = set(model_ids)
    else:
        chosen = set(focus or order)
    chosen -= exclusions
    if not chosen:
        raise ValueError('排除后没有可查询文献，请重新指定范围或说“全部文献”。')
    if not chosen <= set(base):
        raise ValueError('不能查询当前会话范围外的文献，请新建会话选择范围')
    return paper_order(chosen)
