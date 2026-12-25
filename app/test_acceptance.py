"""Isolated FR-01…11 regression with the technical specification's fixed detector."""
import io
import os
import tempfile
import unittest
from pathlib import Path

import av
import docx
import numpy as np

class Acceptance(unittest.TestCase):
    def test_scenario(self):
        with tempfile.TemporaryDirectory() as root:
            os.environ.update(DATA=root,BACKUPS=root+'/copies',DEMO='0',LLM_BASE_URL='')
            for role in ('ENGINEER','ADMIN','MANAGER'):
                os.environ[role+'_PASSWORD']='test-password'
            from core import database, initialize, ROOT, rows
            from worker import process
            from api import app
            from backup import snapshot,restore
            self.assertEqual(ROOT, Path(root))
            initialize()
            client = app.test_client()
            def post(path,code=200,**values):
                res = client.post('/api/'+path,json=values,headers={'X-VDNS':'1'})
                self.assertEqual(res.status_code,code,res.data[:300])
                return res.json
            def login(user):
                post('login',login=user,password='test-password')
            def detail():
                return client.get('/api/surveys/1').json

            self.assertEqual(client.get('/api/home').status_code,401)
            login('engineer')
            post('surveys',name='А',day='2026-01-01')
            post('surveys',building=1,day='2026-02-01')
            post('surveys',name='Б',day='2026-03-01')
            def upload(buf):
                return client.post('/api/surveys/1/video',headers={'X-VDNS':'1'},
                    data={'rate':'1','conf':'0.72','video':(buf,'test.mp4')})
            self.assertEqual(upload(io.BytesIO(b'text')).status_code,400)
            self.assertEqual(detail()['videos'],[])
            stream = io.BytesIO()
            with av.open(stream,'w',format='mp4') as container:
                out = container.add_stream('libx264',rate=30)
                out.codec_context.width,out.codec_context.height = 3840,2160
                out.codec_context.options={'preset':'ultrafast','threads':'4'}
                pixels = np.full((2160,3840,3),120,np.uint8)
                frame = av.VideoFrame.from_ndarray(pixels,format='rgb24')
                for n in range(300):
                    frame.pts=n
                    for packet in out.encode(frame):
                        container.mux(packet)
                for packet in out.encode():
                    container.mux(packet)
            stream.seek(0)
            self.assertEqual(upload(stream).status_code,200)
            job = detail()['videos'][0]
            self.assertEqual((job['width'],job['height'],job['codec']),(3840,2160,'h264'))
            with database(True) as db:
                db.execute("UPDATE videos SET status='error' WHERE id=1")
            post('retry/1')
            post('retry/1',409)
            self.assertEqual(len(detail()['videos']),1)
            class Fake:
                calls = 0
                def predict(self,*args):
                    self.calls+=1
                    return {1:[('chip',.9,100,120,240,260),('gap',.8,600,400,800,520)],
                            2:[('protrusion',.8,420,220,590,355)]}.get(self.calls,[])
            model=Fake()
            process(job,model)
            self.assertEqual(model.calls,10)
            result=detail()
            self.assertEqual([f['ms'] for f in result['frames']],list(range(0,10000,1000)))
            self.assertEqual([m['fid'] for m in result['marks']],[1,1,2])
            self.assertEqual(result['marks'][1]['x2'],800)
            self.assertEqual(client.get('/api/surveys/2').json['videos'],[])
            self.assertEqual(client.get('/api/surveys/3').json['videos'],[])
            post('surveys/1/report',409)
            post('marks',400,fid=3,x1=150,y1=200,x2=250,y2=320)
            post('marks',400,fid=3,kind='chip',x1=150,y1=200,x2=150,y2=320)
            post('review',status='confirmed',ids=[1])
            post('review',status='excluded',ids=[2,3])
            post('marks',fid=3,kind='chip',x1=150,y1=200,x2=250,y2=320)
            post('logout')
            login('engineer')
            self.assertEqual([(m['id'],m['status']) for m in detail()['marks']],[(1,'confirmed'),(4,'pending')])
            post('review',status='confirmed',ids=[4])
            rid=post('surveys/1/report')['id']
            link=f'/api/file/report/{rid}'
            login('manager')
            self.assertEqual(client.get(link).status_code,403)
            login('admin')
            post('admin',id=2,role='manager',name='Руководитель',active=True,rights={'1':'read'})
            post('admin',role='engineer',name='Второй инженер',login='second',password='test-password',rights={'2':'edit'})
            colleague = app.test_client()
            colleague.post('/api/login',json={'login':'second','password':'test-password'},headers={'X-VDNS':'1'})
            self.assertEqual(colleague.get('/api/file/frame/1').status_code,403)
            self.assertEqual([x['id'] for x in colleague.get('/api/home').json['surveys']],[2])
            login('manager')
            post('review',403,status='excluded',ids=[1])
            self.assertEqual(client.get('/api/surveys/2').status_code,403)
            with client.get('/api/file/frame/1') as image:
                self.assertEqual(image.status_code,200)
            with client.get(link) as report:
                doc=docx.Document(io.BytesIO(report.data))
            self.assertEqual(len(doc.inline_shapes),0)
            self.assertEqual([cell.text for cell in doc.tables[1].rows[1].cells],
                             ['Скол блока','2','100 %','2'])
            self.assertEqual([row.cells[1].text for row in doc.tables[1].rows[2:]],['0','0'])
            self.assertNotIn('test.mp4',' '.join(p.text for p in doc.paragraphs))
            login('engineer')
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor() as pool:
                def second_upload():
                    with (ROOT/job['path']).open('rb') as src:
                        return colleague.post('/api/surveys/2/video',headers={'X-VDNS':'1'},
                            data={'rate':'1','conf':'0.72','video':(src,'second.mp4')})
                task=pool.submit(second_upload)
                post('marks',fid=3,kind='gap',x1=0,y1=0,x2=1,y2=1)
                self.assertEqual(task.result().status_code,200)
            self.assertEqual(len(detail()['videos']),1)
            self.assertEqual(len(colleague.get('/api/surveys/2').json['videos']),1)
            self.assertEqual(client.get(link).status_code,404)
            snapshot()
            restore(next(ROOT.glob('copies/*.tar')),ROOT/'restored')

if __name__=='__main__':
    unittest.main()
