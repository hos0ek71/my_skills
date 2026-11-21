import importlib.util
import pathlib
import unittest
P=pathlib.Path(__file__).resolve().parents[1]/'scripts'/'score.py'
class ScoringTests(unittest.TestCase):
    def setUp(self):
        spec=importlib.util.spec_from_file_location('score',P)
        self.m=importlib.util.module_from_spec(spec); spec.loader.exec_module(self.m)
    def test_missing_is_not_zero(self):
        self.assertIsNone(self.m.calculate({})['total'])
        self.assertEqual(self.m.calculate({'job':0,'fit':0})['total'],0)
    def test_reviews_cannot_shift_over_twelve(self):
        before=self.m.calculate({'job':5,'fit':5})
        after=self.m.calculate({'job':5,'fit':5,'review_work':0,'review_growth':0,'review_rating':0})
        self.assertEqual(before['total']-after['total'],12)
        self.assertEqual(before['coverage'],50)
        self.assertEqual(after['coverage'],62)
    def test_penalty_after_normalization_and_floor(self):
        self.assertEqual(self.m.calculate({'job':5},10)['total'],90)
        self.assertEqual(self.m.calculate({'job':0},10)['total'],0)
    def test_invalid_scores_rejected(self):
        for value in [-1,6,float('nan'),True]:
            with self.assertRaises(ValueError): self.m.calculate({'job':value})
        with self.assertRaises(ValueError): self.m.calculate({'unknown':5})
if __name__=='__main__': unittest.main()
