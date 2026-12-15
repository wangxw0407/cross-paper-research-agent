"""Inspectable, local BM25 retrieval. No model calls or paid services."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import sys
import time
import uuid
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

from biopaper.paths import workspace_root
ROOT = workspace_root()
STOP = set('a an the of in on for to and or is are was were with by from this that we our as at be'.split())


def tokenize(text: str) -> list[str]:
    """English biomedical terms + Chinese uni/bigrams; not semantic translation."""
    result = [w for w in re.findall(r'[a-z0-9]+(?:[-_][a-z0-9]+)*', text.lower()) if w not in STOP]
    for phrase in re.findall(r'[\u4e00-\u9fff]+', text):
        result.extend(phrase)
        result.extend(phrase[i:i + 2] for i in range(len(phrase) - 1))
    return result


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    paper_id: str
    title: str
    page: int
    text: str
    section: str = ''
    start: int = 0
    end: int = 0


def chunk_document(text: str, paper_id: str, title: str, size: int = 1200, overlap: int = 180) -> list[Chunk]:
    if size <= 0 or overlap < 0 or overlap >= size:
        raise ValueError('Require size > overlap >= 0')
    parts = re.split(r'--- Page (\d+) ---', text)
    # Do not index the metadata header as a fictitious evidence page.
    pages = [(int(parts[i]), parts[i + 1]) for i in range(1, len(parts) - 1, 2)]
    chunks = []
    section = ''
    for page, body in pages:
        headings = re.findall(r'(?im)^\s*(?:\d+[.\s]+)?(abstract|introduction|results|discussion|methods|materials and methods|limitations|conclusion[s]?|references|star.methods)\s*$', body)
        if headings:
            section = headings[0].strip().lower()
        # Keep paragraph boundaries; normalize line wraps within each paragraph.
        body = '\n\n'.join(re.sub(r'\s+', ' ', p).strip() for p in re.split(r'\n\s*\n', body) if p.strip())
        start = 0
        while start < len(body):
            end = min(start + size, len(body))
            if end < len(body):
                boundaries = [m.end() for m in re.finditer(r'\n\n|[.!?。！？]\s+', body[start:end]) if m.end() >= size // 2]
                if boundaries:
                    end = start + boundaries[-1]
            snippet = body[start:end].strip()
            chunks.append(Chunk(f'{paper_id}:p{page}:c{start}', str(paper_id), title, page, snippet, section, start, end))
            if end >= len(body):
                break
            start = max(start + 1, end - overlap)
    return chunks


class BM25:
    def __init__(self, chunks: list[Chunk], k1: float = 1.5, b: float = .75):
        self.chunks, self.k1, self.b = chunks, k1, b
        self.counts = [Counter(tokenize(c.text)) for c in chunks]
        self.lengths = [sum(c.values()) for c in self.counts]
        self.average = sum(self.lengths) / max(len(chunks), 1)
        self.df = Counter(term for counts in self.counts for term in counts)

    def search(self, query: str, top_k: int = 5, paper_ids: list[str] | None = None) -> list[dict]:
        if not 1 <= top_k <= 50:
            raise ValueError('top_k must be between 1 and 50')
        terms = set(tokenize(query))
        scope = None if paper_ids is None else {str(i) for i in paper_ids}
        ranked = []
        n = len(self.chunks)
        for chunk, counts, length in zip(self.chunks, self.counts, self.lengths):
            if scope is not None and chunk.paper_id not in scope:
                continue
            score = 0.0
            for term in terms:
                tf = counts.get(term, 0)
                if not tf:
                    continue
                df = self.df[term]
                idf = math.log(1 + (n - df + .5) / (df + .5))
                norm = 1 - self.b + self.b * length / max(self.average, 1)
                score += idf * tf * (self.k1 + 1) / (tf + self.k1 * norm)
            if score > 0:
                ranked.append({**asdict(chunk), 'score': round(score, 6)})
        return sorted(ranked, key=lambda x: (-x['score'], x['chunk_id']))[:top_k]


def load_library(root: Path = ROOT, size: int = 1200, overlap: int = 180) -> tuple[BM25, dict]:
    started = time.perf_counter()
    manifest = root / 'papers_manifest.csv'
    from biopaper.document_parser import manifest_rows
    rows = manifest_rows(root)
    alias_path = root / 'paper_aliases.json'
    aliases = json.loads(alias_path.read_text(encoding='utf-8')) if alias_path.exists() else {}
    if not isinstance(aliases, dict) or any(not isinstance(v, list) or any(not isinstance(n, str) for n in v) for v in aliases.values()):
        raise ValueError('文献别称配置无效')
    paper_names = {row['id']: list(dict.fromkeys([row['title']] + aliases.get(row['id'], []))) for row in rows}
    docs = []
    fingerprint = hashlib.sha256(f'paragraph-v2-pdf-source:{size}:{overlap}'.encode())
    fingerprint.update(json.dumps(paper_names, ensure_ascii=False, sort_keys=True).encode())
    document_versions = {}
    source_pdf_hashes, document_issues = {}, {}
    for row in rows:
        path = (root / row['text_path'].replace('\\', '/')).resolve()
        if not path.is_relative_to(root.resolve()):
            raise ValueError('Document path is outside project')
        try:
            raw = path.read_bytes()
        except OSError:
            document_issues[row['id']] = '文字文件缺失或无法读取，请在“文献库 → 原文与解析”更新，或恢复原文件。'
            continue
        # Optional derived layout extraction is versioned; never overwrite source text/PDF.
        from biopaper.document_parser import load_parsed, parsed_path, source_path
        if row.get('pdf_path'):
            try:
                source_pdf_hashes[row['id']] = hashlib.sha256(source_path(root, row['pdf_path']).read_bytes()).hexdigest()
            except ValueError:
                document_issues[row['id']] = 'PDF来源缺失，请恢复文件或更新文献清单后重新解析。'
                continue
        try:
            parsed = load_parsed(root, row, raw)
            if parsed is None and row.get('pdf_sha256') and row['pdf_sha256'] != source_pdf_hashes.get(row['id']):
                document_issues[row['id']] = 'PDF已变化，导入时文字尚未同步。请在“文献解析”重新构建后再分析。'
                continue
            overlay = parsed_path(root, row['id'])
            if parsed is None and overlay.exists():
                previous = json.loads(overlay.read_text(encoding='utf-8'))
                if previous.get('source_text_hash') == hashlib.sha256(raw).hexdigest() and previous.get('pdf_hash') != source_pdf_hashes.get(row['id']):
                    document_issues[row['id']] = 'PDF已变化，原文本尚未同步。请在“文献解析”重新构建后再分析。'
                    continue
        except (ValueError, OSError, TypeError):
            document_issues[row['id']] = '派生解析无法读取，请在“文献解析”重新构建。'
            continue
        if parsed:
            raw = '\n\n'.join(f"--- Page {p['page']} ---\n{p['text']}" for p in parsed['pages']).encode('utf-8')
        try:
            text = raw.decode('utf-8')
        except UnicodeError:
            document_issues[row['id']] = '文字文件无法读取，请在“文献库 → 原文与解析”更新解析。'
            continue
        fingerprint.update(json.dumps([row['id'], row['title']], ensure_ascii=False).encode())
        fingerprint.update(raw)
        fingerprint.update(source_pdf_hashes.get(row['id'], '').encode())
        document_versions[row['id']] = hashlib.sha256((f'paragraph-v2:{size}:{overlap}:' + row['title'] + source_pdf_hashes.get(row['id'], '')).encode() + raw).hexdigest()
        docs.append((row, text))
    key = fingerprint.hexdigest()
    cache_dir = root / '.retrieval_cache'
    cache = cache_dir / f'{key}.json'
    hit = cache.exists()
    if hit:
        try:
            chunks = [Chunk(**c) for c in json.loads(cache.read_text(encoding='utf-8'))]
        except (ValueError, TypeError, OSError):
            hit = False
    if not hit:
        chunks = [c for row, text in docs for c in chunk_document(text, row['id'], row['title'], size, overlap)]
        cache_dir.mkdir(exist_ok=True)
        temp = cache.with_suffix(f'.{uuid.uuid4().hex}.tmp')
        temp.write_text(json.dumps([asdict(c) for c in chunks], ensure_ascii=False), encoding='utf-8')
        temp.replace(cache)
    engine = BM25(chunks)
    engine.paper_names = paper_names
    return engine, {'papers': len(rows), 'chunks': len(chunks), 'cache_hit': hit,
                            'fingerprint': key, 'paper_names': paper_names, 'document_versions': document_versions, 'source_pdf_hashes': source_pdf_hashes, 'document_issues': document_issues,
                            'load_ms': round((time.perf_counter() - started) * 1000, 2)}


def expand_evidence(engine, hits, max_characters=2600):
    """Small chunks rank; adjacent same-page source spans provide bounded context."""
    expanded = []
    for hit in hits:
        item = dict(hit)
        neighbors = sorted([c for c in engine.chunks if c.paper_id == hit['paper_id'] and c.page == hit['page']], key=lambda c: c.start)
        match = next((i for i, c in enumerate(neighbors) if c.chunk_id == hit['chunk_id']), None)
        if match is None:
            expanded.append(item)
            continue
        chosen = [neighbors[match]]
        # Methods and caveats often continue after the matched paragraph.
        for index in (match + 1, match - 1):
            if not 0 <= index < len(neighbors):
                continue
            candidate = sorted(chosen + [neighbors[index]], key=lambda c: c.start)
            if candidate[-1].end - candidate[0].start <= max_characters:
                chosen = candidate
        text = ''
        for c in chosen:
            # Match actual suffix/prefix, not stripped-text offsets, to avoid deleting source characters.
            trim = next((n for n in range(min(len(text), len(c.text), 500), 0, -1) if text.endswith(c.text[:n])), 0)
            text += ('\n' if text and not trim else '') + c.text[trim:]
        item.update(text=text[:max_characters], matched_text=hit['text'], context_ids=[c.chunk_id for c in chosen])
        expanded.append(item)
    return expanded


def continuation_evidence(engine, hits, queries, limit=2):
    """Keep cross-page continuations as separately cited spans with their own page."""
    if not re.search(r'局限|限制|解释|证明|意味|功能|limit|caveat|interpret|function|demonstrat', ' '.join(queries), re.I):
        return []
    by_page = {}
    for chunk in engine.chunks:
        by_page.setdefault((chunk.paper_id, chunk.page), []).append(chunk)
    result, seen = [], set()
    for hit in hits:
        page = sorted(by_page.get((hit['paper_id'], hit['page']), []), key=lambda c: c.start)
        covered = set(hit.get('context_ids', [hit['chunk_id']]))
        # A short publisher/licence footer is not the last scientific paragraph.
        while len(page)>1 and len(page[-1].text)<500 and re.search(r'Creative Commons|Wiley|Downloaded from|all rights reserved|copyright',page[-1].text,re.I):
            page=page[:-1]
        if not page or page[-1].chunk_id not in covered:
            continue
        following = sorted(by_page.get((hit['paper_id'], hit['page'] + 1), []), key=lambda c: c.start)
        if following and following[0].chunk_id not in seen:
            chunk = following[0]
            result.append({**asdict(chunk), 'context_ids': [chunk.chunk_id], 'continuation_of': hit['chunk_id']})
            seen.add(chunk.chunk_id)
        if len(result) >= limit: break
    return result


def retrieval_metrics(ids: list[str], relevant: set[str], k: int = 5) -> dict:
    hits = [i in relevant for i in ids[:k]]
    found = len(set(ids[:k]) & relevant)
    return {'recall': found / len(relevant) if relevant else 0.0,
            'hit': float(any(hits)),
            'mrr': next((1 / (i + 1) for i, hit in enumerate(hits) if hit), 0.0)}


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description='Local evidence retrieval; no API cost')
    parser.add_argument('query')
    parser.add_argument('--papers', help='Comma-separated paper IDs; omitted means all')
    parser.add_argument('--top-k', type=int, default=5)
    args = parser.parse_args()
    engine, stats = load_library()
    results = engine.search(args.query, args.top_k, args.papers.split(',') if args.papers else None)
    print(json.dumps({'index': stats, 'results': results}, ensure_ascii=False, indent=2))
