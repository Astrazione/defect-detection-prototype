import hashlib
import os
import secrets
import shutil
import sqlite3
import time
import uuid
from io import BytesIO
from functools import lru_cache
from PIL import Image
from datetime import date
from pathlib import Path

from flask import Flask, abort, g, jsonify, request, send_file
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash, generate_password_hash

from core import ROOT, BACKUPS, DEMO, LABELS, ROLES, database, log, profile, register, rows, version
from report import document, insights, model_name, statistics, summary

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 8*1024**3

@app.errorhandler(Exception)
def error(exc):
    if isinstance(exc, HTTPException):
        msg = {401:'Войдите в систему.',403:'Недостаточно прав.',404:'Запись не найдена.',
               413:'Файл больше 8 ГБ.'}.get(exc.code,'Проверьте введённые данные.')
        return jsonify(error=exc.description if not exc.description.isascii() else msg),exc.code
    if isinstance(exc,sqlite3.IntegrityError):
        return jsonify(error='Такая запись уже существует или связанный объект недоступен.'),409
    app.logger.exception('Ошибка сервера')
    return jsonify(error='Ошибка сервера. Обратитесь к администратору.'),500

def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()

@app.before_request
def authorize():
    if request.method=='POST' and request.headers.get('X-VDNS')!='1':
        abort(403)
    if request.path.startswith('/api/') and request.endpoint not in ('login','config'):
        g.token = digest(request.cookies.get('session',''))
        with database() as db:
            data = rows(db,"""SELECT u.id,u.name,u.role,u.login FROM sessions s JOIN users u ON u.id=s.uid
                            WHERE token=? AND expires>? AND active=1""",g.token,time.time())
            if not data:
                abort(401)
            g.user = data[0]

@app.after_request
def secure(response):
    response.headers['Cache-Control']='private, no-store'
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['Content-Security-Policy']="default-src 'self'; object-src 'none'; frame-ancestors 'none'; style-src 'self' 'unsafe-inline'"
    return response

def data():
    body = request.get_json()
    if not isinstance(body,dict):
        abort(400)
    return body

def field(key,limit=120):
    s = data().get(key)
    if not isinstance(s,str) or not s.strip() or len(s)>limit or not s.isprintable():
        abort(400)
    return s.strip()

def role(expected):
    if g.user['role']!=expected:
        abort(403)

def access(db,sid,edit=False):
    grant = db.execute("""SELECT r.edit,u.role FROM rights r JOIN users u ON u.id=r.uid
                       WHERE sid=? AND uid=? AND active=1""",(sid,g.user['id'])).fetchone()
    if not grant or grant['role']=='admin' or (edit and (grant['role']!='engineer' or not grant['edit'])):
        abort(403)

@app.get('/')
def index():
    return app.send_static_file('index.html')

@app.get('/health')
def health():
    return {'ok':True}

@app.get('/api/config')
def config():
    return dict(demo=DEMO,session=bool(request.cookies.get('session')),roles=ROLES,labels=LABELS,conf=profile()[1],size=profile()[0],
                llm=model_name())

@app.post('/api/login')
def login():
    name,pwd = field('login'),field('password',256)
    with database() as db:
        user = db.execute('SELECT * FROM users WHERE login=? AND active=1',(name,)).fetchone()
    if not user or not check_password_hash(user['password'],pwd):
        with database(True) as db:
            log(db,'Неудачная попытка входа',name)
        abort(401,'Неверный логин или пароль.')
    token = secrets.token_urlsafe(32)
    with database(True) as db:
        db.execute('DELETE FROM sessions WHERE expires<=?',(time.time(),))
        db.execute('INSERT INTO sessions VALUES(?,?,?)',(digest(token),user['id'],time.time()+43200))
        log(db,'Вход в систему',name)
    res = jsonify(ok=True)
    res.set_cookie('session',token,secure=True,httponly=True,samesite='Strict')
    return res

@app.post('/api/logout')
def logout():
    with database(True) as db:
        db.execute('DELETE FROM sessions WHERE token=?',(g.token,))
    res = jsonify(ok=True)
    res.delete_cookie('session')
    return res

@app.get('/api/home')
def home():
    with database() as db:
        surveys = rows(db,"""SELECT s.*,b.name,u.name author,r.edit,
            (SELECT count(*) FROM videos WHERE sid=s.id) videos,
            (SELECT count(*) FROM videos WHERE sid=s.id AND status!='done') unfinished,
            (SELECT max(id) FROM reports WHERE sid=s.id AND revision=s.revision) report
            FROM surveys s JOIN buildings b ON s.building=b.id JOIN users u ON u.id=s.owner
            JOIN rights r ON s.id=r.sid WHERE r.uid=? ORDER BY day DESC,s.id DESC""",g.user['id'])
        return dict(user=g.user,surveys=surveys)

