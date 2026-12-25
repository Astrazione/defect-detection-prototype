import unittest

class Evaluation(unittest.TestCase):
    def test_duplicates_threshold_and_class(self):
        from evaluate import match
        result=match([['chip',0,0,100,100],['gap',0,0,100,100]],
                     [('chip',.95,0,0,50,100),('chip',.9,0,0,100,100),('protrusion',.9,0,0,100,100)])
        self.assertEqual(result['chip'],{'TP':1,'FP':1})
        self.assertEqual(result['gap'],{'FN':1})
        self.assertEqual(result['protrusion'],{'FP':1})

    def test_confidence_order(self):
        from evaluate import match
        result=match([['chip',0,0,100,100],['chip',25,0,125,100]],
                     [('chip',.81,10,0,110,100),('chip',.82,0,0,55,100)])
        self.assertEqual(result['chip'],{'TP':2})
