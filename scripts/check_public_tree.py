"""Check distributable files, links and common accidental credential patterns."""
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
IGNORED = {'.git', '.venv', '__pycache__', '.tmp', '.pip-cache', '.retrieval_cache',
           'papers', 'work_text', 'work_selected', 'workspace_data', 'outputs', 'dist', 'build'}


def files():
    if (ROOT / '.git').exists():
        result = subprocess.check_output(['git', 'ls-files', '--cached', '--others', '--exclude-standard', '-z'], cwd=ROOT)
        return [ROOT / s for s in result.decode().split('\0') if s and (ROOT/s).is_file()]
    return [p for p in ROOT.rglob('*') if p.is_file() and not set(p.relative_to(ROOT).parts) & IGNORED
            and not any(s.endswith('.egg-info') for s in p.parts)
            and p.name not in {'.env', '.postgres-workspace.json', 'papers_manifest.csv', 'paper_aliases.json', 'model_settings.json', 'retrieval_profile.json'}]


def main():
    errors = []
    paths = files()
    secret = re.compile(r'(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{24,}')
    for p in paths:
        rel = p.relative_to(ROOT).as_posix()
        if p.name == '.env' or p.name.endswith('.private.json') or p.suffix in {'.sqlite3', '.dump', '.pem', '.key'}:
            errors.append({'file': rel, 'issue': 'private runtime file included'})
        try:
            text = p.read_text(encoding='utf-8')
        except UnicodeDecodeError:
            continue
        if secret.search(text):
            errors.append({'file': rel, 'issue': 'possible API credential'})
        if p.suffix == '.md':
            for target in re.findall(r'(?<!!)\[[^\]]*\]\(([^)]+)\)', text):
                if target.startswith(('http:', 'https:', '#', 'mailto:')):
                    continue
                target = unquote(target.split('#')[0].strip('<>'))
                if target and not (p.parent / target).exists():
                    errors.append({'file': rel, 'issue': 'missing relative link', 'target': target})
    template = (ROOT / '.env.example').read_text(encoding='utf-8')
    for line in template.splitlines():
        key, sep, value = line.partition('=')
        if sep and key.strip().endswith('_API_KEY') and value.strip():
            errors.append({'file': '.env.example', 'issue': 'API key template must be empty'})
    print(json.dumps({'passed': not errors, 'files_checked': len(paths), 'errors': errors}, indent=2))
    return 1 if errors else 0


if __name__ == '__main__':
    raise SystemExit(main())
