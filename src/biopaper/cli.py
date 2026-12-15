"""Configuration checks and synthetic-data examples; no bundled credentials."""
import argparse
import json
import os
from pathlib import Path


def config_report(root):
    from biopaper.grounded_answer import environment_values
    values = environment_values(root)
    missing = []
    for prefix in ('CHAT', 'EMBEDDING'):
        for suffix in ('BASE_URL', 'API_KEY', 'MODEL'):
            name = prefix + '_' + suffix
            value = values.get(name, '').strip()
            if not value or 'replace' in value.lower() or 'your-' in value.lower() or '.invalid' in value:
                missing.append(name)
    return {'ready': not missing, 'missing_or_placeholder_fields': missing,
            'network_requests': 0, 'credentials_displayed': False,
            'note': 'Checks field presence only, not provider permissions, balance or model compatibility.'}


def import_examples(root):
    from biopaper.library_ingest import import_pdfs
    from biopaper.paths import prepare_workspace
    import fitz
    root = prepare_workspace(root)
    folder = root / '.tmp' / 'synthetic-examples'
    folder.mkdir(parents=True, exist_ok=True)
    documents = [
        ('Study-A.pdf', 'SYNTHETIC DEMO - NOT A REAL RESEARCH PUBLICATION\nStudy A: blue-light seedling growth\nMethods\nTwelve seedlings were grown for 7 days under blue light.\nResults\nMean height was 8 cm.\nLimitations\nOne small simulated group; no evidence of general superiority.'),
        ('Study-B.pdf', 'SYNTHETIC DEMO - NOT A REAL RESEARCH PUBLICATION\nStudy B: white-light seedling growth\nMethods\nTwenty seedlings were grown for 14 days under white light.\nResults\nMean height was 11 cm.\nLimitations\nThe duration and sample size differ from Study A; heights alone do not show causality.')]
    paths = []
    for name, text in documents:
        path = folder / name
        if not path.exists():
            with fitz.open() as doc:
                page = doc.new_page()
                page.insert_textbox(fitz.Rect(45, 45, 550, 790), text, fontsize=12)
                doc.save(path, no_new_id=True)
        paths.append(path)
    result = import_pdfs(root, [(p.name, p.read_bytes()) for p in paths])
    return result


def main():
    parser = argparse.ArgumentParser(description='BioPaper Agent v56')
    parser.add_argument('command', choices=['doctor', 'import-example', 'init', 'configure-postgres'])
    parser.add_argument('--workspace', type=Path)
    args = parser.parse_args()
    from biopaper.paths import workspace_root, prepare_workspace
    root = prepare_workspace(args.workspace or workspace_root())
    if args.command == 'doctor':
        report = config_report(root)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report['ready'] else 2
    if args.command == 'import-example':
        print(json.dumps(import_examples(root), ensure_ascii=False, indent=2, default=str))
        return 0
    if args.command == 'configure-postgres':
        from biopaper.grounded_answer import environment_values
        from biopaper.postgres_store import configure
        from biopaper.workspace_store import Store
        import uuid
        values = environment_values(root)
        dsn = values.get('WORKSPACE_DATABASE_URL')
        if not dsn:
            raise SystemExit('Set WORKSPACE_DATABASE_URL in your .env first; it will not be printed.')
        marker = root / '.postgres-workspace.json'
        if marker.exists():
            raise SystemExit('Backend marker already exists. Existing data was not modified.')
        schema = 'bpa_w_' + uuid.uuid4().hex
        configure(root, dsn, schema)
        marker.write_text(json.dumps({'backend': 'postgres', 'schema': schema, 'pooled': True}), encoding='utf-8')
        try:
            Store(root)
        except Exception:
            marker.unlink(missing_ok=True)
            raise SystemExit('PostgreSQL initialization failed. Check your own connection and permissions; credentials are not displayed.') from None
        print('Created a new PostgreSQL workspace. Existing SQLite data was not migrated. Set VECTOR_STORE_BACKEND=pgvector and PGVECTOR_DSN separately for vectors.')
        return 0
    print('Workspace initialized; no model API calls were made.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
