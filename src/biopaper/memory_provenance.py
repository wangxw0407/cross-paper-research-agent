"""Fingerprints of the exact historical claims consumed by a new task."""
import hashlib
import json


def claim_hash(claim):
    encoded = json.dumps(claim, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(encoded.encode('utf-8')).hexdigest()


def consumed_dependencies(context):
    dependencies = {}
    for item in context.get('working', {}).get('recent_turns', []) + context.get('leads', []):
        task = item.get('task')
        claims = item.get('claims', [])
        if not task or not claims:
            continue
        row = dependencies.setdefault(task, {'task_id': task, 'claim_hashes': [],
                                             'scope': item.get('scope', []),
                                             'document_versions': item.get('document_versions', {})})
        row['claim_hashes'] = sorted(set(row['claim_hashes']) | {claim_hash(c) for c in claims})
    return list(dependencies.values())
