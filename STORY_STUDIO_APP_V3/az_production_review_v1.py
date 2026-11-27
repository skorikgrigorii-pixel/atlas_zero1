# -*- coding: utf-8 -*-
"""Offline recovery and full-film draft review. No paid calls."""
import csv, json, re, threading, time, uuid, subprocess, shutil, webbrowser
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from tkinter import messagebox as mb
import studio_core as c
import az_leonardo_reliability_v1 as rel
import az_approved_montage as montage

CREDIT={'insufficient tokens','insufficient credits'}

def rejected(attempt):
    p=Path(attempt)
    try:
        r=c.read(p/'request.json'); resp=c.read(p/'response.json')
        detail=rel.response_detail(resp); body=detail['body']
        # Explicit provider error, not a text match in an arbitrary local exception.
        if r.get('status')!='ERROR' or r.get('generation_id') or r.get('image') or (p/'result.json').exists() or list(p.glob('candidate_*')):return False
        # Leonardo may return a top-level GraphQL error array inside HTTP 200.
        if isinstance(body,list):
            if not body or any(not isinstance(x,dict) or set(x)-{'extensions','locations','message','path'} or not isinstance(x.get('extensions'),dict) or str(x['extensions'].get('statusCode'))!='402' or str(x.get('message','')).strip().lower().rstrip('.') not in CREDIT for x in body):return False
            body={'errors':body}
        if not isinstance(body,dict) or not (body.get('error') or body.get('errors')):return False
        if any(k in body for k in ('generate','data','sdGenerationJob','generation','result','generationId','generation_id','id')):return False
        messages={str(x).strip().lower().rstrip('.') for x in detail['messages']}
        if isinstance(body.get('error'),str):messages.add(body['error'].strip().lower().rstrip('.'))
        def has_id(value):
            if isinstance(value,dict):return any((k.lower().replace('_','') in ('generationid','id') and bool(v)) or has_id(v) for k,v in value.items())
            if isinstance(value,list):return any(has_id(v) for v in value)
            return False
        if has_id(body):return False
        return bool(messages & CREDIT) and all(x in CREDIT for x in messages) and int(detail['http_status']) in (200,400,402,403,429)
    except (OSError,ValueError,TypeError,KeyError,AttributeError):return False

def eligible(folder):
    p=Path(folder)
    attempts=list(p.iterdir()) if p.is_dir() else []
    attempts=[x for x in attempts if x.is_dir()]
    if not attempts or not all(rejected(x) for x in attempts):return None
    latest=max(attempts,key=lambda x:(x/'request.json').stat().st_mtime_ns)
    return latest

def unlocked(folder):
    p=eligible(folder)
    if p is None:return False
    try:
        m=c.read(p/'balance_retry_approved.json')
        return m['request_sha256']==c.digest(p/'request.json') and m['response_sha256']==c.digest(p/'response.json')
    except (OSError,ValueError,KeyError,TypeError):return False

def unlock_chapter(studio):
    studio.require(); picks=[]; held=[]
    for i,row in enumerate(studio.rows,1):
        if any(row.get(k) and Path(row[k]).is_file() for k in ('image','leo_candidate')):continue
        folder=studio.current/'leonardo'/f'SHOT_{i:03d}'
        p=eligible(folder)
        if p and not unlocked(folder):picks.append((i,p))
        elif p is None and rel.classify_history(folder)['state'] in ('HOLD','FAILED','RECOVERABLE'):held.append(i)
    if not picks:mb.showinfo('Разблокировка',f'Нет подтверждённых отказов для разблокировки. Другие блокировки: {held}',parent=studio);return
    if not mb.askyesno('Разблокировка после пополнения',f'Подтвердите, что баланс пополнен. Разрешить повторную постановку в очередь сцен: {[i for i,p in picks]}?\nДругие блокировки: {held}.\nЗапросы не отправляются, платная генерация потребует отдельного подтверждения.',parent=studio):return
    for i,p in picks:
        if eligible(p.parent)!=p:raise ValueError('История изменилась; повторите проверку')
        c.write(p/'balance_retry_approved.json',{'request_sha256':c.digest(p/'request.json'),'response_sha256':c.digest(p/'response.json'),'time':time.strftime('%Y-%m-%dT%H:%M:%S')})
    mb.showinfo('Разблокировка',f'Разблокировано: {len(picks)}. Теперь нажмите «Сгенерировать главу». Другие блокировки не изменены.',parent=studio)

def draft_rows(rows):
    chosen=[]; missing=[]
    for i,r in enumerate(rows,1):
        # Latest candidate preferred for review, not marked as approved.
        path=None
        for k in ('leo_candidate','image'):
            raw=r.get(k)
            if raw and Path(raw).is_file() and Path(raw).suffix.lower() in c.IMG:
                if k=='image' and r.get('leo_approved_sha256') and c.digest(raw)!=r['leo_approved_sha256']:raise ValueError('SHA mismatch: '+str(raw))
                path=raw;break
        chosen.append(path)
        if not path:missing.append(i)
    if not any(chosen):raise ValueError('В главе нет изображений для черновика')
    result=[]; first=next(x for x in chosen if x); last=first
    for i,r in enumerate(rows):
        last=chosen[i] or last; result.append(dict(r,image=last))
    return result,missing

