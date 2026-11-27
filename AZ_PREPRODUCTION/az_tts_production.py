"""ATLAS ZERO: opt-in narrated Spanish chapters with durable approvals and resume.
No API calls during import, preview, approval or installation.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
from urllib import request, error, parse
from datetime import datetime, timezone
import uuid

VOICE_ID_DEFAULT = 'XJPGNjKfwXiN0kGtutbV'
MODEL_ID = 'eleven_multilingual_v2'
OUTPUT_FORMAT = 'mp3_44100_128'
MAX_CHARS = 3500


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _atomic_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    temp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8')
    os.replace(temp,path)


def _read_json(path, default=None):
    if path.exists():
        return json.loads(path.read_text(encoding='utf-8-sig'))
    return default


def _api_key(repo: Path):
    value=os.environ.get('ELEVENLABS_API_KEY','').strip()
    if value: return value
    for env in (repo/'.env',repo/'AZ_PREPRODUCTION'/'.env'):
        if env.is_file():
            for line in env.read_text(encoding='utf-8-sig').splitlines():
                if line.strip().startswith('ELEVENLABS_API_KEY='):
                    return line.partition('=')[2].strip().strip('"\'')
    return None


def _chapter_source(project_folder: Path, n:int) -> Path:
    # Curated review text takes precedence, without modifying translated originals.
    paths=(project_folder/'ES_TTS_REVIEW'/f'ES_CH{n:02}.txt',
           project_folder/'ES_TRANSLATION_DRAFT'/f'ES_CH{n:02}.txt')
    return next((p for p in paths if p.is_file()), paths[0])


def _clean_for_tts(raw:str) -> str:
    """Strip navigation markers, not narration or character dialogue."""
    text=raw.replace('\r\n','\n').replace('\r','\n').lstrip('\ufeff')
    lines=text.splitlines()
    while lines and not lines[0].strip():lines.pop(0)
    while lines and (re.fullmatch(r'=*\s*CAP[IÍ]TULO\s+\d+\s*=*', lines[0].strip(),re.I)
                     or re.fullmatch(r'Cap[ií]tulo\s+(?:\d+|primero|segundo|tercero|cuarto|quinto|sexto|s[eé]ptimo|octavo|noveno)\s*\.\s*[^\n]*',lines[0].strip(),re.I)):
        lines.pop(0)
        while lines and not lines[0].strip():lines.pop(0)
    result='\n'.join(lines).strip()
    if not result: raise ValueError('Пустой текст главы')
    # Do not silently remove arbitrary narrative paragraphs or stage directions.
    return result


def _split_long(paragraph:str,limit:int):
    if len(paragraph)<=limit:return [paragraph]
    sentences=re.split(r'(?<=[.!?…])\s+(?=[—«\"A-ZÁÉÍÓÚÑ¿¡])',paragraph)
    parts=[];current=''
    for sentence in sentences:
        if len(sentence)>limit:
            if current:parts.append(current);current=''
            # Rare pathological long sentence: use word boundaries.
            for word in sentence.split(' '):
                if len(word)>limit:raise ValueError('Одно слово длиннее лимита TTS')
                if len(current)+len(word)+1>limit and current:
                    parts.append(current);current=''
                current=(current+' '+word).strip()
        elif len(current)+len(sentence)+1>limit:
            if current:parts.append(current)
            current=sentence
        else:current=(current+' '+sentence).strip()
    if current:parts.append(current)
    return parts


def _chunks(text:str,limit:int=MAX_CHARS):
    chunks=[];current=''
    for para in re.split(r'\n\s*\n',text.strip()):
        for segment in _split_long(para.strip(),limit):
            if current and len(current)+len(segment)+2>limit:
                chunks.append(current);current=''
            current=(current+'\n\n'+segment).strip()
    if current:chunks.append(current)
    assert chunks and all(0<len(c)<=limit for c in chunks)
    return chunks


def _approved(project_folder:Path, chapter:int, content:str):
    path=project_folder/'ES_TTS_OUTPUT'/'approved_texts.json'
    approval=_read_json(path,{})
    return approval.get(f'{chapter:02}')==_sha(content.encode('utf-8'))


def _approve_texts(project_folder:Path, chapters):
    p=project_folder/'ES_TTS_OUTPUT'/'approved_texts.json'
    data=_read_json(p,{})
    for chapter in chapters:
        source=_chapter_source(project_folder,chapter)
        text=_clean_for_tts(source.read_text(encoding='utf-8-sig'))
        data[f'{chapter:02}']=_sha(text.encode('utf-8'))
    _atomic_json(p,data)


def _part_paths(out:Path,n:int,i:int,chunk:str,voice:str):
    digest=_sha((voice+'\0'+MODEL_ID+'\0'+OUTPUT_FORMAT+'\0'+chunk).encode())
    prefix=out/f'CH{n:02}'/f'part_{i:03}_{digest[:12]}'
    return prefix.with_suffix('.mp3'),prefix.with_suffix('.json'),digest


def _get_pending(out:Path):
    return _read_json(out/'inflight.json',{})


def _append_event(out:Path, event:str, **extra):
    out.mkdir(parents=True,exist_ok=True)
    record={'timestamp_utc':datetime.now(timezone.utc).isoformat(),'event':event,**extra}
    with (out/'events.jsonl').open('a',encoding='utf-8') as f:
        f.write(json.dumps(record,ensure_ascii=False)+'\n')


def _valid_part(mp3:Path,meta:Path,digest:str):
    if not mp3.is_file() or not meta.is_file():return False
    info=_read_json(meta,{})
    return info.get('input_sha256')==digest and info.get('audio_sha256')==_sha(mp3.read_bytes())


def _voice_request(repo: Path, api_key: str, voice: str, chunk: str) -> bytes:
    """Synthesize through the existing AZ ElevenLabsVoiceProviderRC2.

    The paid-call authorization is scoped to a child process. Provider retries
    are disabled because ambiguous network failures may already be billable.
    """
    import sys
    import tempfile
    # File-backed input avoids command-line leaks of narration and secrets.
    with tempfile.TemporaryDirectory(prefix='az_voice_provider_') as tmp:
        temp_dir=Path(tmp)
        source=temp_dir/'text.txt'
        target=temp_dir/'voice.mp3'
        source.write_text(chunk,encoding='utf-8')
        env=os.environ.copy()
        env['ELEVENLABS_API_KEY']=api_key
        env['AZ_ENABLE_LIVE_API']='1'
        env['AZ_ALLOW_PAID_CALLS']='1'
        worker=Path(__file__).with_name('az_existing_voice_worker.py')
        proc=subprocess.run([sys.executable,str(worker),str(repo),voice,str(source),str(target)],
                            env=env,capture_output=True,text=True,encoding='utf-8',errors='replace')
        if proc.returncode!=0:
            raise RuntimeError('Existing ElevenLabs provider failed: '+proc.stderr[-1600:])
        if not target.is_file() or target.stat().st_size<1000:
            raise RuntimeError('Existing ElevenLabs provider did not save a valid MP3')
        return target.read_bytes()


def _ffmpeg():
    path=shutil.which('ffmpeg')
    if path:return path
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:return None


def _concat(files, target:Path):
    ff=_ffmpeg()
    if not ff:raise RuntimeError('Для сборки MP3 нужен FFmpeg в PATH или imageio-ffmpeg')
    target.parent.mkdir(parents=True,exist_ok=True)
    listing=target.with_suffix('.ffconcat')
    listing.write_text('ffconcat version 1.0\n'+''.join("file '"+p.resolve().as_posix().replace("'","'\\''")+"'\n" for p in files),encoding='utf-8')
    temp=target.with_name(target.stem+'.working.mp3')
    result=subprocess.run([str(ff),'-hide_banner','-loglevel','error','-y','-safe','0','-f','concat','-i',str(listing),'-c','copy',str(temp)],capture_output=True,text=True)
    if result.returncode!=0 or not temp.is_file():
        raise RuntimeError('Ошибка сборки FFmpeg: '+result.stderr[-650:])
    os.replace(temp,target)
    listing.unlink(missing_ok=True)
    return target


def _plan(project_folder:Path,chapters,voice:str):
    out=project_folder/'ES_TTS_OUTPUT'
    jobs=[];all_part_files={};chars=0;reused=0;uncertain=[]
    pending=_get_pending(out)
    for n in chapters:
        src=_chapter_source(project_folder,n)
        if not src.is_file():raise ValueError('Нет текста ES главы '+str(n))
        text=_clean_for_tts(src.read_text(encoding='utf-8-sig'))
        if not _approved(project_folder,n,text):raise ValueError(f'Глава {n:02} ещё не утверждена для озвучки')
        parts=_chunks(text);files=[]
        for i,chunk in enumerate(parts,1):
            mp3,meta,digest=_part_paths(out,n,i,chunk,voice);files.append(mp3)
            if _valid_part(mp3,meta,digest):reused+=1;continue
            if digest in pending:uncertain.append((n,i));continue
            jobs.append({'chapter':n,'part':i,'chunk':chunk,'path':mp3,'meta':meta,'digest':digest})
            chars+=len(chunk)
        all_part_files[n]=files
    return {'jobs':jobs,'files':all_part_files,'chars':chars,'reused':reused,'uncertain':uncertain}


def _run(project_folder:Path,repo:Path,chapters,voice:str,progress,stopping):
    out=project_folder/'ES_TTS_OUTPUT';plan=_plan(project_folder,chapters,voice)
    if plan['uncertain']:
        raise RuntimeError('Есть неопределённые прошлые запросы. Проверьте журнал и расходы перед повтором: '+str(plan['uncertain']))
    api_key=_api_key(repo)
    if plan['jobs'] and not api_key:raise RuntimeError('Не найден ELEVENLABS_API_KEY в .env или окружении')
    for index,job in enumerate(plan['jobs'],1):
        if stopping.is_set():break
        n=job['chapter'];p=job['part'];digest=job['digest']
        progress(f'CH{n:02}, часть {p}, запрос {index}/{len(plan["jobs"])}')
        pending=_get_pending(out)
        pending[digest]={'chapter':n,'part':p,'started_at':datetime.now(timezone.utc).isoformat()}
        _atomic_json(out/'inflight.json',pending)
        _append_event(out,'request_started',chapter=n,part=p,chars=len(job['chunk']),digest=digest)
        try:
            audio=_voice_request(repo,api_key,voice,job['chunk'])
            mp3=job['path'];meta=job['meta'];mp3.parent.mkdir(parents=True,exist_ok=True)
            tmp=mp3.with_suffix('.partial');tmp.write_bytes(audio);os.replace(tmp,mp3)
            _atomic_json(meta,{'input_sha256':digest,'audio_sha256':_sha(audio),'chapter':n,'part':p,'chars':len(job['chunk']),'voice_id':voice,'model_id':MODEL_ID})
            del pending[digest];_atomic_json(out/'inflight.json',pending)
            _append_event(out,'request_complete',chapter=n,part=p,bytes=len(audio))
        except Exception as exc:
            _append_event(out,'request_uncertain',chapter=n,part=p,error_type=type(exc).__name__)
            raise
    completed=[]
    for n,files in plan['files'].items():
        if all(p.is_file() for p in files):
            _concat(files,out/f'{project_folder.name}_ES_CH{n:02}.mp3')
            completed.append(n)
    if not stopping.is_set() and len(completed)==len(chapters) and len(chapters)>0:
        # Full film only if all project chapters have complete MP3 files.
        all_sources=[]
        count=len(list((project_folder/'ES_TTS_REVIEW').glob('ES_CH[0-9][0-9].txt'))) or len(list((project_folder/'ES_TRANSLATION_DRAFT').glob('ES_CH[0-9][0-9].txt')))
        for n in range(1,count+1):
            f=out/f'{project_folder.name}_ES_CH{n:02}.mp3'
            if not f.is_file():break
            all_sources.append(f)
        if len(all_sources)==count and count>0:_concat(all_sources,out/f'{project_folder.name}_ES_FULL.mp3')
    progress('Остановлено' if stopping.is_set() else 'Озвучка завершена; файлы в ES_TTS_OUTPUT')
    return completed


def open_tts_window(parent,project,repo=None):
    import tkinter as tk
    from tkinter import ttk, messagebox as mb, simpledialog
    project_folder=Path(project.folder)
    repo=Path(repo) if repo else project_folder.parent.parent
    out=project_folder/'ES_TTS_OUTPUT'
    window=tk.Toplevel(parent);window.title('ATLAS ZERO — Озвучка ES · '+str(project.project))
    window.geometry('990x700');window.minsize(810,550)
    panel=ttk.Frame(window,padding=12);panel.pack(fill='both',expand=True)
    ttk.Label(panel,text='Озвучка ES · '+str(project.project),font=('Segoe UI',15,'bold')).pack(anchor='w')
    ttk.Label(panel,text='Только художественный текст и CTA. Заголовки исключены. Результаты требуют приёмки.',wraplength=900).pack(anchor='w')
    top=ttk.Frame(panel);top.pack(fill='x',pady=8)
    available=[n for n in range(1,100) if _chapter_source(project_folder,n).is_file()]
    if not available: raise ValueError('Не найдены испанские главы проекта')
    start=tk.StringVar(value=str(min(available)));end=tk.StringVar(value=str(max(available)));voice=tk.StringVar(value=VOICE_ID_DEFAULT)
    ttk.Label(top,text='Главы с').pack(side='left')
    ttk.Combobox(top,textvariable=start,values=[str(x) for x in available],width=4,state='readonly').pack(side='left',padx=3)
    ttk.Label(top,text='по').pack(side='left')
    ttk.Combobox(top,textvariable=end,values=[str(x) for x in available],width=4,state='readonly').pack(side='left',padx=3)
    ttk.Label(top,text='Голос ID').pack(side='left',padx=(16,3))
    ttk.Entry(top,textvariable=voice,width=30).pack(side='left',padx=3)
    ttk.Label(top,text=MODEL_ID).pack(side='left',padx=10)
    split=ttk.Panedwindow(panel,orient='horizontal');split.pack(fill='both',expand=True)
    left=ttk.Frame(split);right=ttk.Frame(split);split.add(left,weight=1);split.add(right,weight=4)
    chapter_list=tk.Listbox(left,exportselection=False)
    chapter_list.pack(fill='both',expand=True)
    preview=tk.Text(right,wrap='word',font=('Segoe UI',10));preview.pack(fill='both',expand=True)
    status=tk.StringVar(value='Выберите главу. Утвердите текст перед платной озвучкой.')
    ttk.Label(panel,textvariable=status,wraplength=910).pack(anchor='w',pady=6)
    progressbar=ttk.Progressbar(panel,mode='determinate');progressbar.pack(fill='x',pady=3)
    controls=ttk.Frame(panel);controls.pack(fill='x',pady=7)
    busy=[False];stop=threading.Event()
    def selected_range():
        a=int(start.get());b=int(end.get())
        if a>b:raise ValueError('Первый номер главы больше последнего')
        selection=list(range(a,b+1))
        if any(n not in available for n in selection):raise ValueError('В диапазоне отсутствуют главы')
        return selection
    def refresh():
        chapter_list.delete(0,'end')
        for n in available:
            source=_chapter_source(project_folder,n)
            label='Нет ES файла'
            if source.exists():
                clean=_clean_for_tts(source.read_text(encoding='utf-8-sig'))
                label=('Утверждён' if _approved(project_folder,n,clean) else 'На проверке')+' · '+str(len(clean))+' знаков'
                mp3=out/f'{project_folder.name}_ES_CH{n:02}.mp3'
                if mp3.exists():label+=' · MP3 готов'
            chapter_list.insert('end',f'{n:02}: {label}')
    def show_selected(_=None):
        idx=chapter_list.curselection()
        if not idx:return
        n=available[idx[0]];source=_chapter_source(project_folder,n)
        preview.delete('1.0','end')
        if source.is_file():preview.insert('1.0',_clean_for_tts(source.read_text(encoding='utf-8-sig')))
    chapter_list.bind('<<ListboxSelect>>',show_selected)
    def approve():
        if busy[0]:return
        try:
            nums=selected_range()
            for n in nums:
                if not _chapter_source(project_folder,n).exists():raise ValueError(f'Нет файла ES_CH{n:02}.txt')
            message=f'Вы прочитали и утверждаете ТЕКСТ для ElevenLabs, главы {nums[0]}–{nums[-1]}?\n\nНовые вызовы API этим действием не выполняются. Исправление текста после утверждения потребует повторной приёмки.'
            if not mb.askyesno('Утверждение текста',message,parent=window):return
            _approve_texts(project_folder,nums);refresh();status.set('Текст утверждён, главы '+str(nums))
        except Exception as ex:mb.showerror('Текст',str(ex),parent=window)
    def run():
        if busy[0]:return
        try:
            nums=selected_range();selected_voice=voice.get().strip()
            if not selected_voice:raise ValueError('Не задан ID голоса')
            info=_plan(project_folder,nums,selected_voice)
            if info['uncertain']:
                raise ValueError('Есть запросы с неопределённым результатом: '+str(info['uncertain'])+'; проверьте журнал и счёт ElevenLabs до повторного запуска')
            if info['jobs'] and not _ffmpeg():
                raise ValueError('FFmpeg не найден. Сначала настройте FFmpeg для сборки аудио.')
            msg=(f'Главы: {nums[0]}–{nums[-1]}\n'
                 f'Новых платных вызовов ElevenLabs: {len(info["jobs"])}\n'
                 f'Символов для платной озвучки: {info["chars"]}\n'
                 f'Уже сохранено частей: {info["reused"]}\n'
                 'Формат: '+OUTPUT_FORMAT+'\n\n'
                 'ChatGPT Plus НЕ покрывает стоимость ElevenLabs.\n'
                 'Разрешить выполнение?')
            if not mb.askyesno('Платная озвучка',msg,parent=window):return
            if info['jobs']:
                phrase=simpledialog.askstring('Подтверждение расходов','Введите APPROVE ES TTS для запуска платной генерации:',parent=window)
                if phrase!='APPROVE ES TTS':return
            busy[0]=True;stop.clear();progressbar['value']=0;progressbar['maximum']=max(1,len(info['jobs']))
            def callback(message):
                try:
                    def update(m=message):
                        status.set(m)
                        match=re.search(r'запрос (\d+)/(\d+)',m)
                        if match:progressbar['value']=int(match.group(1))-1
                    window.after(0,update)
                except RuntimeError:pass
            def worker():
                try:
                    completed=_run(project_folder,repo,nums,selected_voice,callback,stop)
                    def success():
                        busy[0]=False;refresh();status.set('Готовы главы: '+', '.join(str(x) for x in completed));progressbar['value']=progressbar['maximum']
                        mb.showinfo('ElevenLabs','Готовы главы: '+str(completed)+'\nПапка: '+str(out),parent=window)
                    window.after(0,success)
                except Exception as exc:
                    def fail(error_text=str(exc)):
                        busy[0]=False;refresh();status.set('ОШИБКА: '+error_text);mb.showerror('ElevenLabs',error_text,parent=window)
                    try:window.after(0,fail)
                    except RuntimeError:pass
            threading.Thread(target=worker,daemon=True).start()
        except Exception as ex:mb.showerror('План озвучки',str(ex),parent=window)
    def stop_run():
        stop.set();status.set('Остановка после текущего запроса...')
    def listen():
        nums=chapter_list.curselection();n=available[nums[0]] if nums else available[0]
        path=out/f'{project_folder.name}_ES_CH{n:02}.mp3'
        if not path.exists():mb.showinfo('Аудио','Глава ещё не озвучена',parent=window);return
        os.startfile(str(path))
    def open_folder():
        out.mkdir(exist_ok=True,parents=True)
        os.startfile(str(out))
    ttk.Button(controls,text='Утвердить текст глав',command=approve).pack(side='left',padx=3)
    ttk.Button(controls,text='Озвучить выбранные главы',command=run).pack(side='left',padx=3)
    ttk.Button(controls,text='Остановить',command=stop_run).pack(side='left',padx=3)
    ttk.Button(controls,text='Прослушать главу',command=listen).pack(side='left',padx=3)
    ttk.Button(controls,text='Папка MP3',command=open_folder).pack(side='left',padx=3)
    refresh();chapter_list.selection_set(0);show_selected()
    return window
