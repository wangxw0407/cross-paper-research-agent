import unittest
from pathlib import Path
from biopaper.grounded_answer import generate_answer, validate_answer


class GroundedTests(unittest.TestCase):
    def setUp(self):
        self.evidence = [{'chunk_id': '1:p2:c0', 'text': 'supported text'}]

    def test_empty_evidence_never_calls_provider(self):
        def forbidden(*args):
            raise AssertionError('must not call paid provider')
        result = generate_answer('question', [], 'model', Path('.'), forbidden)
        self.assertFalse(result['api_called'])

    def test_known_citation(self):
        def fake(messages, model, root):
            self.assertIn('evidence', messages[1]['content'])
            return {'answer': {'status': 'answered', 'claims': [{'text': 'claim', 'citations': ['1:p2:c0']}]}, 'usage': {}}
        result = generate_answer('question', self.evidence, 'model', Path('.'), fake)
        self.assertTrue(result['api_called'])

    def test_reject_hallucinated_or_missing_citation(self):
        for citations in (['fake'], [], [None]):
            with self.assertRaises(ValueError):
                validate_answer({'status': 'answered', 'claims': [{'text': 'x', 'citations': citations}]}, self.evidence)

    def test_insufficient_cannot_sneak_claims(self):
        with self.assertRaises(ValueError):
            validate_answer({'status': 'insufficient', 'reason': 'unknown', 'claims': [{'text': 'x'}]}, self.evidence)
        valid = {'status': 'insufficient', 'reason': 'missing data', 'claims': []}
        self.assertEqual(validate_answer(valid, self.evidence), valid)

    def test_bad_schema(self):
        for value in (None, [], {}, {'status': 'answered', 'claims': []}):
            with self.assertRaises(ValueError):
                validate_answer(value, self.evidence)


if __name__ == '__main__':
    unittest.main()
