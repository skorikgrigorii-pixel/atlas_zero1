"""ATLAS ZERO: per-character, per-outfit references with approved-portrait image editing.

No network calls unless the user clicks Generate and confirms. This module
creates files only in REFERENCES, never changes the screenplay or its approvals.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import shutil
import threading
import uuid

COSTUMES = {
    'home': ('Домашний', 'Modest everyday home dress or clothing, England 1878, appropriate to the character and story.'),
    'travel': ('Дорожный', 'Historically accurate Victorian travelling outfit, outerwear appropriate for the journey.'),
    'day': ('Дневной / поместье', 'Refined Victorian daytime clothing appropriate to the character and English manor.'),
    'evening': ('Вечерний', 'Historically accurate elegant evening clothing, English aristocratic social occasion.'),
    'garden': ('Прогулочный', 'Practical but elegant outdoor country walking clothing, England 1878.'),
    'study': ('Кабинетный', 'Less formal Victorian attire appropriate to a private study.'),
    'wedding': ('Свадебный', 'Period-appropriate Victorian wedding attire, England 1878.'),
}
BASE_SLOTS = {'portrait': 'Портрет', 'fullbody': 'Полный рост'}


def _write_json(path, obj):
    from az_reference_studio import _atomic
    _atomic(path, obj)


def _approved_image(folder: Path, object_id: str, slot: str):
    # New format: references stored in individual, immutable slot directories.
    manifest = folder / object_id / 'SLOTS' / slot / 'approved.json'
    if manifest.is_file():
        data = json.loads(manifest.read_text(encoding='utf-8-sig'))
        path = manifest.parent / data.get('filename', '')
        if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == data.get('sha256'):
            return path
        raise ValueError(f'Утверждённый референс {slot} повреждён или отсутствует')
    # Legacy approved portrait/full-body remain usable, not modified.
    alias = {'portrait': 'portrait', 'fullbody': 'fullbody'}.get(slot)
    if alias:
        manifest = folder / object_id / ('approved_' + alias + '.json')
        if manifest.is_file():
            data = json.loads(manifest.read_text(encoding='utf-8-sig'))
            path = folder / object_id / data.get('filename', '')
            if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == data.get('sha256'):
                return path
            raise ValueError(f'Утверждённый референс {slot} повреждён или отсутствует')
    return None


def _slots_for(group, obj):
    if group == 'Персонажи':
        # Every character may have multiple costumes; these are stable reusable slot names.
        return [('portrait','Портрет'), ('fullbody','Полный рост')] + [
            ('costume_'+k, 'Костюм: '+v[0]) for k,v in COSTUMES.items()
        ]
    return [('location','Локация')] if group == 'Локации' else [('prop','Реквизит')]


def _default_prompt(group, obj, slot):
    name = obj.get('name', obj.get('description',''))
    appearance = obj.get('appearance','')
    extra = obj.get('biography','') if group == 'Персонажи' else obj.get('continuity','')
    if slot == 'portrait': framing = 'Head-and-shoulders portrait, clear face, three-quarter view.'
    elif slot == 'fullbody': framing = 'Full body, shoes fully visible, neutral standing pose.'
    elif slot.startswith('costume_'):
        costume = COSTUMES[slot[len('costume_'):]][1]
        framing = 'Full body, head to toe. ' + costume
    elif slot == 'location': framing = 'Wide establishing view, repeatable and consistent architecture.'
    else: framing = 'One clear prop in a historically authentic interior.'
    return (
        'Photorealistic cinematic Victorian England, 1878. One standalone image, '
        'no collage, no captions, no text, no watermark. '+framing+'\n'
        f'Subject: {name}. Physical description: {appearance}. Context: {extra}.\n'
        'Historically accurate materials and design. Natural anatomy, film lighting. '
        'For costume and full-body images: preserve the exact facial identity, age and hair '
        'of the approved portrait supplied as the reference image. Change clothing only.'
    )


def open_reference_window_v2(parent, repo, project):
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox as mb
    from az_reference_studio import MODELS, _key, _image_request

    root = Path(repo)
    base = project.folder / 'REFERENCES'
    base.mkdir(parents=True,exist_ok=True)
    concept = project.state.get('results',{}).get('concept',{})
    items = []
    for group,key in [('Персонажи','characters'),('Локации','locations'),('Реквизит','props')]:
        for obj in concept.get(key,[]): items.append((group,obj))
    if not items: raise ValueError('В художественной концепции нет объектов для референсов')

    win = tk.Toplevel(parent)
    win.title('ATLAS ZERO — Референсы и костюмы · '+project.project)
    win.geometry('1250x820')
    win.minsize(900,620)
    top = ttk.Frame(win,padding=10)
    top.pack(fill='both',expand=True)
    ttk.Label(top,text='Библиотека референсов · '+project.project,font=('Segoe UI',15,'bold')).pack(anchor='w')
    ttk.Label(top,text='Отдельный слот для каждого костюма. Смена одежды — только по утверждённому портрету.').pack(anchor='w')
    pan = ttk.Panedwindow(top,orient='horizontal')
    pan.pack(fill='both',expand=True,pady=8)
    left = ttk.Frame(pan); right=ttk.Frame(pan)
    pan.add(left,weight=1); pan.add(right,weight=3)
    selection = tk.Listbox(left,exportselection=False,width=40)
    selection.pack(fill='both',expand=True)
    for group,obj in items:
        label=obj.get('name') or obj.get('description','')[:42]
        selection.insert('end',f'{group}: {label} [{obj["id"]}]')

    controls=ttk.Frame(right);controls.pack(fill='x')
    ttk.Label(controls,text='Образ:').pack(side='left')
    slot_var=tk.StringVar();slot_box=ttk.Combobox(controls,textvariable=slot_var,state='readonly',width=29)
    slot_box.pack(side='left',padx=4)
    ttk.Label(controls,text='OpenAI:').pack(side='left',padx=(12,2))
    model_var=tk.StringVar(value=MODELS[0]);ttk.Combobox(controls,textvariable=model_var,values=MODELS,state='readonly',width=27).pack(side='left')

    desc=tk.Text(right,height=6,wrap='word',undo=True)
    desc.pack(fill='x',pady=(7,3))
    buttons=ttk.Frame(right);buttons.pack(fill='x',pady=3)
    ttk.Label(right,text='Кандидаты текущего образа:').pack(anchor='w')
    candidates=tk.Listbox(right,height=4,exportselection=False)
    candidates.pack(fill='x')
    preview=tk.Label(right,text='Нет изображения',relief='groove',anchor='center')
    preview.pack(fill='both',expand=True,pady=5)
    status=tk.StringVar();ttk.Label(right,textvariable=status,wraplength=800).pack(anchor='w',pady=3)

    busy=[False]; shown=[[]]; rendered=[None]
    current=[None,None]; changing=[False]

    def chosen():
        ix=selection.curselection()
        if not ix: raise ValueError('Выберите объект слева')
        return items[ix[0]]

    def current_id():
        return chosen()[1]['id']

    def slot_id():
        for code,label in _slots_for(*chosen()):
            if label == slot_var.get(): return code
        raise ValueError('Выберите образ')

    def slot_dir(obj_id=None, slot=None):
        return base/(obj_id or current_id())/'SLOTS'/(slot or slot_id())

    def save_text():
        if changing[0] or current[0] is None: return
        directory=slot_dir(current[0],current[1]);directory.mkdir(parents=True,exist_ok=True)
        (directory/'prompt.txt').write_text(desc.get('1.0','end-1c'),encoding='utf-8')

    def load_text():
        group,obj=chosen(); sid=slot_id();directory=slot_dir()
        path=directory/'prompt.txt'
        value=path.read_text(encoding='utf-8-sig') if path.is_file() else _default_prompt(group,obj,sid)
        desc.delete('1.0','end');desc.insert('1.0',value)
        current[:]=[obj['id'],sid]

    def view_image(path):
        if path is None:
            preview.config(image='',text='Нет изображения');rendered[0]=None;return
        try:
            from PIL import Image,ImageTk
            with Image.open(path) as im:
                im.thumbnail((760,430));im=im.copy()
            image=ImageTk.PhotoImage(im)
            rendered[0]=image;preview.config(image=image,text='')
        except Exception as ex:
            preview.config(image='',text='Предпросмотр недоступен: '+str(ex));rendered[0]=None

    def listed_files():
        group,obj=chosen(); sid=slot_id();directory=slot_dir()
        files=sorted(directory.glob('candidate_*.png'),key=lambda p:p.stat().st_mtime,reverse=True)
        # Existing imported images from original module, visible in appropriate slot only.
        if sid in ('portrait','fullbody'):
            legacy=base/obj['id']
            names=('Emilia_portrait_candidate.png',) if sid=='portrait' else ('Emilia_fullbody_candidate.png',)
            files.extend(p for p in (legacy/n for n in names) if p.is_file())
        return files

    def refresh():
        try: directory=slot_dir(); sid=slot_id(); oid=current_id()
        except Exception: return
        shown[0]=listed_files()
        candidates.delete(0,'end')
        for path in shown[0]:candidates.insert('end',path.name)
        approved=_approved_image(base,oid,sid)
        if approved:
            status.set('УТВЕРЖДЕНО: '+approved.name+' | Слот: '+sid)
        else:
            status.set('Не утверждено | Слот: '+sid+' | Кандидатов: '+str(len(shown[0])))
        if shown[0]:
            candidates.selection_set(0);view_image(shown[0][0])
        else:view_image(approved)

    def current_candidate():
        i=candidates.curselection()
        return shown[0][i[0]] if i and i[0]<len(shown[0]) else None

    def changed_object(_=None):
        if changing[0]: return
        try: group,obj=chosen()
        except Exception:return
        save_text();changing[0]=True
        slots=_slots_for(group,obj); slot_box['values']=[label for _,label in slots]
        slot_var.set(slots[0][1]);changing[0]=False
        load_text();refresh()

    def changed_slot(_=None):
        if changing[0]:return
        save_text();changing[0]=True
        load_text();changing[0]=False;refresh()

    selection.bind('<<ListboxSelect>>',changed_object)
    slot_box.bind('<<ComboboxSelected>>',changed_slot)
    candidates.bind('<<ListboxSelect>>',lambda e:view_image(current_candidate()))

    def paste_prompt():
        try:
            value=win.clipboard_get()
            if not str(value).strip():raise ValueError('Буфер пуст')
            desc.delete('1.0','end');desc.insert('1.0',value)
            save_text();desc.focus_set();status.set('Промпт вставлен и сохранён для выбранного образа')
        except Exception as ex:mb.showerror('Промпт',str(ex),parent=win)

    def load_prompt():
        name=filedialog.askopenfilename(parent=win,filetypes=[('TXT','*.txt'),('Все файлы','*.*')])
        if not name:return
        try:
            text=Path(name).read_text(encoding='utf-8-sig')
            desc.delete('1.0','end');desc.insert('1.0',text)
            save_text();status.set('Промпт загружен и сохранён')
        except Exception as ex:mb.showerror('TXT',str(ex),parent=win)

    def select_all(event):
        desc.tag_add('sel','1.0','end-1c');return 'break'
    # Native Tk paste works with keyboard layout; explicit paste button always available.
    desc.bind('<Control-a>',select_all)
    desc.bind('<Control-A>',select_all)

    def add_image():
        file=filedialog.askopenfilename(parent=win,filetypes=[('Изображения','*.png *.jpg *.jpeg *.webp')])
        if not file:return
        try:
            from PIL import Image
            directory=slot_dir();directory.mkdir(parents=True,exist_ok=True)
            target=directory/('candidate_'+uuid.uuid4().hex[:12]+'.png')
            with Image.open(file) as im:im.convert('RGB').save(target,'PNG')
            save_text();refresh();status.set('Кандидат импортирован: '+target.name)
        except Exception as ex:mb.showerror('Импорт',str(ex),parent=win)

    def approve():
        try:
            path=current_candidate()
            if path is None:raise ValueError('Выберите кандидата')
            group,obj=chosen();sid=slot_id();directory=slot_dir()
            approved=_approved_image(base,obj['id'],sid)
            if approved:
                raise ValueError('Этот образ уже утверждён. Перезапись запрещена; используйте отдельный слот или версионирование.')
            if not mb.askyesno('Утверждение',f'Утвердить {path.name} для образа «{slot_var.get()}»?\nСценарий не меняется.',parent=win):return
            directory.mkdir(parents=True,exist_ok=True)
            dest=directory/('approved_image_'+uuid.uuid4().hex[:10]+'.png')
            shutil.copy2(path,dest)
            _write_json(directory/'approved.json',{
                'object_id':obj['id'],'slot':sid,'label':slot_var.get(),
                'filename':dest.name,'sha256':hashlib.sha256(dest.read_bytes()).hexdigest(),
                'prompt':desc.get('1.0','end-1c')
            })
            save_text();refresh();status.set('УТВЕРЖДЕНО: '+slot_var.get())
        except Exception as ex:mb.showerror('Утверждение',str(ex),parent=win)

    def generate():
        try:
            if busy[0]:raise ValueError('Запрос уже выполняется')
            group,obj=chosen();sid=slot_id()
            prompt=desc.get('1.0','end-1c').strip()
            if len(prompt)<30:raise ValueError('Промпт слишком короткий')
            source=None
            if group=='Персонажи' and sid!='portrait':
                source=_approved_image(base,obj['id'],'portrait')
                if source is None:
                    raise ValueError('Сначала утвердите портрет персонажа. Без него смена одежды заблокирована.')
            action=('редактирование по УТВЕРЖДЁННОМУ портрету '+source.name) if source else 'генерация нового изображения'
            if not mb.askyesno('ПЛАТНЫЙ API',
                'Ровно ОДИН платный запрос к OpenAI Image API.\n'
                f'Персонаж/объект: {obj.get("name",obj.get("id"))}\nОбраз: {slot_var.get()}\n'
                f'Модель: {model_var.get()}\nИсточник: {action}\n'
                'Точная стоимость заранее неизвестна. Продолжить?',parent=win):return
            key=_key(root)
            if not key:raise ValueError('Не найден OPENAI_API_KEY')
            directory=slot_dir();directory.mkdir(parents=True,exist_ok=True)
            save_text();output=directory/('candidate_'+uuid.uuid4().hex[:12]+'.png')
            size='1536x1024' if sid=='location' else '1024x1536'
            model=model_var.get()
            busy[0]=True;status.set('Выполняется один запрос OpenAI...')
            def worker():
                try:
                    data=_image_request(key,model,prompt,source,size)
                    output.write_bytes(data)
                    win.after(0,lambda:finish(None,output))
                except Exception as ex:
                    msg=str(ex);win.after(0,lambda:finish(msg,None))
            threading.Thread(target=worker,daemon=True).start()
        except Exception as ex:mb.showerror('Генерация',str(ex),parent=win)

    def finish(error,path):
        busy[0]=False
        if error:
            status.set('Ошибка генерации');mb.showerror('OpenAI',error,parent=win)
        else:
            refresh();status.set('Создан кандидат '+path.name+'; требуется утверждение')

    ttk.Button(buttons,text='Вставить промпт',command=paste_prompt).pack(side='left',padx=2)
    ttk.Button(buttons,text='Загрузить TXT',command=load_prompt).pack(side='left',padx=2)
    ttk.Button(buttons,text='Сохранить промпт',command=save_text).pack(side='left',padx=2)
    ttk.Button(buttons,text='Импорт изображения',command=add_image).pack(side='left',padx=2)
    ttk.Button(buttons,text='Генерировать 1 кадр (API)',command=generate).pack(side='left',padx=2)
    ttk.Button(buttons,text='Утвердить выбранный',command=approve).pack(side='left',padx=2)

    selection.selection_set(0)
    changed_object()
    def close():
        save_text();win.destroy()
    win.protocol('WM_DELETE_WINDOW',close)
    return win
