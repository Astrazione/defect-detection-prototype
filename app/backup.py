"""Snapshots of committed data. Videos, reports and completed frames are immutable."""
import sqlite3
import time
import tempfile
import tarfile
import traceback
from pathlib import Path
from core import database, ROOT, BACKUPS, log

def files(db):
    return [r[0] for r in db.execute('SELECT path FROM videos UNION ALL SELECT path FROM frames UNION ALL SELECT path FROM reports')]

def check(db):
    if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or db.execute('PRAGMA foreign_key_check').fetchone():
        raise ValueError('Нарушена целостность БД')

def snapshot():
    target = BACKUPS/time.strftime('%Y%m%d-%H%M%S.tar')
    tmp = target.with_suffix('.part')
    with tempfile.TemporaryDirectory() as work:
        path = Path(work)/'registry.db'
        with sqlite3.connect(path) as copy, database() as db:
            db.backup(copy)
            copy.execute('DELETE FROM sessions')
            copy.commit()
            check(copy)
            names = files(copy)
        copy.close()
        with tarfile.open(tmp,'w') as out:
            out.add(path,'registry.db')
            for name in names:
                out.add(ROOT/name,name)
    tmp.replace(target)
    with database(True) as db:
        log(db,'Создана копия '+target.name)

def restore(archive, dest):
    if dest.exists() and any(dest.iterdir()):
        raise ValueError('Нужен пустой каталог')
    with tarfile.open(archive) as src:
        src.extractall(dest,filter='data')
    with sqlite3.connect(dest/'registry.db') as db:
        check(db)
        for path in files(db):
            if not (dest/path).stat().st_size:
                raise ValueError(path)
    print('База и файлы восстановлены')

def schedule():
    while True:
        try:
            latest = max((p.stat().st_mtime for p in BACKUPS.glob('*.tar')),default=0)
            if time.time()-latest >= 86400:
                snapshot()
        except Exception as exc:
            traceback.print_exc()
            with database(True) as db:
                log(db,f'Ошибка резервного копирования — {exc}')
        time.sleep(300)

if __name__=='__main__':
    import sys
    if len(sys.argv)==1:
        snapshot()
    else:
        restore(Path(sys.argv[1]),Path(sys.argv[2]))