@app.post('/api/surveys')
def create():
    role('engineer')
    try:
        day = date.fromisoformat(field('day')).isoformat()
    except ValueError:
        abort(400,'Укажите дату обследования.')
    with database(True) as db:
        bid = data().get('building')
        if bid:
            if type(bid)!=int or not db.execute("""SELECT 1 FROM surveys JOIN rights ON sid=id
                         WHERE building=? AND uid=?""",(bid,g.user['id'])).fetchone():
                abort(403)
        else:
            bid = db.execute('INSERT INTO buildings(name) VALUES(?)',(field('name'),)).lastrowid
        sid = db.execute('INSERT INTO surveys(building,day,owner) VALUES(?,?,?)',(bid,day,g.user['id'])).lastrowid
        db.execute('INSERT INTO rights VALUES(?,?,1)',(g.user['id'],sid))
        log(db,f'Создано обследование №{sid}',g.user['login'])
    return dict(id=sid)

def marks(db,sid):
    return rows(db,"""SELECT m.*,f.ms,f.vid,f.path,v.name FROM marks m JOIN frames f ON m.fid=f.id
             JOIN videos v ON v.id=f.vid WHERE v.sid=? AND m.status!='excluded' ORDER BY v.id,f.ms,m.id""",sid)

@app.get('/api/surveys/<int:sid>')
def detail(sid):
    with database() as db:
        access(db,sid)
        videos = rows(db,'SELECT * FROM videos WHERE sid=? ORDER BY id',sid)
        frames = rows(db,"""SELECT f.id,vid,ms FROM frames f JOIN videos v ON f.vid=v.id
                         WHERE sid=? ORDER BY vid,ms""",sid)
        return dict(videos=videos,frames=frames,marks=marks(db,sid))

@app.post('/api/surveys/<int:sid>/video')
def upload(sid):
    with database() as db:
        access(db,sid,True)
    try:
        rate,conf = int(request.form['rate']),float(request.form['conf'])
        if rate not in (1,2,5) or not .01<=conf<=.99:
            raise ValueError
    except ValueError:
        abort(400,'Проверьте частоту и порог уверенности.')
    src = request.files.get('video')
    if not src or not src.filename.isprintable() or len(src.filename)>255:
        abort(400,'Выберите файл с корректным именем.')
    name = Path(src.filename).name
    path = ROOT/(uuid.uuid4().hex+('.mov' if name.lower().endswith('.mov') else '.mp4'))
    try:
        src.save(path)
        with database(True) as db:
            access(db,sid,True)
            vid = register(db,sid,name,path,rate,conf)
            log(db,f'Обследование №{sid}, загружено видео №{vid}',g.user['login'])
    except Exception as exc:
        path.unlink(missing_ok=True)
        if isinstance(exc,ValueError):
            abort(400,str(exc))
        raise
    return dict(id=vid)

def find(db,sql,key):
    row = db.execute(sql,(key,)).fetchone()
    if not row:
        abort(404)
    return row

@app.post('/api/retry/<int:vid>')
def retry(vid):
    with database(True) as db:
        v = find(db,'SELECT * FROM videos WHERE id=?',vid)
        access(db,v['sid'],True)
        if v['status']!='error':
            abort(409,'Повтор доступен после ошибки.')
        db.execute("""UPDATE videos SET status='queued',queued=?,model=?,error=NULL,
                       progress=0,started=NULL,finished=NULL WHERE id=?""",(time.time(),version(),vid))
    return dict(ok=True)

@lru_cache(maxsize=256)
def preview(path):
    with Image.open(ROOT/path) as im:
        im.draft('RGB',(240,135))
        im.thumbnail((240,135))
        out = BytesIO()
        im.save(out,'JPEG')
        return out.getvalue()

@app.get('/api/file/<kind>/<int:key>')
def file(kind,key):
    queries = {'frame':'SELECT f.path,v.sid FROM frames f JOIN videos v ON f.vid=v.id WHERE f.id=?',
               'video':'SELECT * FROM videos WHERE id=?',
               'report':"""SELECT r.* FROM reports r JOIN surveys s ON s.id=r.sid
                           WHERE r.revision=s.revision AND r.id=?"""}
    if kind not in queries:
        abort(404)
    with database() as db:
        obj = find(db,queries[kind],key)
        access(db,obj['sid'])
        if kind=='frame' and 'thumb' in request.args:
            return send_file(BytesIO(preview(obj['path'])),mimetype='image/jpeg')
        name = obj['name'] if kind=='video' else f"Обследование-{obj['sid']}.docx" if kind=='report' else f'{key}.jpg'
        return send_file(ROOT/obj['path'],as_attachment=kind=='report' or 'download' in request.args,download_name=name)

@app.post('/api/marks')
def add():
    body = data()
    kind = field('kind')
    if kind not in LABELS or type(body.get('fid'))!=int:
        abort(400,'Выберите класс дефекта и кадр.')
    box = [body.get(k) for k in ('x1','y1','x2','y2')]
    with database(True) as db:
        v = find(db,'SELECT v.* FROM videos v JOIN frames f ON f.vid=v.id WHERE f.id=?',body['fid'])
        access(db,v['sid'],True)
        if not (all(type(x)==int for x in box) and 0<=box[0]<box[2]<=v['width'] and 0<=box[1]<box[3]<=v['height']):
            abort(400,'Нужна рамка ненулевой площади в пределах кадра.')
        mid = db.execute('INSERT INTO marks(fid,kind,x1,y1,x2,y2) VALUES(?,?,?,?,?,?)',(body['fid'],kind,*box)).lastrowid
        db.execute('UPDATE surveys SET revision=revision+1 WHERE id=?',(v['sid'],))
        log(db,f'Добавлена отметка №{mid}',g.user['login'])
    return dict(id=mid)

