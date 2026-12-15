import unittest
from biopaper.scope_rules import resolve_turn_scope


class ContextScope(unittest.TestCase):
    def test_first_turn_single_selected_document_is_unambiguous(self):
        for question in ('这篇的配比是多少？','该篇用了什么？','What did this paper measure?'):
            self.assertEqual(resolve_turn_scope(question,{'7'},None),['7'])

    def test_model_guess_does_not_resolve_multi_document_ambiguity(self):
        with self.assertRaisesRegex(ValueError,'指代不明确'):
            resolve_turn_scope('这篇的配比是多少？',{'7','8'},None,['7'])

    def test_excluding_the_only_selected_document_stays_empty(self):
        with self.assertRaisesRegex(ValueError,'排除后没有'):
            resolve_turn_scope('不要看这篇',{'7'},None)


if __name__=='__main__':unittest.main()
