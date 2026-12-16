import unittest
from biopaper.scope_rules import resolve_turn_scope


class ContextScope(unittest.TestCase):
    def test_nested_names_follow_longest_title_per_mention(self):
        names={'1':['Self-RAG'], '2':['CRAG'], '3':['Adaptive-RAG'], '4':['RAG']}
        scope={'1','2','3'}
        self.assertEqual(resolve_turn_scope('比较 Self-RAG 和 Adaptive-RAG',scope,None,paper_names=names),['1','3'])
        self.assertEqual(resolve_turn_scope('排除 Self-RAG',scope,None,paper_names=names),['2','3'])
        with self.assertRaisesRegex(ValueError,'范围外'):
            resolve_turn_scope('比较 Self-RAG 与 RAG',scope,None,paper_names=names)
        with self.assertRaisesRegex(ValueError,'范围外'):
            resolve_turn_scope('介绍 Self-RAG',{'4'},None,paper_names=names)
        with self.assertRaisesRegex(ValueError,'多篇'):
            resolve_turn_scope('介绍 Self-RAG',scope,None,paper_names={**names,'2':['Self-RAG']})

    def test_nested_titles_in_retrieval_and_attribution(self):
        from biopaper.scope_rules import mask_other_titles
        from biopaper.citation_checks import named_source_conflict
        names = {'1': ['Self-RAG'], '2': ['RAG']}
        evidence = [{'paper_id':'1', 'chunk_id':'x'}]
        claim = {'text':'Self-RAG', 'citations':['x']}
        self.assertFalse(named_source_conflict(claim, evidence, names))
        claim['text'] = 'Self-RAG and RAG'
        self.assertTrue(named_source_conflict(claim, evidence, names))
        self.assertEqual(mask_other_titles(claim['text'], names, '1').strip(), 'Self-RAG and')
        self.assertEqual(mask_other_titles(claim['text'], names, '2').strip(), 'and RAG')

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
