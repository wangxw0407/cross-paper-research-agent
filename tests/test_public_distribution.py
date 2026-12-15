"""Public distribution must work without the author's credentials or data."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from biopaper.cli import config_report, import_examples
from biopaper.paths import prepare_workspace
from biopaper.workspace_store import Store


class PublicDistribution(unittest.TestCase):
    def test_config_is_user_owned_and_check_never_calls_network(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {}, clear=True), \
             patch('urllib.request.urlopen', side_effect=AssertionError('network forbidden')):
            root = Path(folder)
            report = config_report(root)
            self.assertFalse(report['ready'])
            self.assertIn('CHAT_API_KEY', report['missing_or_placeholder_fields'])
            (root / '.env').write_text('\n'.join(f'{key}={value}' for key, value in {
                'CHAT_BASE_URL': 'https://chat.fixture.test/v1', 'CHAT_API_KEY': 'fixture-only',
                'CHAT_MODEL': 'fixture-chat', 'EMBEDDING_BASE_URL': 'https://embed.fixture.test/v1',
                'EMBEDDING_API_KEY': 'fixture-only', 'EMBEDDING_MODEL': 'fixture-embedding'}.items()), encoding='utf-8')
            report = config_report(root)
            self.assertTrue(report['ready'])
            self.assertNotIn('fixture-only', json.dumps(report))

    def test_fresh_workspace_copies_rules_but_never_replaces_user_configuration(self):
        with tempfile.TemporaryDirectory() as folder:
            root = prepare_workspace(folder)
            self.assertTrue((root / 'skills/compare.md').is_file())
            self.assertFalse((root / '.env').exists())
            config = root / 'model_settings.json'
            config.write_text('{"generation_model":"user-owned"}', encoding='utf-8')
            prepare_workspace(root)
            self.assertEqual(json.loads(config.read_text())['generation_model'], 'user-owned')

    def test_synthetic_example_uses_real_import_and_is_idempotent_without_api(self):
        with tempfile.TemporaryDirectory() as folder, \
             patch('urllib.request.urlopen', side_effect=AssertionError('network forbidden')):
            root = Path(folder)
            first = import_examples(root)
            self.assertEqual(len(first), 2)
            self.assertTrue(all(r['status'] == 'added' for r in first), first)
            second = import_examples(root)
            self.assertTrue(all(r['status'] == 'duplicate' for r in second), second)
            from biopaper.evidence_search import load_library
            engine, stats = load_library(root)
            hits = engine.search('seedlings 7 days', 5, ['1'])
            self.assertTrue(hits)
            self.assertEqual({row['paper_id'] for row in hits}, {'1'})
            self.assertIn('SYNTHETIC DEMO', hits[0]['text'])
            Store(root)
            self.assertFalse((root / '.postgres-workspace.json').exists())
