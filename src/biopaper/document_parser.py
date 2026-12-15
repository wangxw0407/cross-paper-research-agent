"""Local, inspectable PDF block/table extraction; originals remain untouched."""
from __future__ import annotations
import csv
import hashlib
import json
import re
import uuid
from pathlib import Path
import fitz

VERSION = 'pdf-block-table-v1'


def manifest_rows(root):
    with (Path(root) / 'papers_manifest.csv').open(encoding='utf-8-sig', newline='') as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames or []
        if not {'id', 'title', 'text_path'} <= set(fields) or len(fields) != len(set(fields)):
            raise ValueError('文献清单缺少必要信息或存在重复列，请检查后再使用。')
        rows = list(reader)
    ids = set()
    for row in rows:
        if any(not isinstance(row.get(k), str) or not row[k].strip() for k in ('id', 'title', 'text_path')):
            raise ValueError('文献清单存在未填写的编号、标题或文字路径。')
        if row['id'] in ids or row['id'] != row['id'].strip():
            raise ValueError('文献清单存在重复或不规范的编号，请检查后再使用。')
        ids.add(row['id'])
    return rows


def source_path(root, relative):
    root = Path(root).resolve()
    path = (root / relative.replace('\\', '/')).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError('来源文件不存在或位于项目范围之外')
    return path


def parsed_path(root, paper):
    return Path(root) / 'workspace_data' / 'parsed' / (hashlib.sha256(str(paper).encode()).hexdigest() + '.json')


def block_reading_order(blocks, width):
    """Full-width separators divide bands; within each band read left then right."""
    blocks = [b for b in blocks if len(b) > 6 and b[6] == 0 and b[4].strip()]
    mid = width / 2
    wide = sorted([b for b in blocks if b[0] < mid - 20 and b[2] > mid + 20], key=lambda b: b[1])
    rest = [b for b in blocks if b not in wide]
    ordered, previous = [], float('-inf')
    for separator in wide + [None]:
        ceiling = separator[1] if separator else float('inf')
        band = [b for b in rest if previous <= b[1] < ceiling]
        left = [b for b in band if (b[0] + b[2]) / 2 < mid]
        right = [b for b in band if b not in left]
        ordered.extend(sorted(left, key=lambda b: b[1]) + sorted(right, key=lambda b: b[1]))
        if separator:
            ordered.append(separator)
            previous = ceiling
    return ordered


def parse_paper(root, paper, tables=True):
    root = Path(root)
    row = next((r for r in manifest_rows(root) if r['id'] == str(paper)), None)
    if not row or not row.get('pdf_path'):
        raise ValueError('此文献没有可用的PDF路径')
    pdf = source_path(root, row['pdf_path'])
    text_path = (root / row['text_path'].replace('\\', '/')).resolve()
    if not text_path.is_relative_to(root.resolve()):
        raise ValueError('文字文件位置超出当前项目范围。')
    raw_text = text_path.read_bytes() if text_path.exists() else None
    pages = []
    with fitz.open(pdf) as document:
        if document.needs_pass:
            raise ValueError('PDF已加密，无法本地解析')
        if raw_text is None:
            baseline = '\n\n'.join(f'--- Page {i} ---\n{page.get_text("text")}' for i, page in enumerate(document, 1))
            raw_text = baseline.encode('utf-8')
            text_path.parent.mkdir(parents=True, exist_ok=True)
            with text_path.open('xb') as handle:
                handle.write(raw_text)
        for number, page in enumerate(document, 1):
            blocks = block_reading_order(page.get_text('blocks'), page.rect.width)
            paragraphs = [re.sub(r'(?<=\w)-\n(?=\w)', '', b[4]).strip() for b in blocks]
            text = '\n\n'.join(paragraphs)
            extracted_tables, warnings = [], []
            if len(re.sub(r'\s+', '', text)) < 40:
                warnings.append('文本过少，可能为扫描页或图片页；本版本没有自动OCR。')
            if tables:
                try:
                    for table in page.find_tables().tables[:8]:
                        cells = table.extract()
                        if len(cells) >= 2 and len(cells[0]) >= 2:
                            # Keep row/column relationships, including blank cells.
                            extracted_tables.append([[str(c or '').replace('\n', ' ') for c in line] for line in cells])
                except Exception as exc:
                    warnings.append('此页表格识别未完成：' + type(exc).__name__)
            for index, cells in enumerate(extracted_tables, 1):
                text += f'\n\n[Table {index}; extracted rows, verify original PDF]\n'
                text += '\n'.join(' | '.join(line) for line in cells)
            pages.append({'page': number, 'text': text, 'tables': extracted_tables, 'warnings': warnings,
                          'blocks': [{'bbox': list(b[:4]), 'text': b[4].strip()} for b in blocks]})
    result = {'parser_version': VERSION, 'paper_id': str(paper), 'pdf_hash': hashlib.sha256(pdf.read_bytes()).hexdigest(),
              'source_text_hash': hashlib.sha256(raw_text).hexdigest(), 'pages': pages,
              'limitations': 'Heuristic block order and table extraction; figures and scanned pages need manual review. No OCR or vision model.'}
    path = parsed_path(root, paper)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.' + uuid.uuid4().hex + '.tmp')
    temporary.write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
    temporary.replace(path)
    return result


def load_parsed(root, row, source_raw):
    path = parsed_path(root, row['id'])
    if not path.exists():
        return None
    value = json.loads(path.read_text(encoding='utf-8'))
    if value.get('parser_version') != VERSION or value.get('source_text_hash') != hashlib.sha256(source_raw).hexdigest():
        return None
    if not row.get('pdf_path'):
        return None
    pdf = source_path(root, row['pdf_path'])
    if value.get('pdf_hash') != hashlib.sha256(pdf.read_bytes()).hexdigest():
        return None
    return value


def page_preview(root, paper, page_number):
    row = next((r for r in manifest_rows(root) if r['id'] == str(paper)), None)
    if not row or not row.get('pdf_path'):
        raise ValueError('没有PDF来源')
    path = source_path(root, row['pdf_path'])
    with fitz.open(path) as document:
        if not 1 <= page_number <= len(document):
            raise ValueError('PDF页码无效')
        page = document[page_number - 1]
        scale = min(1.6, 1500 / max(page.rect.width, page.rect.height))
        return page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False).tobytes('png')
