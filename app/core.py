import hashlib
import os
import shutil
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import date
from pathlib import Path

import av
from werkzeug.security import generate_password_hash

ROOT = Path(os.getenv('DATA', '/data'))
BACKUPS = Path(os.getenv('BACKUPS', '/backups'))
MODEL = Path(os.getenv('MODEL', '/model/YOLO26s-P2.pt'))
DEMO = os.getenv('DEMO') == '1'
LABELS = {'chip': 'Скол блока', 'gap': 'Пустошовка или нехватка раствора', 'protrusion': 'Избыток раствора'}
ROLES = {'engineer': 'Инженер', 'manager': 'Руководитель', 'admin': 'Администратор'}
SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
 id INTEGER PRIMARY KEY, login TEXT UNIQUE NOT NULL, password TEXT, name TEXT, role TEXT, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, uid INTEGER REFERENCES users, expires REAL);
CREATE TABLE IF NOT EXISTS buildings(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS surveys(
 id INTEGER PRIMARY KEY, building INTEGER REFERENCES buildings, day TEXT, owner INTEGER REFERENCES users,
 revision INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS rights(
 uid INTEGER REFERENCES users, sid INTEGER REFERENCES surveys, edit INTEGER, PRIMARY KEY(uid,sid));
CREATE TABLE IF NOT EXISTS videos(
 id INTEGER PRIMARY KEY, sid INTEGER REFERENCES surveys, name TEXT, path TEXT UNIQUE, codec TEXT,
 width INTEGER,height INTEGER,duration REAL, fps REAL, bytes INTEGER, uploaded REAL,
 rate INTEGER, conf REAL, size INTEGER, model TEXT, status TEXT DEFAULT 'queued',
 progress INTEGER DEFAULT 0, error TEXT, queued REAL, started REAL, finished REAL);
CREATE TABLE IF NOT EXISTS frames(
 id INTEGER PRIMARY KEY, vid INTEGER REFERENCES videos, ms INTEGER, path TEXT, UNIQUE(vid,ms));
CREATE TABLE IF NOT EXISTS marks(
 id INTEGER PRIMARY KEY, fid INTEGER REFERENCES frames, kind TEXT, score REAL,
 x1 INTEGER, y1 INTEGER, x2 INTEGER, y2 INTEGER, status TEXT DEFAULT 'pending',
 CHECK(x1>=0 AND y1>=0 AND x2>x1 AND y2>y1));
CREATE INDEX IF NOT EXISTS marks_frame ON marks(fid);
CREATE TABLE IF NOT EXISTS reports(
 id INTEGER PRIMARY KEY,sid INTEGER REFERENCES surveys,revision INTEGER,created REAL,path TEXT);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, created REAL, login TEXT, event TEXT);
"""

@contextmanager
def database(write=False):
    db = sqlite3.connect(ROOT/'registry.db', timeout=20)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        with db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
    finally:
        db.close()

def rows(db, sql, *args):
    return [dict(r) for r in db.execute(sql, args)]

def log(db, message, user='Система'):
    db.execute('INSERT INTO audit(created,login,event) VALUES(?,?,?)', (time.time(),user,message))

def profile():
    return int(os.getenv('IMGSZ','2560')), float(os.getenv('CONF','0.72'))

def version():
    with MODEL.open('rb') as fp:
        return MODEL.name + ' @' + hashlib.file_digest(fp,'sha256').hexdigest()[:12]

def inspect_video(path, name):
    if Path(name).suffix.lower() not in ('.mov','.mp4'):
        raise ValueError('Выберите видео MP4 или MOV.')
    try:
        with av.open(str(path),format='mov', options={'protocol_whitelist':'file'}) as src:
            if not src.streams.video:
                raise ValueError
            s = src.streams.video[0]
            frame = next(src.decode(s))
            duration = float(s.duration*s.time_base if s.duration else src.duration/av.time_base)
            if duration <= 0 or min(frame.width, frame.height)<2:
                raise ValueError
            return s.codec_context.name, frame.width, frame.height, duration, float(s.average_rate or 0)
    except Exception as exc:
        raise ValueError('Не удалось декодировать видеодорожку MP4/MOV. Проверьте формат и целостность файла.') from exc

def register(db,sid,name,path,rate,conf):
    uploaded = time.time()
    meta = inspect_video(path,name)
    vid = db.execute("""INSERT INTO videos(sid,name,path,codec,width,height,duration,fps,bytes,
          uploaded,rate,conf,size,model,queued) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
          (sid,name,path.name,*meta,path.stat().st_size,uploaded,rate,conf,profile()[0],version(),time.time())).lastrowid
    db.execute('UPDATE surveys SET revision=revision+1 WHERE id=?',(sid,))
    return vid

def initialize():
    ROOT.mkdir(parents=True,exist_ok=True)
    BACKUPS.mkdir(parents=True,exist_ok=True)
    with database() as db:
        db.executescript('PRAGMA journal_mode=WAL;'+SCHEMA)
    with database(True) as db:
        if db.execute('SELECT 1 FROM users').fetchone():
            return
        for role,name in zip(ROLES,['Алексей Волков','Мария Крылова','Администратор']):
            pwd = os.environ[role.upper()+'_PASSWORD']
            if not DEMO and (pwd.endswith('-demo') or len(pwd)<10):
                raise RuntimeError('Задайте свои пароли в .env до первого запуска.')
            db.execute('INSERT INTO users(login,password,name,role) VALUES(?,?,?,?)',
                       (role,generate_password_hash(pwd),name,role))
        if DEMO:
            db.execute("INSERT INTO buildings(name) VALUES('ЖК «Северный парк» · Корпус 1')")
            db.execute('INSERT INTO surveys(building,day,owner) VALUES(1,?,1)',(date.today().isoformat(),))
            db.executemany('INSERT INTO rights VALUES(?,1,?)',[(1,1),(2,0)])
            source = Path('/video/0272.MOV')
            if source.is_file():
                path = ROOT/(uuid.uuid4().hex+'.mov')
                shutil.copyfile(source,path)
                register(db,1,source.name,path,5,profile()[1])
