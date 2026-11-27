"""ATLAS ZERO: human-approved reference-image library for PRE-PRODUCTION.

No requests on import, load or preview. Network only from explicit Generate button.
"""
from __future__ import annotations
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import threading
import urllib.request
import urllib.error
import uuid

MODELS = ("gpt-image-2.5-sunburst", "gpt-image-2.5-flare")
KIND = ("Портрет", "Полный рост", "Костюм", "Локация", "Реквизит")


def _atomic(path: Path, payload):
    import tempfile
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=str(path.parent), suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as out:
            json.dump(payload, out, ensure_ascii=False, indent=2)
            out.flush(); os.fsync(out.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name): os.unlink(name)


def _key(repo: Path):
    key = os.environ.get('OPENAI_API_KEY', '').strip()
    if key: return key
    # .env is read, never written or echoed
    for path in (repo / '.env', repo / 'AZ_PREPRODUCTION' / '.env'):
        if path.is_file():
            for line in path.read_text(encoding='utf-8-sig').splitlines():
                line = line.strip()
                if line.startswith('OPENAI_API_KEY='):
                    return line.partition('=')[2].strip().strip('\"\'')
    return ''


def _image_request(key: str, model: str, prompt: str, source: Path | None, size: str):
    if model not in MODELS: raise ValueError('Недопустимая модель OpenAI')
    if not key: raise ValueError('Не найден OPENAI_API_KEY в окружении или .env')
    if source is None:
        payload = json.dumps({'model':model, 'prompt':prompt,'n':1,
                              'size':size,'quality':'high','output_format':'png'}).encode('utf-8')
        req = urllib.request.Request('https://api.openai.com/v1/images/generations',
           data=payload,headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'},method='POST')
    else:
        if source.suffix.lower() not in ('.png','.jpg','.jpeg','.webp'):
            raise ValueError('Для редактирования нужен PNG, JPG или WebP')
        boundary = 'azrefs'+uuid.uuid4().hex
        pieces=[]
        def field(name, value):
            pieces.append(('--'+boundary+'\r\nContent-Disposition: form-data; name="'+name+'"\r\n\r\n'+value+'\r\n').encode('utf-8'))
        for n,v in [('model',model),('prompt',prompt),('size',size),('quality','high'),('output_format','png')]: field(n,v)
        mime={'png':'image/png','jpg':'image/jpeg','jpeg':'image/jpeg','webp':'image/webp'}[source.suffix.lower().lstrip('.')]
        pieces.append(('--'+boundary+'\r\nContent-Disposition: form-data; name="image"; filename="reference'+source.suffix.lower()+'"\r\nContent-Type: '+mime+'\r\n\r\n').encode('utf-8'))
        pieces.append(source.read_bytes()); pieces.append(('\r\n--'+boundary+'--\r\n').encode())
        req = urllib.request.Request('https://api.openai.com/v1/images/edits',
           data=b''.join(pieces),headers={'Authorization':'Bearer '+key,'Content-Type':'multipart/form-data; boundary='+boundary},method='POST')
    try:
        with urllib.request.urlopen(req, timeout=240) as response:
            obj=json.load(response)
    except urllib.error.HTTPError as exc:
        detail=exc.read(1200).decode('utf-8','replace')
        raise RuntimeError(f'OpenAI HTTP {exc.code}: {detail}') from None
    items=obj.get('data') or []
    if not items or not items[0].get('b64_json'):
        raise RuntimeError('OpenAI не вернул изображение')
    image=base64.b64decode(items[0]['b64_json'])
    if not image.startswith(b'\x89PNG\r\n\x1a\n'):
        raise RuntimeError('Ответ OpenAI не является PNG')
    return image


def _candidates(folder: Path):
    return sorted((x for x in folder.glob('*.png') if x.is_file()), key=lambda x:x.stat().st_mtime, reverse=True)


def open_reference_window(parent, repo, project):
    from az_reference_studio_v3 import open_reference_window_v2
    return open_reference_window_v2(parent, repo, project)
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox as mb
    root=Path(repo)
    project_id=project.project
    folder=project.folder / 'REFERENCES'
    folder.mkdir(parents=True, exist_ok=True)
    concept=project.state.get('results',{}).get('concept',{})
    items=[]
    for group,key,label in [('Персонажи','characters','name'),('Локации','locations','description'),('Реквизит','props','description')]:
        for item in concept.get(key,[]):
            items.append((group,item))
    if not items: raise ValueError('В концепции пока нет персонажей, локаций и реквизита')
    win=tk.Toplevel(parent);win.title('ATLAS ZERO — Библиотека референсов · '+project_id)
    win.geometry('1110x750');win.minsize(850,600)
    top=ttk.Frame(win,padding=10);top.pack(fill='both',expand=True)
    ttk.Label(top,text='Библиотека референсов · '+project_id,font=('Segoe UI',15,'bold')).pack(anchor='w')
    ttk.Label(top,text='Отдельные изображения. Утверждение референса не изменяет сценарий. Платные вызовы — только по подтверждению.').pack(anchor='w')
    body=ttk.Panedwindow(top,orient='horizontal');body.pack(fill='both',expand=True,pady=8)
    left=ttk.Frame(body);right=ttk.Frame(body);body.add(left,weight=1);body.add(right,weight=3)
    selection=tk.Listbox(left,exportselection=False,width=42,height=17)
    selection.pack(fill='both',expand=True)
    for group,item in items:
        label=item.get('name') or item.get('description','')[:42]
        selection.insert('end',f'{group}: {label} [{item["id"]}]')
    kind=tk.StringVar(value='Портрет');model=tk.StringVar(value=MODELS[0]);status=tk.StringVar(value='Выберите объект и изображение')
    tabs=ttk.Frame(right);tabs.pack(fill='x')
    ttk.Label(tabs,text='Кадр:').pack(side='left')
    ttk.Combobox(tabs,textvariable=kind,values=KIND,width=14,state='readonly').pack(side='left',padx=3)
    ttk.Label(tabs,text='OpenAI:').pack(side='left',padx=(12,0))
    ttk.Combobox(tabs,textvariable=model,values=MODELS,width=26,state='readonly').pack(side='left',padx=3)
    desc=tk.Text(right,height=5,wrap='word');desc.pack(fill='x',pady=5)
    ttk.Label(right,text='Кандидаты (не утверждены автоматически):').pack(anchor='w')
    lb=tk.Listbox(right,height=5,exportselection=False);lb.pack(fill='x')
    preview=tk.Label(right,text='Изображение не выбрано',relief='groove',anchor='center');preview.pack(fill='both',expand=True,pady=5)
    ttk.Label(right,textvariable=status,wraplength=700).pack(anchor='w',pady=2)
    row=ttk.Frame(right);row.pack(fill='x',pady=7,before=preview)
    busy=[False]; shown=[[]]; rendered=[None]
    def chosen():
        idx=selection.curselection()
        if not idx: raise ValueError('Выберите персонажа, локацию или предмет слева')
        return items[idx[0]]
    def object_dir():
        group,obj=chosen()
        return folder / obj['id']
    def approved_path():
        labels={'Портрет':'portrait','Полный рост':'fullbody','Костюм':'costume','Локация':'location','Реквизит':'prop'}
        return object_dir() / ('approved_'+labels[kind.get()]+'.json')
    def current_candidate():
        idx=lb.curselection()
        return shown[0][idx[0]] if idx and idx[0]<len(shown[0]) else None
    def view_image(path):
        if path is None:
            preview.config(image='',text='Нет изображения');rendered[0]=None;return
        try:
            from PIL import Image, ImageTk
            im=Image.open(path);im.thumbnail((720,400))
            ph=ImageTk.PhotoImage(im);rendered[0]=ph;preview.config(image=ph,text='')
        except ImportError:
            try:
                ph=tk.PhotoImage(file=str(path));rendered[0]=ph
                preview.config(image=ph,text='')
            except Exception:
                preview.config(text='Файл: '+str(path)+'\nДля предпросмотра установите Pillow')
    def refresh():
        try: directory=object_dir()
        except Exception: return
        directory.mkdir(parents=True,exist_ok=True)
        shown[0]=_candidates(directory);lb.delete(0,'end')
        for f in shown[0]:lb.insert('end',f.name)
        approved=approved_path()
        msg=f'Кандидатов: {len(shown[0])}'
        if approved.is_file():
            data=json.loads(approved.read_text(encoding='utf-8'))
            msg+=' | Утверждён: '+str(data.get('filename'))
        status.set(msg)
        if shown[0]:lb.selection_set(0);view_image(shown[0][0])
        else:view_image(None)
    def set_prompt(_=None):
        try: group,obj=chosen()
        except Exception:return
        rule={'Портрет':'close-up portrait, clear face, shoulders, front 3/4 view',
              'Полный рост':'full body head-to-toe standing, visible feet, natural anatomy',
              'Костюм':'full-length historical costume study, one person, visible garment details',
              'Локация':'wide establishing shot of the location, consistent architecture',
              'Реквизит':'single isolated important prop in historically accurate environment'}[kind.get()]
        char=(obj.get('name','')+'; '+obj.get('appearance','')+'; '+obj.get('biography',''))
        base=char if group=='Персонажи' else (obj.get('description','')+'; '+obj.get('continuity',''))
        prompt=(f'Photorealistic cinematic still, England, year 1878, Victorian historical drama. '
                f'{rule}. Subject: {base}. Natural skin texture and believable historically accurate fabrics. '
                'Exactly one frame, no collage, no text, no captions, no grid, no watermark. '
                'Preserve the canonical identity and physical traits if a source image is supplied.')
        desc.delete('1.0','end');desc.insert('1.0',prompt)
        refresh()
    def select_cb(_=None):set_prompt()
    selection.bind('<<ListboxSelect>>',select_cb)
    kind.trace_add('write',lambda *_: set_prompt() if selection.curselection() else None)
    lb.bind('<<ListboxSelect>>',lambda _:view_image(current_candidate()))
    def add_image():
        try:
            group,obj=chosen()
            src=filedialog.askopenfilename(parent=win,title='Добавить референс-кандидат',filetypes=[('Изображения','*.png *.jpg *.jpeg *.webp')])
            if not src:return
            directory=object_dir();directory.mkdir(parents=True,exist_ok=True)
            from PIL import Image
            target=directory/('candidate_'+uuid.uuid4().hex[:10]+'.png')
            with Image.open(src) as im:im.convert('RGB').save(target,'PNG')
            refresh();status.set('Кандидат импортирован: '+target.name)
        except Exception as exc:mb.showerror('Импорт',str(exc),parent=win)
    def approve():
        try:
            path=current_candidate()
            if path is None:raise ValueError('Выберите изображение-кандидат')
            group,obj=chosen(); dest=approved_path()
            if not mb.askyesno('Утверждение','Утвердить '+path.name+' как канонический референс?\nСценарий не меняется.',parent=win):return
            _atomic(dest,{'object_id':obj['id'],'name':obj.get('name',obj.get('description','')),
                          'filename':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                          'kind':kind.get(),'prompt':desc.get('1.0','end-1c')})
            refresh();status.set('УТВЕРЖДЕНО: '+path.name)
        except Exception as exc:mb.showerror('Утверждение',str(exc),parent=win)
    def generate():
        try:
            if busy[0]:raise ValueError('Уже выполняется запрос')
            group,obj=chosen(); txt=desc.get('1.0','end-1c').strip()
            if len(txt)<30:raise ValueError('Заполните промпт')
            source=current_candidate()
            action='редактирование по изображению '+source.name if source else 'создание нового изображения'
            if not mb.askyesno('Платный вызов OpenAI',
                    f'Планируется ОДИН платный вызов OpenAI Image API.\nМодель: {model.get()}\nОперация: {action}.\n'
                    'Стоимость зависит от модели, размера и входного изображения.\n'
                    'Подписка ChatGPT не включает этот расход.\n\nРазрешить запрос?',parent=win):return
            key=_key(root)
            if not key:raise ValueError('Не найден OPENAI_API_KEY в окружении или .env')
            target_dir=object_dir();target_dir.mkdir(parents=True,exist_ok=True)
            output=target_dir/('candidate_'+uuid.uuid4().hex[:10]+'.png')
            mode=model.get();size='1536x1024' if kind.get()=='Локация' else '1024x1536'
            busy[0]=True;status.set('Отправлен 1 запрос OpenAI. Результат сохраняется в проект...')
            def worker():
                try:
                    data=_image_request(key,mode,txt,source,size)
                    output.write_bytes(data)
                    win.after(0,lambda:finish(None,output))
                except Exception as exc:
                    win.after(0,lambda e=str(exc):finish(e,None))
            threading.Thread(target=worker,daemon=True).start()
        except Exception as exc:mb.showerror('Генерация',str(exc),parent=win)
    def finish(err,path):
        busy[0]=False
        if err:
            status.set('Ошибка генерации')
            mb.showerror('OpenAI Image API',err,parent=win)
        else:
            refresh();status.set('Создан кандидат: '+path.name+'; требуется утверждение')
    ttk.Button(row,text='Импорт изображения',command=add_image).pack(side='left',padx=3)
    ttk.Button(row,text='Генерировать 1 кадр (API)',command=generate).pack(side='left',padx=3)
    ttk.Button(row,text='Утвердить выбранный',command=approve).pack(side='left',padx=3)

    def paste_prompt():
        try:
            value = win.clipboard_get()
            if not value.strip():
                raise ValueError("Clipboard is empty")
            desc.delete("1.0", "end")
            desc.insert("1.0", value)
            desc.focus_set()
        except Exception as exc:
            mb.showerror("Prompt", str(exc), parent=win)

    def load_prompt():
        from tkinter import filedialog
        name = filedialog.askopenfilename(
            parent=win,
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")]
        )
        if name:
            value = Path(name).read_text(encoding="utf-8-sig")
            desc.delete("1.0", "end")
            desc.insert("1.0", value)
            desc.focus_set()


    def ctrl_shortcut(event):
        key = event.keycode
        if key == 86:
            try:
                value = win.clipboard_get()
                try:
                    desc.delete("sel.first", "sel.last")
                except tk.TclError:
                    pass
                desc.insert("insert", value)
            except tk.TclError:
                mb.showerror(
                    "Clipboard",
                    "Clipboard has no text",
                    parent=win
                )
            return "break"
        if key == 65:
            desc.tag_add("sel", "1.0", "end-1c")
            desc.mark_set("insert", "1.0")
            return "break"

    desc.bind("<Control-KeyPress>", ctrl_shortcut)
    desc.bind("<Shift-Insert>", lambda e: desc.event_generate("<<Paste>>"))

    ttk.Button(
        row,
        text="Вставить промпт",
        command=paste_prompt
    ).pack(side="left", padx=3)

    ttk.Button(
        row,
        text="Загрузить TXT",
        command=load_prompt
    ).pack(side="left", padx=3)

    selection.selection_set(0);set_prompt()
    return win
