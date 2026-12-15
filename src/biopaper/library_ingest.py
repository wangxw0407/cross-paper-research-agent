"""Local PDF import with stable IDs and no source-file overwrites."""
import csv
import hashlib
import re
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import os
import fitz
from biopaper.document_parser import manifest_rows

FIELDS = ['id', 'title', 'text_path', 'pdf_path', 'journal', 'original_pdf_name', 'text_bytes', 'text_modified', 'pdf_sha256']


@contextmanager
def library_lock(root):
    folder = Path(root) / 'workspace_data'
    folder.mkdir(exist_ok=True)
    with (folder / 'library.lock').open('a+b') as handle:
        handle.write(b'0') if handle.tell() == 0 else None
        handle.flush()
        handle.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ValueError('已有文献正在导入，请稍后再试。') from None
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == 'nt': msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else: fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def import_pdfs(root, files):
    """files is [(original name, bytes)]; each successful file commits separately."""
    root = Path(root).resolve()
    results = []
    with library_lock(root):
        manifest = root / 'papers_manifest.csv'
        rows = []
        if manifest.exists():
            validated = manifest_rows(root)
            with manifest.open(encoding='utf-8-sig', newline='') as handle:
                reader = csv.DictReader(handle)
                fields = list(dict.fromkeys(FIELDS + (reader.fieldnames or [])))
                rows = validated
        else:
            fields = FIELDS
        hashes = {}
        for row in rows:
            path = (root / (row.get('pdf_path') or '').replace('\\', '/')).resolve()
            if row.get('pdf_path') and path.is_relative_to(root) and path.is_file():
                hashes[hashlib.sha256(path.read_bytes()).hexdigest()] = row['id']
        for name, data in files:
            created = []
            committed = False
            try:
                if '/' in name or '\\' in name or not name.lower().endswith('.pdf'):
                    raise ValueError('请选择名称正常的PDF文件。')
                digest = hashlib.sha256(data).hexdigest()
                if digest in hashes:
                    results.append({'name': name, 'status': 'duplicate', 'id': hashes[digest]})
                    continue
                with fitz.open(stream=data, filetype='pdf') as doc:
                    if doc.needs_pass:
                        raise ValueError('此PDF需要密码，请先提供可直接阅读的版本。')
                    pages = [page.get_text('text') for page in doc]
                    if len(re.sub(r'\s+', '', ''.join(pages))) < 20:
                        raise ValueError('未读取到足够的文字，请使用可以复制文字的PDF。')
                    title = ' '.join((doc.metadata.get('title') or Path(name).stem).split())[:500]
                number = str(max([int(r['id']) for r in rows if r['id'].isdigit()] or [0]) + 1)
                # UUID suffix prevents filename collisions; user-provided originals are never replaced.
                stem = number.zfill(3) + '-' + digest[:10] + '-' + uuid.uuid4().hex[:6]
                pdf_path, text_path = root / 'papers' / (stem + '.pdf'), root / 'work_text' / (stem + '.txt')
                pdf_path.parent.mkdir(exist_ok=True)
                text_path.parent.mkdir(exist_ok=True)
                text = '\n\n'.join(f'--- Page {i} ---\n{page}' for i, page in enumerate(pages, 1))
                with pdf_path.open('xb') as handle: handle.write(data)
                created.append(pdf_path)
                with text_path.open('x', encoding='utf-8') as handle: handle.write(text)
                created.append(text_path)
                row = {'id': number, 'title': title or Path(name).stem, 'pdf_path': pdf_path.relative_to(root).as_posix(),
                       'text_path': text_path.relative_to(root).as_posix(), 'journal': '', 'original_pdf_name': name,
                       'text_bytes': str(len(text.encode('utf-8'))), 'text_modified': datetime.now(timezone.utc).isoformat(),
                       'pdf_sha256': digest}
                next_rows = rows + [row]
                temp = manifest.with_suffix('.' + uuid.uuid4().hex + '.tmp')
                created.append(temp)
                with temp.open('w', encoding='utf-8', newline='') as handle:
                    writer = csv.DictWriter(handle, fieldnames=fields)
                    writer.writeheader()
                    writer.writerows(next_rows)
                temp.replace(manifest)
                committed = True
                rows = next_rows
                hashes[digest] = number
                results.append({'name': name, 'status': 'added', 'id': number, 'title': row['title']})
            except (ValueError, RuntimeError, OSError) as exc:
                if not committed:
                    for path in created:
                        if path.resolve().is_relative_to(root):
                            try: path.unlink(missing_ok=True)
                            except OSError: pass
                results.append({'name': name, 'status': 'error', 'message': str(exc)})
    return results