@app.post('/api/review')
def review():
    ids,status = data().get('ids'),field('status')
    if status not in ('confirmed','excluded','pending') or not isinstance(ids,list) or not ids or len(ids)>5000:
        abort(400)
    with database(True) as db:
        for mid in ids:
            if type(mid)!=int:
                abort(400)
            m = find(db,"""SELECT sid,m.status FROM marks m JOIN frames f ON f.id=m.fid
                    JOIN videos v ON v.id=f.vid WHERE m.id=?""",mid)
            access(db,m['sid'],True)
            if m['status']=='excluded' or (len(ids)>1 and m['status']!='pending'):
                abort(409,'Список изменился. Обновите страницу.')
            db.execute('UPDATE marks SET status=? WHERE id=?',(status,mid))
            db.execute('UPDATE surveys SET revision=revision+1 WHERE id=?',(m['sid'],))
            log(db,f"Отметка №{mid} — "+{'confirmed':'Подтверждён','excluded':'Исключён','pending':'На проверке'}[status],g.user['login'])
    return dict(ok=True)

@app.post('/api/surveys/<int:sid>/report')
def report(sid):
    with database() as db:
        access(db,sid,True)
        survey = find(db,'SELECT s.*,b.name FROM surveys s JOIN buildings b ON b.id=s.building WHERE s.id=?',sid)
        stats = statistics(db,sid)
    use_model = data().get('summary',bool(model_name()))
    if type(use_model) is not bool:
        abort(400)
    narrative = summary(stats) if use_model else ''
    analysis = insights(stats) if use_model else []
    path = ROOT/(uuid.uuid4().hex+'.docx')
    try:
        document(path,survey,stats,g.user['name'],narrative,analysis)
        with database(True) as db:
            access(db,sid,True)
            if find(db,'SELECT revision FROM surveys WHERE id=?',sid)[0]!=survey['revision']:
                abort(409,'Обследование изменилось. Повторите формирование.')
            rid = db.execute('INSERT INTO reports(sid,revision,created,path) VALUES(?,?,?,?)',
                        (sid,survey['revision'],time.time(),path.name)).lastrowid
            log(db,f'Сводный отчёт №{rid} по обследованию №{sid} · '+(model_name() if use_model else 'без модели'),g.user['login'])
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return dict(id=rid,summary=narrative,analysis=analysis,windows=stats['analysis']['top'])

@app.get('/api/admin')
def admin():
    role('admin')
    with database() as db:
        return dict(users=rows(db,'SELECT id,login,name,role,active FROM users'),
            surveys=rows(db,'SELECT s.id,s.day,b.name FROM surveys s JOIN buildings b ON b.id=s.building'),
            rights=rows(db,'SELECT * FROM rights'),events=rows(db,'SELECT * FROM audit ORDER BY id DESC LIMIT 300'),
            backups=sorted(p.name for p in BACKUPS.glob('*.tar'))[-10:],
            jobs=rows(db,"SELECT id,sid,status,progress,error FROM videos ORDER BY id DESC"),free=shutil.disk_usage(ROOT).free)

@app.post('/api/admin')
def save_user():
    role('admin')
    body = data()
    uid,r,name = body.get('id'),field('role'),field('name')
    if r not in ROLES or uid==g.user['id'] or (uid is not None and type(uid)!=int):
        abort(400)
    password = field('password',256) if body.get('password') else ''
    if (not uid or password) and len(password)<8:
        abort(400,'Минимальная длина пароля — 8 символов.')
    with database(True) as db:
        if uid:
            find(db,'SELECT id FROM users WHERE id=?',uid)
            db.execute('UPDATE users SET name=?,role=?,active=? WHERE id=?',(name,r,bool(body.get('active')),uid))
            db.execute('DELETE FROM sessions WHERE uid=?',(uid,))
            db.execute('DELETE FROM rights WHERE uid=?',(uid,))
        else:
            uid = db.execute('INSERT INTO users(login,role,name) VALUES(?,?,?)',(field('login'),r,name)).lastrowid
        if password:
            db.execute('UPDATE users SET password=? WHERE id=?',(generate_password_hash(password),uid))
        if r!='admin':
            for sid,mode in body.get('rights',{}).items():
                if mode in ('read','edit'):
                    db.execute('INSERT INTO rights VALUES(?,?,?)',(uid,sid,r=='engineer' and mode=='edit'))
        log(db,f'Права пользователя №{uid} изменены. Роль — {ROLES[r]}, доступ — {body.get("rights",{})}',g.user['login'])
    return dict(ok=True)
