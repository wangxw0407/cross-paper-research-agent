"""Historical retrieval metric helper for regression fixtures."""
from biopaper.citation_checks import normalize_quote
def metrics(items,references,k=5):
    selected=items[:k];pages={(x['paper_id'],x['page']) for x in selected};gold={(x['paper_id'],x['page']) for x in references}
    quotes=sum(any(e['paper_id']==r['paper_id'] and e['page']==r['page'] and normalize_quote(r['quote']) in normalize_quote(e['text']) for e in selected) for r in references)
    return {'page_recall':len(pages&gold)/len(gold),'hit':int(bool(pages&gold)),
            'mrr':next((1/(i+1) for i,e in enumerate(selected) if (e['paper_id'],e['page']) in gold),0),
            'quote_recall':quotes/len(references),'unique_pages':len(pages),'characters':sum(len(e['text']) for e in selected),
            'page_recall_ceiling':min(k,len(gold))/len(gold),'ranked_pages':[[e['paper_id'],e['page']] for e in selected]}