def build_draft(studio):
    studio.require();studio.save(); project=studio.project.get(); language=studio.language.get(); base=studio.pp(); chapters=[]; gaps={}
    dirs=sorted([x for x in (base/'chapters').iterdir() if x.is_dir() and x.name.isdigit()],key=lambda x:int(x.name))
    nums=[int(x.name) for x in dirs]
    if not nums or nums!=list(range(1,len(nums)+1)):raise ValueError('Главы должны идти подряд с 01')
    exported=studio.repo/'AZ_PREPRODUCTION_PROJECTS'/project/'EXPORT'
    expected=sorted(int(x.stem[-2:]) for x in exported.glob('SCENES_CH[0-9][0-9].json'))
    if expected and nums!=expected:raise ValueError('Состав глав отличается от утверждённого экспорта')
    for d in dirs:
        state=c.read(d/'state.json'); rows,missing=draft_rows(state['rows']);script=state['script'];c.locate(script,rows)
        audio=montage.find_existing_audio(studio.repo,project,d.name,language,state.get('audio',''))
        if not audio:raise ValueError('Нет аудио главы '+d.name)
        chapters.append((d.name,script,rows,audio));gaps[d.name]=missing
    if not mb.askyesno('Черновой фильм',f'Собрать {len(chapters)} глав без утверждения кадров?\nПропущенные сцены будут временно покрыты соседними фото: { {k:v for k,v in gaps.items() if v} }.\nИсходники и утверждения не изменяются. API: 0.',parent=studio):return
    dest=base/'director_drafts'/(time.strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:6]);studio.busy=True;studio.freeze();studio.progress.configure(mode='indeterminate');studio.progress.start(15)
    def worker():
        try:
            paths=[]
            for n,script,rows,audio in chapters:
                studio.events.put(('status','Черновой монтаж главы '+n)); folder=dest/('CH'+n)
                manifest=c.make_package(project,n,script,rows,audio,folder/'input',language)
                out=folder/'output';subprocess.run([__import__('sys').executable,str(Path(__file__).with_name('build_photo_chapter.py')),'--manifest',str(manifest),'--audio',str(audio),'--destination',str(out)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
                paths.append(out/c.read(manifest)['output_filename'])
            full=c.compile_film(paths,dest/'full',lambda s:studio.events.put(('status',s)),require_approval=False)
            c.write(full.parent/'draft_gaps.json',gaps);c.write(base/'last_director_draft.json',{'path':str(full)})
            studio.events.put(('status','Черновой фильм готов: откройте режиссёрскую приёмку'))
            studio.events.put(('az_director_draft_done',str(full)))
        except Exception as e:studio.events.put(('error',str(e)))
    threading.Thread(target=worker,daemon=True).start()

def load_map(video):
    video=Path(video);report=c.read(video.parent/'full_report.json')
    if report['sha256']!=c.digest(video):raise ValueError('Контрольная сумма фильма изменилась')
    offsets=report.get('segment_offsets'); inputs=report['inputs'];gaps={}
    if (video.parent/'draft_gaps.json').exists():gaps=c.read(video.parent/'draft_gaps.json')
    if not offsets or len(offsets)!=len(inputs):raise ValueError('Нет точной карты глав: соберите черновой фильм новой кнопкой')
    scenes=[]
    for i,(entry,offset) in enumerate(zip(inputs,offsets),1):
        p=Path(entry['path']); info=c.read(p.parent/'review_report.json')
        if info['output_sha256']!=entry['sha256'] or c.digest(p)!=entry['sha256']:raise ValueError('Монтажная версия главы изменилась')
        n=int(info['chapter'])
        with (p.parent/'timeline_approx.csv').open(encoding='utf-8-sig',newline='') as f:
            for row in csv.DictReader(f):
                shot=int(row['shot']); scenes.append({'chapter':n,'shot':shot,'start':offset+float(row['start_seconds']),'end':offset+float(row['end_seconds']),'placeholder':shot in gaps.get(f'{n:02}',[])})
    return report['sha256'],scenes

HTML='''<!doctype html><html lang="ru"><meta charset="utf-8"><title>АТЛАС ZERO — режиссёрская приёмка</title><style>body{background:#17191d;color:#eee;font:17px system-ui;margin:20px auto;max-width:1150px;padding:0 15px}video{width:100%;max-height:67vh;background:black}button,input{font:inherit;padding:9px;margin:5px}input{width:45%}#marks{white-space:pre-wrap}button{cursor:pointer}</style><h2>Режиссёрская приёмка полного фильма</h2><video id="v" controls preload="metadata" src="video"></video><p id="scene">Загрузка карты…</p><input id="note" placeholder="Причина замены (необязательно)"><button id="flag">Под замену (F8)</button><button id="undo">Снять отметку</button><span id="status"></span><h3>Очередь замен</h3><div id="marks"></div><script>
const v=document.querySelector('#v'),note=document.querySelector('#note'),status=document.querySelector('#status');let scenes=[],marks={};const key=s=>s.chapter+':'+s.shot;const current=()=>scenes.find(s=>v.currentTime>=s.start&&v.currentTime<s.end);function paint(){let s=current();document.querySelector('#scene').textContent=s?`Глава ${s.chapter} · кадр ${s.shot} · ${v.currentTime.toFixed(2)} с`+(s.placeholder?' · ВРЕМЕННЫЙ КАДР':'')+(marks[key(s)]?' · ПОД ЗАМЕНУ':''):'Вне карты сцены';document.querySelector('#marks').textContent=Object.values(marks).map(x=>`Глава ${x.chapter}, кадр ${x.shot}, ${x.time.toFixed(2)} с — ${x.note}`).join('\\n')||'Нет замечаний';}async function change(remove){let s=current();if(!s)return;try{let r=await fetch('mark',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({time:v.currentTime,note:note.value,remove})});if(!r.ok)throw Error(await r.text());marks=await r.json();note.value='';status.textContent='Сохранено на диск';paint()}catch(e){status.textContent='Ошибка сохранения: '+e.message}}document.querySelector('#flag').onclick=()=>change(false);document.querySelector('#undo').onclick=()=>change(true);document.addEventListener('keydown',e=>{if(e.key==='F8'){e.preventDefault();if(!e.repeat)change(false)}});v.ontimeupdate=paint;fetch('map').then(r=>r.json()).then(x=>{scenes=x.scenes;marks=x.marks;paint()}).catch(e=>status.textContent=e.message);</script></html>'''

def review(studio):
    base=studio.pp(); marker=base/'last_director_draft.json'
    if not marker.is_file():marker=base/'last_film.json'
    if not marker.is_file():raise ValueError('Сначала соберите черновой фильм')
    video=Path(c.read(marker)['path']);sha,scenes=load_map(video);notes=video.parent/'director_replacements.json'; lock=threading.Lock(); token=uuid.uuid4().hex
    def read_marks():
        if not notes.exists():return {}
        data=c.read(notes)
        if data['film_sha256']!=sha:raise ValueError('Замечания другой версии фильма')
        return data['marks']
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*a):pass
        def send_data(self,body,typ='application/json',code=200):
            self.send_response(code);self.send_header('Content-Type',typ);self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(body)
        def do_GET(self):
            if self.path==f'/{token}/':return self.send_data(HTML.encode(),'text/html; charset=utf-8')
            if self.path==f'/{token}/map':
                with lock:return self.send_data(json.dumps({'scenes':scenes,'marks':read_marks()},ensure_ascii=False).encode())
            if self.path!=f'/{token}/video':return self.send_error(404)
            size=video.stat().st_size; start=0;end=size-1;rg=self.headers.get('Range');code=200
            if rg:
                m=re.fullmatch(r'bytes=(\d+)-(\d*)',rg)
                if not m:return self.send_error(416)
                start=int(m[1]);end=min(end,int(m[2])) if m[2] else end;code=206
                if start>end:return self.send_error(416)
            self.send_response(code);self.send_header('Content-Type','video/mp4');self.send_header('Accept-Ranges','bytes');self.send_header('Content-Length',str(end-start+1))
            if code==206:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
            self.end_headers()
            try:
                with video.open('rb') as f:
                    f.seek(start);left=end-start+1
                    while left:
                        b=f.read(min(left,1024*1024))
                        if not b:break
                        self.wfile.write(b);left-=len(b)
            except (BrokenPipeError,ConnectionResetError):pass
        def do_POST(self):
            if self.path!=f'/{token}/mark':return self.send_error(404)
            if self.headers.get('Origin')!=f'http://127.0.0.1:{self.server.server_port}':return self.send_error(403)
            try:
                length=int(self.headers['Content-Length']);assert 0<length<=8192
                data=json.loads(self.rfile.read(length));t=float(data['time']);s=next(x for x in scenes if x['start']<=t<x['end']);k=f"{s['chapter']}:{s['shot']}"
                with lock:
                    marks=read_marks()
                    if data.get('remove'):marks.pop(k,None)
                    else:marks[k]={**s,'time':t,'note':str(data.get('note','') or marks.get(k,{}).get('note',''))[:2000]}
                    c.write(notes,{'film_sha256':sha,'film':str(video),'marks':marks});body=json.dumps(marks,ensure_ascii=False).encode()
                self.send_data(body)
            except Exception as e:self.send_data(str(e).encode(),'text/plain; charset=utf-8',400)
    old=getattr(studio,'_az_review_server',None)
    if old:old.shutdown();old.server_close()
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);studio._az_review_server=server;threading.Thread(target=server.serve_forever,daemon=True).start();url=f'http://127.0.0.1:{server.server_port}/{token}/';webbrowser.open(url);mb.showinfo('Режиссёрская приёмка','Фильм открыт в браузере. F8 — отметить кадр. Замечания сохраняются автоматически:\n'+str(notes)+'\nНе закрывайте АЗ во время просмотра.',parent=studio)
