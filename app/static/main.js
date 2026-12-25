import {logo,icon as i} from './icons.js'
const $=s=>document.querySelector(s), app=$('#app'), dialog=$('#dialog')
const esc=s=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const day=s=>s.split('-').reverse().join('.')
const clock=ms=>`${String(Math.floor(ms/60000)).padStart(2,'0')}:${((ms%60000)/1000).toFixed(1).padStart(4,'0')}`
const btn=(act,ico,name='',cls='',hint='')=>`<button type="button" class="${cls}" data-act="${act}" title="${esc(hint||name)}" aria-label="${esc(hint||name)}">${ico?i(ico):''}${name}</button>`
const opt=(id,title,on)=>`<option value="${id}" ${on?'selected':''}>${esc(title)}</option>`
const file=(type,id)=>`/api/file/${type}/${id}`
const labels={gap:'Пустошовка',chip:'Скол блока',protrusion:'Избыток раствора'}
const job={done:'Обработано',queued:'В очереди',running:'Обработка',error:'Ошибка'}
let cfg,user,surveys,s,d,frame,chosen,filter='',kind='',view,admin,video,second,other,zoom=1,hidden=false,drawing=false,timer,play,notice,checked=new Set()
let pan=[0,0],drag=null, onlyFrame=false
const edit=()=>user.role==='engineer'&&s.edit
const notify=msg=>{
 clearTimeout(notice)
 const t=dialog.open?$('#error'):$('#toast')
 t.textContent=msg
 notice=setTimeout(()=>t.textContent='',5500)
}
async function api(url,body){
 const init=body?{method:'POST',headers:{'X-VDNS':'1'},body}:{}
 if(body&&!(body instanceof FormData)){
   init.headers['Content-Type']='application/json'
   init.body=JSON.stringify(body)
 }
 const res=await fetch('/api/'+url,init)
 if(res.status===401&&url!=='login'){login();throw new Error('')}
 const result=await res.json()
 if(!res.ok)throw new Error(result.error)
 return result
}
window.addEventListener('unhandledrejection',e=>{e.preventDefault();if(e.reason.message)notify(e.reason.message)})
function modal(title,content,submit,action){
 dialog.innerHTML=`<form><div class="flex"><h2>${esc(title)}</h2>${btn('close','close','','ghost','Закрыть')}</div>${content}<div id="error" role="alert"></div>${submit?`<button class="primary wide">${submit}</button>`:''}</form>`
 dialog.showModal()
 dialog.querySelector('form').onsubmit=async e=>{
  e.preventDefault()
  const form=e.target,button=form.querySelector('.primary')
  if(!button)return
  button.disabled=true
  button.textContent='Подождите…'
  try{await action(new FormData(form));if(dialog.contains(form))dialog.close()}finally{button.disabled=false;button.textContent=submit}
 }
}
function stop(){clearTimeout(timer);clearInterval(play);play=null;drag=null}
function login(){
 stop();dialog.close();user=null
 app.innerHTML=`<main class="signin"><div class="art">${logo}<div class="blueprint"></div><section><span class="eyebrow">СИСТЕМА ОБСЛЕДОВАНИЯ СТЕН</span><h1>Контроль качества<br>кладки по видео</h1><p>Поиск дефектов на кадрах с дрона, проверка отметок и подготовка отчётов.</p></section></div>
 <form id="auth"><h1>Вход в систему</h1><p>Введите данные учётной записи</p>
 <label>Логин<input name="login" autocomplete="username" required></label>
 <label>Пароль<input name="password" type="password" autocomplete="current-password" required></label>
 <button class="primary wide">Войти ${i('right')}</button>
 ${cfg.demo?`<fieldset><legend>Демонстрационный доступ</legend><div class="row">${Object.entries(cfg.roles).map(([k,r])=>btn('demo:'+k,'',r)).join('')}</div></fieldset>`:''}</form></main>`
 $('#auth').onsubmit=async e=>{
  e.preventDefault()
  await api('login',Object.fromEntries(new FormData(e.target)))
  await start()
 }
}
async function refresh(){({user,surveys}=await api('home'))}
async function start(){
 await refresh()
 if(user.role==='admin')return administration()
 if(!surveys.length)return registry()
 await openSurvey(surveys[0].id)
}
function shell(name,content){
 stop();view=name
 const initials=user.name.split(' ').map(x=>x[0]).slice(0,2).join('')
 app.innerHTML=`<header><div class="bar">${logo}<nav>${user.role!=='admin'?[['registry','grid','Обследования'],['compare','compare','Сравнение'],['reports','doc','Отчёты']].map(([key,ico,text])=>btn(key,ico,text,(view===key||view==='viewer'&&key==='registry')?'active':'')).join(''):''}</nav>
 <div class="account"><b>${esc(initials)}</b><div>${esc(user.name)}<small>${cfg.roles[user.role]}</small></div>${btn('exit','exit','','ghost','Выйти')}</div></div></header><main>${content}</main>`
}
function registry(reports=false){
 const list=reports?surveys.filter(x=>x.report):surveys
 const groups=[...new Set(list.map(x=>x.building))]
 shell(reports?'reports':'registry',`<div class="heading"><h1>${reports?'Отчёты':'Реестр зданий'}</h1>${user.role==='engineer'&&!reports?btn('new','plus','Новое обследование','primary'):''}</div>
 ${groups.map(id=>`<section class="card group"><h2>${i('building')} ${esc(list.find(x=>x.building===id).name)}</h2>
 ${list.filter(x=>x.building===id).map(x=>`<div class="regrow"><button data-act="open:${x.id}">Обследование №${x.id}</button><span>${day(x.day)}</span><span>${esc(x.author)}</span><span>Видео · ${x.videos}</span>
 ${x.report?download(x.report):`<small>${x.unfinished?'Обработка не завершена':x.videos?'Без отчёта':'Нет видео'}</small>`}${btn('open:'+x.id,'next','','ghost','Открыть')}</div>`).join('')}</section>`).join('')||`<p>${reports?'Сформированных отчётов пока нет.':'Нет доступных обследований.'}</p>`}`)
}
const download=id=>`<a class="button" href="${file('report',id)}">${i('download')} Отчёт DOCX</a>`
function create(){
 const buildings=[...new Map(surveys.map(x=>[x.building,x.name]))]
 modal('Новое обследование',`<label>Здание<select name="building">${opt(0,'Новое здание',true)}${buildings.map(([id,name])=>opt(id,name)).join('')}</select></label><label id="building">Название или адрес<input name="name" required maxlength="120"></label>
 <label>Дата обследования<input type="date" name="day" value="${new Date().toLocaleDateString('sv-SE')}" required></label>`,'Создать обследование',async f=>{
 const res=await api('surveys',{...Object.fromEntries(f),building:+f.get('building')})
 await refresh();await openSurvey(res.id)
 })
 dialog.querySelector('select').onchange=e=>{$('#building').hidden=$('#building input').disabled=+e.target.value!==0}
}
function upload(){
 modal('Загрузить видео',`<p>${esc(s.name)} · №${s.id}</p>
 <label class="drop">${i('upload',28)}<b>Выберите видео MP4 или MOV</b><small>До 8 ГБ · рекомендуется 4K H.264</small><input name="video" type="file" required accept=".mp4,.mov"></label>
 <div class="pair"><label>Кадров в секунду<select name="rate"><option>5</option><option>2</option><option>1</option></select></label>
 <label>Порог уверенности, %<input type="number" min="1" max="99" value="${Math.round(cfg.conf*100)}" required name="conf"></label></div>
 <p>Модель YOLO26s-P2 · вход до ${cfg.size} пикс.</p>`,'Загрузить и обработать',async f=>{
 f.set('conf',+f.get('conf')/100)
 const result=await api('surveys/'+s.id+'/video',f)
 await refresh();await openSurvey(s.id,result.id)
 })
}
function report(){
 const survey=s
 const n=d.marks.filter(m=>m.status==='pending').length
 const reason=!d.videos.length||d.videos.some(x=>x.status!=='done')?'Завершите обработку всех видео.':n?`Осталось проверить отметок — ${n}. Подтвердите или исключите каждую, чтобы сформировать отчёт.`:''
 modal('Сводный отчёт',`<p>${esc(s.name)} · №${s.id} · ${day(s.day)}</p><h3>Подтверждено · ${d.marks.length-n}</h3>
 ${reason?`<p class="warn">${reason}</p>`:`<p>В DOCX войдут общие показатели и распределение отметок по классам. Кадры и рамки останутся в карточке обследования.</p>
 ${cfg.llm?`<label class="row"><input type="checkbox" name="summary" checked>Аналитика ${esc(cfg.llm)}</label><small>Распределение классов и фрагменты для повторного просмотра. Модель получит только статистику. Проверьте выводы перед передачей отчёта.</small>`:''}`}`,reason?'':'Сформировать и скачать DOCX',async f=>{
 const res=await api('surveys/'+survey.id+'/report',{summary:f.has('summary')})
 if(view!=='viewer'||s!==survey)return
 s.report=res.id;viewer();location.assign(file('report',res.id))
 if(res.analysis.length&&dialog.open){
  modal('Анализ видеозаписей',`<p>${esc(res.summary)}</p><h3>Сочетание классов</h3><p>${esc(res.analysis[0])}</p>
   <h3>Повторный просмотр</h3><p>${esc(res.analysis[1])}</p>
   <small>Откройте кадр с максимумом отметок на выбранном участке</small>
   ${res.windows.map(w=>`<button type="button" class="wide" data-act="peak:${w.vid}:${w.peak_ms}" title="${esc(w.name)}">${i('play')} Видео №${w.vid} · ${w.start/1000}–${w.end/1000} с · ${w.marks} отм.</button>`).join('')}`)
 }
 })
}
function current(id){return surveys.find(x=>x.id===+id)}
function first(data,vid){
 const frames=data.frames.filter(f=>!vid||f.vid===vid)
 const hits=data.marks.filter(m=>!vid||m.vid===vid)
 // Prefer a representative frame with several visible annotations.
 const groups=Map.groupBy(hits.filter(m=>m.status==='pending'),m=>m.fid)
 const rank=f=>{
  const group=groups.get(f.id)
  if(!group)return -Infinity
  return new Set(group.map(m=>m.kind)).size*4-Math.abs(group.length-4)-Math.abs(f.ms/1000-data.videos.find(v=>v.id===f.vid).duration/2)/100
 }
 const best=frames.slice().sort((a,b)=>rank(b)-rank(a))[0]
 const target=groups.get(best?.id)?.[0]||hits[0]
 return frames.find(f=>f.id===target?.fid)||frames[0]
}
async function openSurvey(id,vid){
 stop();filter=kind='';checked.clear();hidden=onlyFrame=drawing=false
 s=current(id);d=await api('surveys/'+id)
 frame=first(d,vid)
 video=d.videos.find(v=>v.id===(vid||frame?.vid))||d.videos[0]
 chosen=d.marks.find(m=>m.fid===frame?.id)
 resetZoom();viewer()
}
function viewer(){
 const busy=d.videos.find(v=>['queued','running'].includes(v.status))
 const pending=d.marks.filter(m=>m.status==='pending').length
 const status=busy?job[busy.status]:d.videos.some(v=>v.status==='error')?'Ошибка':!d.videos.length?'Нет видео':pending?'На проверке':'Проверено'
 shell('viewer',`<div class="crumb"><button data-act="registry">Реестр зданий</button>${i('next',14)} Обследование №${s.id}</div>
 <div class="heading"><div><h1>${esc(s.name)}</h1><div class="meta">${i('calendar',15)} ${day(s.day)} <em></em><span class="status ${status==='Проверено'?'ok':''}">${status}</span></div></div>
 <div class="row">${edit()?btn('upload','upload','Загрузить видео'):''}${s.report?download(s.report):''}${edit()?btn('report','doc',s.report?'Обновить отчёт':'Сформировать отчёт','primary'):''}</div></div>
 ${video?`<div class="workspace"><section class="card player"><div class="tools flex"><div class="row">${i('video')}<select id="videos" aria-label="Видео">${d.videos.map(v=>opt(v.id,v.name+(v.status==='done'?'':' · '+job[v.status]),v.id===video.id)).join('')}</select>
 ${btn('info','down','','ghost','Сведения и оригинал')}</div><div class="row">${frame?btn('eye','eye','','ghost','Рамки')+(edit()?btn('draw','box','Добавить отметку','small'):''):''}</div></div>
 ${frame?`<div id="screen"></div><div class="controls"></div><div class="track"></div><div class="strip"></div>`:progress(video)}
 </section><section class="card panel"><div id="filters"></div><div id="marks"></div><div id="review"></div></section></div>
 <div class="footer"><div class="row">${Object.entries(labels).map(([k,name])=>`<span class="key ${k}" title="${cfg.labels[k]}">${name} <b>${d.marks.filter(m=>m.kind===k).length}</b></span>`).join('')}</div><span>${video.width} × ${video.height} · ${video.rate} кадр/с · ${video.model.split('.')[0]}</span></div>`:
 `<div class="card empty">${i('video',42)}<h2>В обследовании пока нет видео</h2>${edit()?btn('upload','upload','Загрузить видео','primary'):''}</div>`}`)
 if(video){
  $('#videos').onchange=e=>selectVideo(+e.target.value)
  if(frame)setupPlayer()
  filters()
 }
 if(busy)timer=setTimeout(async()=>{
  const fresh=await api('surveys/'+s.id)
  if(view!=='viewer')return
  if(fresh.videos.some(v=>v.status!==d.videos.find(x=>x.id===v.id)?.status)){
    await refresh();return openSurvey(s.id,video.id)
  }
  d=fresh;viewer()
 },2500)
}
function progress(v){
 return `<div class="empty">${i('frame',40)}<h2>${job[v.status]} ${v.status!=='error'?v.progress+'%':''}</h2>
 ${v.error?`<p>${esc(v.error)}</p>${edit()?btn('retry','play','Повторить'):''}`:`<progress max="100" value="${v.progress}"></progress><p>Можно перейти к другому обследованию.</p>`}</div>`
}
function info(){
 modal('Исходная запись',`<h3>${esc(video.name)}</h3><video controls src="${file('video',video.id)}"></video>
 <p>${video.width} × ${video.height} · ${esc(video.codec)} · ${video.fps.toFixed(2)} кадр/с · ${video.duration.toFixed(2)} с</p>
 <p>${video.model}<br>Вход ${video.size} пикс. · Порог ${Math.round(video.conf*100)}% · ${video.rate} кадр/с<br>
 ${video.status==='done'?`${frames().length} кадров · от загрузки до готовности ${(video.finished-video.uploaded).toFixed(1)} с`:job[video.status]}</p><a class="button" href="${file('video',video.id)}?download">${i('download')} Скачать оригинал</a>`)
}
dialog.onclose=()=>{dialog.innerHTML=''}
const frames=()=>d.frames.filter(f=>f.vid===video.id)
const byFrame=(data,f)=>data.marks.filter(m=>m.fid===f?.id)
function selectVideo(id){
 video=d.videos.find(v=>v.id===id)
 frame=first(d,id);chosen=byFrame(d,frame)[0];drawing=false;resetZoom();viewer()
}
function box(m,v,active,click=true){
 const p=(a,b)=>a/b*100+'%'
 return `<div class="bbox ${m.kind} ${active?'selected':''}" ${click?'data-act="mark:'+m.id+'"':''} style="left:${p(m.x1,v.width)};top:${p(m.y1,v.height)};width:${p(m.x2-m.x1,v.width)};height:${p(m.y2-m.y1,v.height)}"><span style="${m.y1/v.height<.08?'top:100%':''}${m.x1/v.width>.84?';right:-2px;left:auto':''}">${m.status==='confirmed'?'✓ ':''}${labels[m.kind]} ${m.score?Math.round(m.score*100)+'%':'✎'}</span></div>`
}
function resetZoom(){zoom=1;pan=[0,0]}
function transform(){
 const el=$('#canvas')
 if(!el)return
 pan=pan.map(p=>Math.max(1-zoom,Math.min(0,p)))
 Object.assign(el.style,{width:100*zoom+'%',height:100*zoom+'%',left:100*pan[0]+'%',top:100*pan[1]+'%'})
 $('#scale').textContent=zoom*100+'%'
}
function scale(value,pos=[.5,.5]){
 const z=Math.min(8,Math.max(1,value))
 pan=pan.map((x,k)=>pos[k]-(pos[k]-x)*z/zoom)
 zoom=z;transform()
}
function setupPlayer(){
 const scr=$('#screen'),list=frames()
 scr.style.aspectRatio=video.width+'/'+video.height
 scr.innerHTML=`<div id="canvas"><img draggable="false" alt="Кадр обследования"><div id="boxes"></div></div><div id="counter"></div>`
 $('.controls').innerHTML=`<div class="row">${btn('play','play','','play','Пуск или пауза')+btn('prev','prev','','ghost','Назад')+btn('next','next','','ghost','Вперёд')}<span id="clock"></span></div>
 <div class="row">${btn('minus','minus','','ghost','Уменьшить')}<button id="scale" data-act="reset" title="Сбросить масштаб"></button>${btn('plus','plus','','ghost','Увеличить')+btn('full','expand','','ghost','На весь экран')}</div>`
 $('.track').innerHTML=`<input aria-label="Кадр" type="range" min="0" max="${list.length-1}">`
 $('.track input').oninput=e=>go(list[+e.target.value])
 $('.strip').innerHTML=Array.from({length:Math.min(12,list.length)},(_,idx)=>{
  const n=Math.round(idx*(list.length-1)/Math.max(1,Math.min(12,list.length)-1))
  return `<button data-act="jump:${n}" title="${clock(list[n].ms)}"><img draggable="false" alt="${clock(list[n].ms)}" src="${file('frame',list[n].id)}?thumb"></button>`
 }).join('')
 const xy=(e,el)=>{
  const r=el.getBoundingClientRect()
  return [(e.clientX-r.left)/r.width,(e.clientY-r.top)/r.height].map(p=>Math.min(1,Math.max(0,p)))
 }
 scr.onwheel=e=>{e.preventDefault();scale(zoom*(e.deltaY<0?2:.5),xy(e,scr))}
 scr.onpointerdown=e=>{
  if(e.button!==0||(!drawing&&(zoom===1||e.target.closest('.bbox'))))return
  scr.setPointerCapture(e.pointerId)
  drag={start:xy(e,$('#canvas')),pan,pos:xy(e,scr)}
  if(drawing)$('#canvas').insertAdjacentHTML('beforeend','<div id="draft"></div>')
 }
 scr.onpointermove=e=>{
  if(!drag)return
  if(!drawing){
   pan=xy(e,scr).map((p,k)=>drag.pan[k]+p-drag.pos[k]);transform();return
  }
  const [x,y]=xy(e,$('#canvas')), [a,b]=drag.start
  drag.rect=[Math.min(a,x),Math.min(b,y),Math.max(a,x),Math.max(b,y)]
  Object.assign($('#draft').style,{left:100*Math.min(a,x)+'%',top:100*Math.min(b,y)+'%',width:100*Math.abs(a-x)+'%',height:100*Math.abs(b-y)+'%'})
 }
 scr.onpointercancel=()=>{drag=null;$('#draft')?.remove()}
 scr.onpointerup=()=>{
  const rect=drag?.rect
  drag=null
  if(!drawing)return
  $('#draft')?.remove()
  if(!rect)return notify('Протяните рамку мышью.')
  const coords=rect.map((x,k)=>Math.round(x*(k%2?video.height:video.width)))
  addMark(coords)
 }
 showFrame()
}
function addMark(coords){
 const fid=frame.id
 modal('Новая отметка',`<label>Класс дефекта<select required name="kind"><option value="">Выберите класс</option>${Object.entries(cfg.labels).map(([k,v])=>opt(k,v)).join('')}</select></label><p>Координаты рамки в пикселях</p><div class="pair">${['x1','y1','x2','y2'].map((k,n)=>`<label>${k}<input type="number" required min="0" max="${n%2?video.height:video.width}" name="${k}" value="${coords[n]}"></label>`).join('')}</div>`,'Добавить отметку',async f=>{
 const values=Object.fromEntries(f)
 Object.keys(values).filter(k=>k!=='kind').forEach(k=>values[k]=+values[k])
 const result=await api('marks',{fid,...values})
 drawing=false;filter=kind='';s.report=null
 d=await api('surveys/'+s.id)
 chosen=d.marks.find(m=>m.id===result.id);viewer()
 })
}
function showFrame(){
 const list=frames(),idx=list.findIndex(f=>f.id===frame.id),range=$('.track input')
 const img=$('#canvas img')
 if(img.getAttribute('src')!==file('frame',frame.id))img.src=file('frame',frame.id)
 $('#boxes').innerHTML=hidden?'':byFrame(d,frame).map(m=>box(m,video,chosen?.id===m.id)).join('')
 $('#screen').classList.toggle('drawing',drawing)
 $('#counter').textContent=drawing?'Протяните рамку мышью':`Кадр ${idx+1} / ${list.length}`
 $('[data-act="eye"]').classList.toggle('off',hidden)
 $('[data-act="draw"]')?.classList.toggle('on',drawing)
 $('#clock').innerHTML=`${clock(frame.ms)} <small>/ ${clock(video.duration*1000)}</small>`
 range.value=idx
 const pct=idx/Math.max(1,list.length-1)
 range.style.setProperty('--pct',pct*100+'%')
 const thumbs=document.querySelectorAll('.strip button')
 thumbs.forEach((b,j)=>b.classList.toggle('current',j===Math.round(pct*(thumbs.length-1))))
 transform()
}
function go(f,m){
 if(!f)return
 frame=f;chosen=m||byFrame(d,f)[0]
 if(f.vid!==video.id||!$('#screen')){
   video=d.videos.find(v=>v.id===f.vid);resetZoom();viewer();return
 }
 showFrame();listMarks()
}
function step(n){const list=frames();go(list[list.indexOf(frame)+n])}
function pause(){
 clearInterval(play);play=null
 const b=$('[data-act="play"]')
 if(b)b.innerHTML=i('play')
}
function toggle(){
 if(play)return pause()
 drawing=false
 if(frames().at(-1)===frame)go(frames()[0])
 $('[data-act="play"]').innerHTML=i('pause')
 play=setInterval(()=>{if(frames().at(-1)===frame)pause();else step(1)},1000/video.rate)
}
function filters(){
 $('#filters').innerHTML=`<div class="flex"><h2>Обнаружения <b class="count">${d.marks.length}</b></h2>
 ${btn('filter','filter','',kind||onlyFrame?'on':'ghost','Фильтры')}</div>
 <div class="tabs">${[['','Все'],['pending','На проверке'],['confirmed','Подтверждены']].map(([k,t])=>btn('tab:'+k,'',t,k===filter?'current':'')).join('')}</div>
 <div id="options" ${kind||onlyFrame?'':'hidden'}><select id="kind" aria-label="Класс">${opt('','Все классы',!kind)+Object.entries(labels).map(([k,v])=>opt(k,v,k===kind)).join('')}</select><label class="row"><input id="only" type="checkbox" ${onlyFrame?'checked':''}>Текущий кадр</label></div>`
 $('#kind').onchange=e=>{kind=e.target.value;listMarks()}
 $('#only').onchange=e=>{onlyFrame=e.target.checked;listMarks()}
 listMarks()
}
function filtered(){return d.marks.filter(m=>(!filter||m.status===filter)&&(!kind||m.kind===kind)&&(!onlyFrame||m.fid===frame?.id))}
function listMarks(){
 const rows=filtered(),list=$('#marks')
 const offset=list.scrollTop
 list.innerHTML=rows.map(m=>`<div class="mark ${m.kind} ${chosen?.id===m.id?'current':''}">
 ${edit()?`<input type="checkbox" aria-label="Выделить №${m.id}" value="${m.id}" ${checked.has(m.id)?'checked':''} ${m.status!=='pending'?'disabled':''}>`:''}
 <button data-act="mark:${m.id}" title="${cfg.labels[m.kind]} · №${m.id}"><span><strong class="key">${labels[m.kind]}</strong><small>${i('clock',13)} ${clock(m.ms)} <em></em> <span class="${m.status==='confirmed'?'ok':''}">${m.status==='confirmed'?'Подтверждён':'На проверке'}</span></small></span>
 <b>${m.score?Math.round(m.score*100)+'%':'Вручную'}</b></button></div>`).join('')||'<p class="nothing">Нет отметок</p>'
 list.scrollTop=offset
 const active=list.querySelector('.current')
 if(active && (active.offsetTop<offset||active.offsetTop+active.offsetHeight>offset+list.clientHeight))
  list.scrollTop=active.offsetTop-12
 list.onchange=e=>{const id=+e.target.value;e.target.checked?checked.add(id):checked.delete(id);actions()}
 actions()
}
function actions(){
 const selected=checked.size, pending=filtered().filter(m=>m.status==='pending')
 const m=chosen
 $('#review').innerHTML=edit()?`<div class="flex"><small>${selected?'Выбрано · '+selected:m?'Отметка №'+m.id:'Выберите отметку'}</small>
 ${m&&!selected?btn('focus','zoom','','ghost','Приблизить отметку'):''}
 ${selected||pending.length?btn('select','',selected?'Снять выделение':'Выбрать все ('+pending.length+')','link'):''}</div>
 ${m||selected?`<div class="row">${btn('exclude','close','Исключить','reject')+(!selected&&m.status==='confirmed'?btn('pending','','На проверку'):btn('confirm','check','Подтвердить','primary'))}</div>`:''}`:'<p>Только просмотр</p>'
}
async function review(status){
 const ids=checked.size?[...checked]:[chosen.id]
 const run=async()=>{
  await api('review',{ids,status});checked.clear();s.report=null
  const idx=d.marks.findIndex(m=>ids.includes(m.id))
  d=await api('surveys/'+s.id)
  const remaining=d.marks.filter(m=>m.status==='pending'&&(!kind||m.kind===kind)&&(!onlyFrame||m.fid===frame?.id))
  chosen=remaining.find(m=>d.marks.indexOf(m)>=idx)||remaining[0]||byFrame(d,frame)[0]
  if(chosen){frame=d.frames.find(f=>f.id===chosen.fid);video=d.videos.find(v=>v.id===frame.vid)}
  resetZoom();viewer()
 }
 if(ids.length>1||status==='excluded')return modal(status==='excluded'?'Исключить отметки?':'Подтвердить отметки?',`<p>Выбрано отметок — ${ids.length}. ${status==='excluded'?'Они исчезнут из результатов и отчёта.':'Убедитесь, что проверили все выбранные отметки.'}</p>`,status==='excluded'?'Исключить':'Подтвердить',run)
 await run()
}
async function compare(a,b){
 if(!surveys.length)return notify('Нет доступных обследований.')
 s=current(a)||surveys[0]
 const options=surveys.filter(x=>x.building===s.building&&x.id!==s.id)
 second=options.find(x=>x.id===+b)||options[0]
 const select=(id,list,value)=>`<select id="${id}" aria-label="Обследование">${list.map(x=>opt(x.id,`№${x.id} · ${day(x.day)} · ${x.name}`,x===value)).join('')}</select>`
 shell('compare',`<div class="heading"><h1>Сравнение обследований</h1>${user.role==='engineer'?btn('new','plus','Новое обследование','primary'):''}</div>
 <div class="pair compare"><section class="card">${select('left',surveys,s)}<div id="a"></div></section><section class="card">${second?select('right',options,second):'<p>Нужно второе обследование этого же здания.</p>'}<div id="b"></div></section></div>`)
 $('#left').onchange=e=>compare(e.target.value)
 if(second)$('#right').onchange=e=>compare(s.id,e.target.value)
 d=await api('surveys/'+s.id)
 if(view!=='compare')return
 const left=first(d)
 side('a',d,left)
 if(second){
  other=await api('surveys/'+second.id)
  if(view==='compare')side('b',other,other.frames.find(f=>f.ms===left?.ms)||first(other))
 }
}
function side(id,data,f){
 const el=$('#'+id)
 if(!f){el.innerHTML='<p>Нет обработанных кадров.</p>';return}
 const v=data.videos.find(x=>x.id===f.vid)
 el.innerHTML=`<div class="still"><img src="${file('frame',f.id)}" alt="Кадр">${byFrame(data,f).map(m=>box(m,v,false,false)).join('')}</div>
 <div class="flex"><span>${esc(v.name)} · ${clock(f.ms)}<small>Вход ${v.size} пикс. · порог ${Math.round(v.conf*100)}%</small></span>${btn('open:'+(id==='a'?s:second).id,'right','Открыть','link')}</div>
 <input type="range" aria-label="Кадр" min="0" max="${data.frames.length-1}" value="${data.frames.indexOf(f)}">
 <h3>Обнаружения · ${data.marks.length}</h3><div class="comparelist">${data.marks.map(m=>`<button class="flex ${m.fid===f.id?'on':''}" data-act="${id}:${m.fid}"><span class="key ${m.kind}">${labels[m.kind]}</span> ${clock(m.ms)} · ${m.status==='pending'?'На проверке':'Подтверждён'}</button>`).join('')}</div>`
 el.querySelector('input').onchange=e=>moveSide(id,data.frames[+e.target.value])
}
function moveSide(id,f){
 const [data,peer]=id==='a'?[d,other]:[other,d]
 const offset=$('#'+id+' .comparelist').scrollTop
 side(id,data,f)
 $('#'+id+' .comparelist').scrollTop=offset
 if(!second||!peer||data.videos.length!==1||peer.videos.length!==1||data.videos[0].name!==peer.videos[0].name)return
 const match=peer.frames.find(x=>x.ms===f.ms)
 if(match)side(id==='a'?'b':'a',peer,match)
}
async function administration(){
 admin=await api('admin')
 shell('admin',`<div class="heading"><h1>Администрирование</h1>${btn('user','plus','Добавить пользователя','primary')}</div>
 <div class="pair"><section class="card group"><h2>Пользователи</h2>${admin.users.map(u=>`<div class="flex"><span>${esc(u.name)} · ${esc(u.login)}<small>${cfg.roles[u.role]} ${u.active?'':'· заблокирован'}</small></span>${u.id!==user.id?btn('user:'+u.id,'','Изменить'):''}</div>`).join('')}</section>
 <section class="card group"><h2>Система ${btn('admin','','Обновить','link')}</h2><p>Доступно ${(admin.free/2**30).toFixed(1)} ГБ</p><p>Последняя резервная копия · ${admin.backups.at(-1)||'нет'}</p><div class="jobs">${admin.jobs.map(j=>`<p>Видео №${j.id} · ${job[j.status]} · ${j.progress}% ${esc(j.error)}</p>`).join('')}</div></section></div>
 <section class="card group"><h2>Журнал · последние 300 событий</h2>${admin.events.map(e=>`<p>${new Date(e.created*1000).toLocaleString('ru')} · ${esc(e.login)} · ${esc(e.event)}</p>`).join('')}</section>`)
}
function userForm(id){
 const u=admin.users.find(x=>x.id===+id)||{}
 modal(id?'Права пользователя':'Новый пользователь',`<label>Имя<input required name="name" value="${esc(u.name)}"></label><label>Логин<input required name="login" value="${esc(u.login)}" ${id?'readonly':''}></label>
 <label>${id?'Новый пароль (по желанию)':'Пароль'}<input type="password" name="password" minlength="8" ${id?'':'required'}></label>
 <label>Роль<select name="role">${Object.entries(cfg.roles).map(([k,v])=>opt(k,v,u.role===k)).join('')}</select></label>
 <label class="row"><input name="active" type="checkbox" ${u.active!==0?'checked':''}>Активен</label>
 <div id="rights"><h3>Обследования</h3>${admin.surveys.map(x=>{
 const r=admin.rights.find(t=>t.uid===u.id&&t.sid===x.id)
 return `<label>№${x.id} · ${esc(x.name)} · ${day(x.day)}<select name="r${x.id}">${opt('','Нет доступа',!r)+opt('read','Просмотр',r&&!r.edit)+opt('edit','Редактирование',r?.edit)}</select></label>`
 }).join('')}</div>`,'Сохранить',async f=>{
 const rights=Object.fromEntries(admin.surveys.map(x=>[x.id,f.get('r'+x.id)]))
 await api('admin',{id:u.id,name:f.get('name'),login:f.get('login'),password:f.get('password'),role:f.get('role'),active:f.has('active'),rights})
 await administration()
 })
 const r=$('[name=role]')
 r.onchange=()=>{
  $('#rights').hidden=r.value==='admin'
  dialog.querySelectorAll('[value=edit]').forEach(o=>{o.disabled=r.value!=='engineer';if(o.disabled&&o.selected)o.parentNode.value='read'})
 }
 r.onchange()
}
document.addEventListener('click',async e=>{
 const b=e.target.closest('[data-act]')
 if(!b)return
 const [act,arg]=b.dataset.act.split(':'),n=+arg
 if(act!=='play')pause()
 switch(act){
 case 'close':dialog.close();break
 case 'demo':$('#auth [name=login]').value=arg;$('#auth [name=password]').value=arg+'-demo';$('#auth').requestSubmit();break
 case 'exit':await api('logout',{});login();break
 case 'registry':case 'reports':await refresh();registry(act==='reports');break
 case 'compare':await refresh();await compare(s?.id);break
 case 'new':create();break
 case 'open':await refresh();await openSurvey(n);break
 case 'a':case 'b':{
  const data=act==='a'?d:other
  moveSide(act,data.frames.find(f=>f.id===n));break
 }
 case 'admin':await administration();break
 case 'user':userForm(arg);break
 case 'report':report();break
 case 'upload':upload();break
 case 'retry':await api('retry/'+video.id,{});await openSurvey(s.id,video.id);break
 case 'info':info();break
 case 'eye':hidden=!hidden;showFrame();break
 case 'play':toggle();break
 case 'prev':step(-1);break
 case 'next':step(1);break
 case 'jump':go(frames()[n]);break
 case 'peak':{
  const ms=Number(b.dataset.act.split(':')[2])
  dialog.close();resetZoom();hidden=false;drawing=false
  go(d.frames.find(f=>f.vid===n&&f.ms===ms));break
 }
 case 'plus':scale(zoom*2);break
 case 'minus':scale(zoom/2);break
 case 'reset':resetZoom();transform();break
 case 'full':document.fullscreenElement?await document.exitFullscreen():await $('.player').requestFullscreen();break
 case 'draw':drawing=!drawing;hidden=false;showFrame();break
 case 'tab':filter=arg;checked.clear();filters();break
 case 'filter':$('#options').hidden=!$('#options').hidden;break
 case 'mark':{
  const m=d.marks.find(m=>m.id===n)
  hidden=false;resetZoom()
  go(d.frames.find(f=>f.id===m.fid),m);break
 }
 case 'focus':
  if(zoom>1)resetZoom()
  else{zoom=8;pan=[.5-4*(chosen.x1+chosen.x2)/video.width,.5-4*(chosen.y1+chosen.y2)/video.height]}
  hidden=false;showFrame();break
 case 'select':checked=checked.size?new Set():new Set(filtered().filter(m=>m.status==='pending').map(m=>m.id));listMarks();break
 case 'exclude':case 'confirm':case 'pending':await review({confirm:'confirmed',exclude:'excluded',pending:'pending'}[act]);break
 }
})
document.onkeydown=e=>{
 if(!user||dialog.open||view!=='viewer'||!frame||e.target.matches('input,select'))return
 if(e.key==='Escape'){drawing=false;showFrame()}
 if(e.key==='ArrowRight'||e.key==='ArrowLeft'){pause();step(e.key==='ArrowRight'?1:-1)}
}
cfg=await api('config')
if(cfg.session)await start().catch(e=>{if(e.message)notify(e.message)})
else login()
