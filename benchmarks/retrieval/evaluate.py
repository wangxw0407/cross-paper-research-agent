"""Score user-provided evidence; never retrieve documents or call models.

Input: {"cases": [{"id": "x", "ranked": [{"paper_id":"A", "page":1,
"text":"source"}], "references": [{"paper_id":"A", "page":1,
"quote":"source"}]}]}. References must be labeled independently of inference.
"""
import argparse
import json
import statistics
from pathlib import Path
from biopaper.citation_checks import normalize_quote


def metrics(ranked, references, k=5):
    if k < 1 or not references:
        raise ValueError('Positive k and nonempty references are required')
    chosen = ranked[:k]
    gold = {(str(r['paper_id']), int(r['page'])) for r in references}
    pages = {(str(r['paper_id']), int(r['page'])) for r in chosen}
    return {
        'recall': len(pages & gold)/len(gold),
        'hit': float(bool(pages & gold)),
        'mrr': next((1/(i+1) for i, row in enumerate(chosen)
                     if (str(row['paper_id']), int(row['page'])) in gold), 0.),
        'quote_recall': sum(any(str(e['paper_id']) == str(r['paper_id']) and e['page'] == r['page']
                          and normalize_quote(r['quote']) in normalize_quote(e['text'])
                          for e in chosen) for r in references)/len(references)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('input', type=Path)
    p.add_argument('--k', type=int, default=5)
    args = p.parse_args()
    cases = json.loads(args.input.read_text(encoding='utf-8'))['cases']
    if not cases or len({row['id'] for row in cases}) != len(cases):
        raise ValueError('Use nonempty cases with unique IDs')
    rows = [{'id': row['id'], **metrics(row['ranked'], row['references'], args.k)} for row in cases]
    print(json.dumps({'cases': len(rows), 'k': args.k, 'per_case': rows,
        'mean': {key: statistics.mean(row[key] for row in rows) for key in ('recall','mrr','hit','quote_recall')},
        'api_calls': 0}, indent=2))


if __name__ == '__main__':
    main()
