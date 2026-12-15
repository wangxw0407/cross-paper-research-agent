"""Opt-in retrieval experiments. Never consumes reference labels or changes v55 defaults."""
from dataclasses import asdict, replace
import numpy as np
from biopaper.evidence_search import BM25, chunk_document
from biopaper.retrieval_ranker import weighted_rrf


def contextual_text(chunk):
    """Deterministic bibliographic context; not an LLM-generated scientific claim."""
    title = ' '.join(chunk.title.split())[:220]
    section = ' '.join(chunk.section.split())[:70]
    return f'Document: {title}\nSection: {section or "unspecified"}\nPassage:\n{chunk.text}'


class MultiGranularityIndex:
    def __init__(self, engine, child_size=450, child_overlap=90):
        self.engine = engine
        self.parents = {c.chunk_id: c for c in engine.chunks}
        self.contextual = BM25([replace(c, text=contextual_text(c)) for c in engine.chunks])
        children, raw_children = [], []
        self.child_parent = {}
        for parent in engine.chunks:
            pieces = chunk_document(f'--- Page {parent.page} ---\n{parent.text}', parent.paper_id,
                                    parent.title, child_size, child_overlap)
            for child in pieces:
                key = f'{parent.chunk_id}:child:{child.start}-{child.end}'
                child = replace(child, chunk_id=key, section=parent.section)
                self.child_parent[key] = parent.chunk_id
                raw_children.append(child)
                children.append(replace(child, text=contextual_text(child)))
        self.children = BM25(children)
        self.children_raw = BM25(raw_children)

    def lexical(self, query, scope, representation='raw', top_k=30):
        if representation == 'raw':
            return self.engine.search(query, top_k, scope)
        if representation == 'metadata':
            hits = self.contextual.search(query, top_k, scope)
            return [{**asdict(self.parents[h['chunk_id']]), 'score': h['score']} for h in hits]
        if representation not in ('parent_child', 'parent_child_raw'):
            raise ValueError('Unknown index representation')
        hits = (self.children if representation=='parent_child' else self.children_raw).search(query, 50, scope)
        result, seen = [], set()
        for hit in hits:
            parent_id = self.child_parent[hit['chunk_id']]
            if parent_id in seen:
                continue
            seen.add(parent_id)
            result.append({**asdict(self.parents[parent_id]), 'score': hit['score'],
                           'matched_child_id': hit['chunk_id']})
            if len(result) >= top_k:
                break
        return result

    def pool(self, queries, scope, gateway, representation='raw', contextual_dense=False,
             extra=(), limit=30):
        if not queries or not 1 <= limit <= 50:
            raise ValueError('Queries and candidate budget are required')
        allowed = set(scope)
        candidates = [c for c in self.engine.chunks if c.paper_id in allowed]
        if not candidates:
            return []
        lexical = [self.lexical(q, scope, representation, 30) for q in queries]
        texts = [contextual_text(c) if contextual_dense else c.text for c in candidates]
        vectors = np.asarray(gateway.embeddings(texts), dtype=np.float32)
        vectors /= np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)
        query_vectors = np.asarray(gateway.embeddings(queries), dtype=np.float32)
        query_vectors /= np.maximum(np.linalg.norm(query_vectors, axis=1, keepdims=True), 1e-12)
        dense = []
        for scores in query_vectors @ vectors.T:
            positions = np.argsort(-scores, kind='stable')[:30]
            dense.append([{**asdict(candidates[int(i)]), 'vector_score': float(scores[int(i)])} for i in positions])
        fused = weighted_rrf(lexical+dense, [1.]*(len(lexical)+len(dense)))
        fused_ids = {e['chunk_id'] for e in fused}
        supplements = [e for e in extra if e['chunk_id'] not in fused_ids][:8]
        originals = {e['chunk_id']: e for e in extra}
        result = []
        for item in fused[:max(0, limit-len(supplements))] + supplements:
            if item['paper_id'] not in allowed:
                raise ValueError('Candidate escaped requested scope')
            # Return original evidence text, never contextual index decorations.
            source = originals.get(item['chunk_id'], item)
            output={**item, 'text': source['text']}
            # Only expanded source records have context_ids; a synthetic ID here
            # would make downstream expansion mistake a raw parent for full context.
            if source.get('context_ids'):
                output['context_ids']=source['context_ids']
            else:
                output.pop('context_ids',None)
            result.append(output)
        return result[:limit]


def compact_evidence(items, max_characters=2000, top_k=5):
    """All arms share a final parent/chunk unit and <=10k source characters."""
    return [{**item, 'text': item['text'][:max_characters]} for item in items[:top_k]]


def _pool_vectors(pool, parents, gateway):
    vectors = np.asarray(gateway.embeddings([parents[e['chunk_id']].text for e in pool]), dtype=np.float32)
    return vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)


def mmr_select(ranked, parents, gateway, top_k=5, relevance_weight=.75):
    """MMR comparator, separate from the MRR evaluation metric."""
    if not ranked:
        return []
    vectors = _pool_vectors(ranked, parents, gateway)
    relevance = np.asarray([1/(1+i/5) for i in range(len(ranked))])
    selected = []
    remaining = set(range(len(ranked)))
    while remaining and len(selected) < top_k:
        pages = {(ranked[j]['paper_id'], ranked[j]['page']) for j in selected}
        remaining = {i for i in remaining if (ranked[i]['paper_id'], ranked[i]['page']) not in pages}
        if not remaining:
            break
        def value(i):
            redundancy = max((float(vectors[i] @ vectors[j]) for j in selected), default=0.)
            return relevance_weight*relevance[i]-(1-relevance_weight)*redundancy
        best = max(remaining, key=lambda i: (value(i), -i))
        selected.append(best)
        remaining.remove(best)
    return [dict(ranked[i]) for i in selected]


def coverage_select(ranked, parents, gateway, queries, required_papers=(), top_k=5):
    """Soft document/facet coverage, not a hard paper quota or gold-page rule."""
    if not ranked:
        return []
    vectors = _pool_vectors(ranked, parents, gateway)
    query_vectors = np.asarray(gateway.embeddings(queries[:6]), dtype=np.float32)
    query_vectors /= np.maximum(np.linalg.norm(query_vectors, axis=1, keepdims=True), 1e-12)
    affinity = np.clip((vectors @ query_vectors.T-.25)/.5, 0., 1.)
    relevance = np.asarray([1/(1+i/5) for i in range(len(ranked))])
    required = set(required_papers)
    selected, remaining = [0], set(range(1, len(ranked)))
    covered = affinity[0].copy()
    seen_papers = {ranked[0]['paper_id']}
    while remaining and len(selected) < top_k:
        pages = {(ranked[j]['paper_id'], ranked[j]['page']) for j in selected}
        remaining = {i for i in remaining if (ranked[i]['paper_id'], ranked[i]['page']) not in pages}
        if not remaining:
            break
        def value(i):
            gain = float(np.maximum(affinity[i]-covered, 0).mean())
            paper_gain = int(ranked[i]['paper_id'] in required and ranked[i]['paper_id'] not in seen_papers)
            redundancy = max(float(vectors[i] @ vectors[j]) for j in selected)
            # Only near-duplicate passages incur a large duplicate penalty.
            duplicate = max(0., (redundancy-.85)/.15)
            return .60*relevance[i]+.20*gain+.15*paper_gain-.05*duplicate
        best = max(remaining, key=lambda i: (value(i), -i))
        selected.append(best);remaining.remove(best)
        covered = np.maximum(covered, affinity[best])
        seen_papers.add(ranked[best]['paper_id'])
    return [dict(ranked[i]) for i in selected]
