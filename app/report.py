"""Compact survey reports. Only aggregate values leave the web service."""
from datetime import datetime
import os
import re

import requests
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from flask import abort

from core import LABELS, rows


def timeline(frames):
    """Compare non-overlapping two-second windows, retaining empty frames."""
    windows = {}
    mixed = total = peak = 0
    for f in frames:
        start = f['ms']//2000*2000
        w = windows.setdefault((f['vid'],start),dict(
            vid=f['vid'],name=f['name'],start=start,end=min(start+2000,round(1000*f['duration'])),
            frames=0,marks=0,peak=0,peak_ms=f['ms'],rate=f['rate']))
        w['frames']+=1
        w['marks']+=f['marks']
        total+=f['marks']
        mixed+=f['kinds']>1
        if f['marks']>w['peak']:
            w.update(peak=f['marks'],peak_ms=f['ms'])
        peak=max(peak,f['marks'])
    eligible=[w for w in windows.values() if w['marks'] and w['frames']>=w['rate']*2]
    if not eligible:
        eligible=[w for w in windows.values() if w['marks']]
    top=sorted(eligible,key=lambda w:-w['marks']/w['frames'])[:3]
    for w in top:
        w['average']=round(w['marks']/w['frames'],2)
    return dict(mixed=mixed,peak=peak,average=round(total/max(1,len(frames)),2),top=top)


def decimal(value):
    return f'{value:g}'.replace('.',',')


def interval(w):
    def sec(ms):
        return f'{ms/1000:.3f}'.rstrip('0').rstrip('.').replace('.',',')
    return f"{sec(w['start'])}–{sec(w['end'])} с"


def statistics(db, sid):
    videos = rows(db, 'SELECT status FROM videos WHERE sid=?',sid)
    if not videos or any(v['status']!='done' for v in videos):
        abort(409,'Сначала завершите обработку видео.')
    overview = db.execute("""
        SELECT count(DISTINCT f.id) frames,
               count(DISTINCT CASE WHEN m.status='confirmed' THEN f.id END) affected,
               count(CASE WHEN m.status='pending' THEN 1 END) pending
        FROM videos v JOIN frames f ON f.vid=v.id LEFT JOIN marks m ON m.fid=f.id
        WHERE v.sid=?""",(sid,)).fetchone()
    if overview['pending']:
        abort(409,'Остались отметки на проверке. Подтвердите или исключите каждую.')
    groups = rows(db, """
        SELECT m.kind, count(*) marks, count(DISTINCT m.fid) frames
        FROM marks m JOIN frames f ON f.id=m.fid JOIN videos v ON v.id=f.vid
        WHERE v.sid=? AND m.status='confirmed' GROUP BY m.kind""",sid)
    total = sum(g['marks'] for g in groups)
    counts = {g['kind']:g for g in groups}
    classes = []
    for kind,label in LABELS.items():
        row = counts.get(kind,{'marks':0,'frames':0})
        classes.append(dict(label=label, marks=row['marks'], frames=row['frames'],
                            share=round(100*row['marks']/total,1) if total else None))
    frames=rows(db,"""SELECT f.vid,f.ms,v.name,v.duration,v.rate,count(m.id) marks,
                         count(DISTINCT m.kind) kinds
                      FROM frames f JOIN videos v ON f.vid=v.id
                      LEFT JOIN marks m ON m.fid=f.id AND m.status='confirmed'
                      WHERE v.sid=? GROUP BY f.id ORDER BY f.vid,f.ms""",sid)
    return dict(videos=len(videos),frames=overview['frames'],affected=overview['affected'],
                analysis=timeline(frames),
                total=total,classes=sorted(classes,key=lambda x:-x['marks']))


def model_name():
    return os.getenv('LLM_MODEL') if os.getenv('LLM_BASE_URL') else None


def percent(value):
    return '—' if value is None else f'{value:g}'.replace('.',',')+' %'


def summary(stats):
    if not model_name():
        abort(503,'Укажите адрес и имя языковой модели или снимите флажок резюме.')
    facts = [f"Кадров всего {stats['frames']}. С отметками {stats['affected']}. Подтверждено {stats['total']}."]
    for row in stats['classes']:
        if row['marks']:
            facts.append(f"{row['label']} {percent(row['share'])}.")
    prompt = """Ты редактор технических отчётов. По сводке инженера напиши связный абзац из двух коротких предложений для руководителя. Пиши по-русски, активным залогом. Никаких списков, заголовков, рекомендаций и выводов о состоянии здания. Считаются отметки на кадрах, не уникальные дефекты.
Структура первого предложения — «На X из Y кадров инженер подтвердил Z отметок.» Согласуй слова с числами. Во втором предложении укажи для каждого ненулевого класса долю в процентах без абсолютных чисел, используй конструкцию «На ... приходится ... % отметок, на ... — ... %.». Не округляй и не придумывай числа. Если отметок нет, напиши одно предложение об отсутствии подтверждённых отметок на изученных кадрах."""
    if not stats['total']:
        prompt = ('Напиши одно предложение на русском языке об отсутствии подтверждённых отметок. '
                  'Начни с «При проверке», укажи число просмотренных кадров. Без выводов о здании.')
    elif len(facts)==2:
        prompt = ('Кратко изложи данные по-русски в двух предложениях. '
                  'Первое — «На X из Y кадров инженер подтвердил Z отметок». Согласуй слова с числами. '
                  'Во втором укажи, к какому классу относятся все отметки. Без процентов, выводов или заголовков.')
    return generate(prompt,facts)


