"""Historical metric functions used only on local regression fixtures."""

from biopaper.citation_checks import normalize_quote

from statistics import mean

import re
import json

def score_ledger(path):
    """Human checks: 0/1/None per criterion; missing labels never count as passes."""
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
    keys = ('answer_correct', 'citation_supported', 'comparison_complete', 'abstention_correct', 'memory_correct')
    result = {}
    for key in keys:
        labels = [r.get('review', {}).get(key) for r in rows]
        if any(v is not None and type(v) is not bool for v in labels):
            raise ValueError('Review labels must be true/false/null')
        valid = [v for v in labels if v is not None]
        result[key] = {'reviewed': len(valid), 'pass_rate': sum(valid) / len(valid) if valid else None}
    return {'records': len(rows), 'metrics': result, 'method': 'manual evidence review'}

def measurements(items,refs,k=5):
    items=items[:k];gold={(r['paper_id'],r['page']) for r in refs};pages={(e['paper_id'],e['page']) for e in items}
    return {'page_recall':len(pages&gold)/len(gold),'hit':int(bool(pages&gold)),
            'mrr':next((1/(i+1) for i,e in enumerate(items) if (e['paper_id'],e['page']) in gold),0.),
            'quote_recall':sum(any(e['paper_id']==r['paper_id'] and e['page']==r['page'] and normalize_quote(r['quote']) in normalize_quote(e['text']) for e in items) for r in refs)/len(refs),
            'characters':sum(len(e['text']) for e in items),'returned':len(items),
            'ranked_pages':[[e['paper_id'],e['page']] for e in items]}
