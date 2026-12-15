import unittest
from biopaper.library_views import classification_columns,match_all_labels


class LibraryViews(unittest.TestCase):
    def test_facets_preserve_organ_and_user_categories(self):
        labels={'a':'研究对象 / 肾脏 / 肾类器官','b':'研究方法 / ETV2诱导','c':'我的专题 / 待精读'}
        row=classification_columns(['a','b','c'],labels)
        self.assertEqual(row['研究对象'],'肾脏 / 肾类器官')
        self.assertEqual(row['研究方法'],'ETV2诱导')
        self.assertEqual(row['其他分类'],'我的专题 / 待精读')
        self.assertEqual(row['验证内容'],'—')

    def test_multiple_labels_intersect_instead_of_expanding_scope(self):
        scopes={'kidney':['1','2'],'ETV2':['2','3'],'empty':[]}
        resolve=lambda keys:scopes[keys[0]]
        self.assertEqual(match_all_labels(['1','2','3'],['kidney','ETV2'],resolve),{'2'})
        self.assertEqual(match_all_labels(['1','2','3'],['empty'],resolve),set())
        self.assertEqual(match_all_labels(['1','2'],[],resolve),{'1','2'})


if __name__=='__main__':unittest.main()
