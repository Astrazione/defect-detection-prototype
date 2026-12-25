import os
import unittest
from unittest.mock import patch
from werkzeug.exceptions import BadGateway, ServiceUnavailable


class SummaryTest(unittest.TestCase):
    def test_intervals(self):
        from report import timeline, valid_focus
        frames=[dict(vid=vid,ms=ms,marks=count,kinds=min(count,2),name='x',duration=3,rate=1)
                for vid,ms,count in [(1,0,0),(1,1000,4),(1,2000,8),(2,0,1),(2,1000,1)]]
        a=timeline(frames)
        self.assertEqual((a['mixed'],a['peak'],a['average']),(2,8,2.8))
        self.assertEqual([w['vid'] for w in a['top']],[1,2])
        first=a['top'][0]
        self.assertEqual(first['peak_ms'],1000)
        self.assertTrue(valid_focus('0–2 с, 2 против 2,8',first,a['average']))
        self.assertFalse(valid_focus('0–2 с, 2,8 против 2',first,a['average']))
        self.assertEqual(timeline([])['top'],[])

    def setUp(self):
        self.env = patch.dict(os.environ, LLM_BASE_URL='http://vllm:8000/v1', LLM_MODEL='demo')
        self.env.start()
        self.addCleanup(self.env.stop)
        self.stats = dict(videos=1,frames=64,affected=60,total=248,classes=[
            dict(label='Пустошовка',marks=217,share=87.5,frames=60),
            dict(label='Избыток раствора',marks=31,share=12.5,frames=28)])

    @patch('requests.post')
    def test_local_generation(self,post):
        from report import summary
        msg='На 60 из 64 кадров подтверждено 248 отметок. На пустошовку приходится 87,5 % отметок.'
        post.return_value.json.return_value={'choices':[{'message':{'content':msg}}]}
        self.assertEqual(summary(self.stats),msg)
        self.assertEqual(post.call_args.args[0],'http://vllm:8000/v1/chat/completions')
        prompt=post.call_args.kwargs['json']['messages'][1]['content']
        self.assertIn('87,5 %',prompt)
        self.assertIn('12,5 %',prompt)
        self.assertNotIn('MOV',prompt)

    @patch('requests.post')
    def test_unexpected_number(self,post):
        from report import summary
        post.return_value.json.return_value={'choices':[{'message':{'content':'Нашлось 333 отметки.'}}]}
        with self.assertRaises(BadGateway):
            summary(self.stats)

    @patch('requests.post')
    def test_model_unavailable(self,post):
        import requests
        from report import summary
        post.side_effect=requests.Timeout()
        with self.assertRaises(ServiceUnavailable):
            summary(self.stats)