def insights(stats):
    a=stats['analysis']
    if not a['top']:
        return []
    facts=[f"Кадров с отметками — {stats['affected']}. Из них несколько классов на одном кадре — {a['mixed']}."]
    for c in stats['classes']:
        if c['marks']:
            scope='на всех кадрах с отметками' if c['frames']==stats['affected'] else f"на {c['frames']} кадрах"
            facts.append(f"{c['label']} — {scope}.")
    common=('Пиши по-русски для инженера. Один связный абзац, 2–3 коротких предложения, без заголовка, '
            'разметки и вводных слов. Только факты из запроса. Не вычисляй новые числа, не округляй. '
            'Отметки на кадрах могут повторяться. Не делай выводов о причинах, состоянии здания, '
            'количестве физических дефектов или ремонте. ')
    distribution=generate(common+'Опиши встречаемость классов на кадрах. Начни с названия самого частого класса. '
                          'Укажи, какие классы встречаются вместе, если это следует из данных. Не повторяй одну мысль дважды.',facts)
    w=a['top'][0]
    focus=[f"Фрагмент {interval(w)}. Среднее на этом участке — {decimal(w['average'])} отметок на кадр. "
           f"Среднее по обследованию — {decimal(a['average'])} отметок на кадр."]
    review=generate(common+'Начни словами «Начните просмотр с интервала». Укажи интервал в секундах. '
                    'Далее используй формулировку «На этом участке в среднем X отметок на кадр, по обследованию — Y». '
                    'Не вычитай одно значение из другого. Заверши советом сравнить соседние кадры для поиска повторов.',
                    focus,validate_numbers=False)
    if not valid_focus(review,w,a['average']):
        review=(f"Начните с фрагмента {interval(w)}. Здесь среднее число отметок на кадр — "
                f"{decimal(w['average'])}, по обследованию — {decimal(a['average'])}. "
                'Сравните соседние кадры и проверьте, повторяются ли отметки одного участка стены.')
    return [distribution,review]


def valid_focus(text,w,average):
    expected=interval(w)+' '+decimal(w['average'])+' '+decimal(average)
    def sequence(s):
        return [float(n.replace(',','.')) for n in re.findall(r'\d+(?:[.,]\d+)?',s)]
    return sequence(text)==sequence(expected)


def generate(prompt,facts,validate_numbers=True):
    payload = dict(model=model_name(),temperature=0,max_tokens=320,
                   messages=[dict(role='system',content=prompt),dict(role='user',content=' '.join(facts))])
    if os.getenv('LLM_DISABLE_THINKING','1')=='1':
        payload['chat_template_kwargs']={'enable_thinking':False}
    key = os.getenv('LLM_API_KEY')
    headers = {'Authorization':'Bearer '+key} if key else {}
    try:
        response = requests.post(os.environ['LLM_BASE_URL'].rstrip('/')+'/chat/completions',
                                 json=payload,headers=headers,timeout=(5,90))
        response.raise_for_status()
        choice = response.json()['choices'][0]
        text = choice['message']['content']
        if choice.get('finish_reason')=='length' or not isinstance(text,str):
            raise ValueError
        text = re.sub(r'<think>.*?</think>', '', text, flags=re.S)
        text = ' '.join(text.split())
        def numbers(s):
            return {n.replace(',','.') for n in re.findall(r'\d+(?:[.,]\d+)?',s)}
        if (not re.search('[а-яА-Я]',text) or len(text)>650 or '<think>' in text
                or (validate_numbers and numbers(text)-numbers(' '.join(facts)))):
            abort(502,'В ответе модели лишние числа или некорректный текст. Повторите запрос или отключите резюме.')
        return text
    except (requests.RequestException,ValueError,KeyError,TypeError,IndexError):
        abort(503,'Модель пока недоступна или ответ неполный. Повторите позже или снимите флажок резюме.')


INK,BLUE,GRAY = '172949','2459BF','52647E'


def write(p,text,size=11,bold=False,color=INK):
    run = p.add_run(str(text))
    run.font.name = 'Calibri'
    run.font.size = Pt(size)
    run.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)


def cell_text(cell,text,bg,**style):
    fill=OxmlElement('w:shd')
    fill.set(qn('w:fill'),bg)
    cell._tc.get_or_add_tcPr().append(fill)
    p=cell.paragraphs[0]
    p.paragraph_format.space_before=Pt(6)
    p.paragraph_format.space_after=Pt(6)
    write(p,text,**style)


