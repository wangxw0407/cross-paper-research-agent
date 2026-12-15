"""Resolve user-owned runtime storage without writing into the installed package."""
import os
import shutil
from pathlib import Path


def workspace_root():
    return Path(os.environ.get('BIOPAPER_WORKSPACE') or Path.cwd()).expanduser().resolve()


def prepare_workspace(root=None):
    root = Path(root or workspace_root()).resolve()
    root.mkdir(parents=True, exist_ok=True)
    resources = Path(__file__).parent / 'resources'
    for name in ('model_settings.json', 'retrieval_profile.json'):
        target = root / name
        if not target.exists():
            shutil.copyfile(resources / name, target)
    for source in (resources / 'skills').glob('*.md'):
        target = root / 'skills' / source.name
        target.parent.mkdir(exist_ok=True)
        if not target.exists():
            shutil.copyfile(source, target)
    return root
