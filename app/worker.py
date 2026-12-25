import shutil
import time
import traceback
import threading
import cv2
from core import ROOT, database, rows, log, version
from detection import Detector, samples

def process(job,detector):
    vid = job['id']
    folder = ROOT/f'frames-{vid}'
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir()
    results = []
    if job['model'] != version():
        raise RuntimeError('Версия модели изменилась')
    cv2.setNumThreads(2)
    for ms, image in samples(ROOT/job['path'],job['rate']):
        if image.shape[:2] != (job['height'],job['width']):
            raise ValueError('Разрешение изменилось')
        marks = list(detector.predict(image,job['size'],job['conf']))
        path = folder/f'{ms}.jpg'
        if not cv2.imwrite(str(path),image,[cv2.IMWRITE_JPEG_QUALITY,92]):
            raise IOError('Ошибка записи кадра')
        results.append((ms,str(path.relative_to(ROOT)),marks))
        if len(results)%3 == 1:
            with database(True) as db:
                db.execute('UPDATE videos SET progress=? WHERE id=?',
                           (min(99,int(ms/job['duration']/10)),vid))
    with database(True) as db:
        for ms,path,marks in results:
            fid = db.execute('INSERT INTO frames(vid,ms,path) VALUES(?,?,?)',(vid,ms,path)).lastrowid
            db.executemany('INSERT INTO marks(fid,kind,score,x1,y1,x2,y2) VALUES(?,?,?,?,?,?,?)',
                           ((fid,*m) for m in marks))
        db.execute("UPDATE videos SET status='done',progress=100,finished=? WHERE id=?",(time.time(),vid))
        log(db,f'Видео №{vid} обработано, кадров {len(results)}, отметок {sum(len(m) for _,_,m in results)}')

def run():
    with database(True) as db:
        if db.execute("""UPDATE videos SET status='error',error='Обработка прервана. Запустите повторно.'
                         WHERE status='running'""").rowcount:
            log(db,'Ошибка — обработчик был перезапущен во время анализа')
    detector = None
    while True:
        with database(True) as db:
            queue = rows(db,"SELECT * FROM videos WHERE status='queued' ORDER BY queued LIMIT 1")
            if queue:
                job = queue[0]
                db.execute("UPDATE videos SET status='running',started=? WHERE id=?",(time.time(),job['id']))
        if not queue:
            time.sleep(1)
            continue
        try:
            detector = detector or Detector()
            process(job,detector)
        except Exception as exc:
            traceback.print_exc()
            detector = None
            with database(True) as db:
                db.execute("UPDATE videos SET status='error',error=?,finished=? WHERE id=?",
                           ('Сбой анализа. Проверьте видео, модель и место на диске.',time.time(),job['id']))
                log(db,f"Ошибка видео №{job['id']} — {exc}")

if __name__ == '__main__':
    from backup import schedule
    threading.Thread(target=schedule,daemon=True).start()
    run()