def document(path,survey,stats,author,narrative,analysis=()):
    doc = Document()
    sec = doc.sections[0]
    sec.page_width,sec.page_height=Cm(21),Cm(29.7)
    sec.left_margin=sec.right_margin=Cm(2)
    sec.top_margin=sec.bottom_margin=Cm(2.3)
    write(sec.header.paragraphs[0],'КОНТУР     /     ОБСЛЕДОВАНИЕ СТЕН',10,True,BLUE)
    write(sec.footer.paragraphs[0],f"Обследование №{survey['id']}     •     Отчёт от {datetime.now():%d.%m.%Y}",9,False,GRAY)
    write(doc.add_paragraph(),survey['name'],22,True)
    day=datetime.fromisoformat(survey['day']).strftime('%d.%m.%Y')
    write(doc.add_paragraph(),f"Обследование №{survey['id']} от {day}     •     Инженер — {author}",11,False,GRAY)
    kpis=doc.add_table(rows=1,cols=3)
    for cell,(value,label) in zip(kpis.rows[0].cells,[
            (stats['videos'],'Видеозаписей'),(stats['frames'],'Кадров обработано'),
            (stats['affected'],'Кадров с отметками')]):
        cell_text(cell,value,'EBF2FF',size=18,bold=True,color=BLUE)
        write(cell.add_paragraph(),label,10,False,GRAY)

    def heading(title):
        p=doc.add_paragraph()
        p.paragraph_format.space_before=Pt(15)
        write(p,title,14,True)

    if narrative:
        heading('Резюме')
        write(doc.add_paragraph(),narrative,12)
    heading(f"Подтверждённые отметки · {stats['total']}")
    table=doc.add_table(rows=1,cols=4)
    table.autofit=False
    widths=[8,3,3,3]
    for col,width in zip(table.columns,widths):
        col.width=Cm(width)
    for cell,width,title in zip(table.rows[0].cells,widths,['Класс','Отметок','Доля','Кадров']):
        cell.width=Cm(width)
        cell_text(cell,title,INK,bold=True,color='FFFFFF')
    for idx,row in enumerate(stats['classes']):
        values=[row['label'],row['marks'],percent(row['share']),row['frames']]
        for cell,width,value in zip(table.add_row().cells,widths,values):
            cell.width=Cm(width)
            cell_text(cell,value,'F0F4FA' if idx%2==0 else 'FAFBFE')
    heading('Как читать результаты')
    write(doc.add_paragraph(),'Доли рассчитаны от всех подтверждённых отметок. Один кадр может содержать отметки разных классов. Один участок стены может повторяться на нескольких кадрах, поэтому число уникальных дефектов по этой таблице определить нельзя.',10,False,GRAY)
    if narrative:
        write(doc.add_paragraph(),f'Резюме подготовлено моделью {model_name()} и требует проверки инженером.',9,False,GRAY)
    if analysis:
        doc.add_page_break()
        write(doc.add_paragraph(),'Анализ видеозаписей',22,True)
        a=stats['analysis']
        write(doc.add_paragraph(),f"Обследование №{survey['id']}     •     {day}",11,False,GRAY)
        heading('Как распределены отметки')
        write(doc.add_paragraph(),analysis[0],12)
        write(doc.add_paragraph(),f"В среднем на кадр — {decimal(a['average'])}     •     Максимум — {a['peak']}     •     Кадров с несколькими классами — {a['mixed']}",10,True,BLUE)
        heading('Фрагменты для повторного просмотра')
        table=doc.add_table(rows=1,cols=5)
        table.autofit=False
        widths=[6,3,2,3,3]
        for col,width in zip(table.columns,widths):
            col.width=Cm(width)
        for cell,width,title in zip(table.rows[0].cells,widths,['Видео','Интервал','Кадры','Отметки','На кадр']):
            cell.width=Cm(width)
            cell_text(cell,title,INK,bold=True,color='FFFFFF',size=10)
        for idx,w in enumerate(a['top']):
            name=w['name'] if len(w['name'])<=32 else w['name'][:28]+'…'
            values=[f"№{w['vid']} · {name}",interval(w),w['frames'],w['marks'],decimal(w['average'])]
            for cell,width,value in zip(table.add_row().cells,widths,values):
                cell.width=Cm(width)
                cell_text(cell,value,'F0F4FA' if idx%2==0 else 'FAFBFE',size=10)
        write(doc.add_paragraph(),'Показаны до трёх двухсекундных интервалов с наибольшим средним числом отметок на кадр. Неполные интервалы учитываются только при отсутствии полных с отметками.',10,False,GRAY)
        heading('С чего начать проверку')
        write(doc.add_paragraph(),analysis[1],12)
        write(doc.add_paragraph(),'Порядок просмотра основан на частоте отметок. По ней нельзя судить о тяжести дефектов.',10,False,GRAY)
        write(doc.add_paragraph(),f'Анализ подготовлен моделью {model_name()} по статистике. Выводы требуют проверки инженером.',9,False,GRAY)
    doc.save(path)
