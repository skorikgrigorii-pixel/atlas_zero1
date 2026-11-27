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
    'home': ('Домашний', 'Modest everyday home clothing appropriate to the character, setting and story.'),
    'travel': ('Дорожный', 'Period- and setting-appropriate travelling outfit, outerwear suited to the journey.'),
    'day': ('Дневной / поместье', 'Daytime clothing appropriate to the character and story setting.'),
    'evening': ('Вечерний', 'Elegant evening clothing appropriate to the event and story setting.'),
    'garden': ('Прогулочный', 'Outdoor walking clothing appropriate to the character, location and era.'),
    'study': ('Кабинетный', 'Less formal clothing appropriate to a private indoor setting.'),
    'wedding': ('Свадебный', 'Wedding clothing appropriate to the character, setting and period.'),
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
    # Legacy V1 manifests: keep previously approved objects functional.
    if slot in ('location', 'prop'):
        legacy = folder / object_id / ('approved_' + slot + '.json')
        if legacy.is_file():
            data = json.loads(legacy.read_text(encoding='utf-8-sig'))
            path = legacy.parent / data.get('filename', '')
            if path.is_file() and _candidate_sha(path) == data.get('sha256'):
                return path
            raise ValueError('Legacy approved reference damaged: ' + object_id)
    return None


def _slots_for(group, obj):
    if group == 'Персонажи':
        # Every character may have multiple costumes; these are stable reusable slot names.
        return [('portrait','Портрет'), ('fullbody','Полный рост')] + [
            ('costume_'+k, 'Костюм: '+v[0]) for k,v in COSTUMES.items()
        ]
    return [('location','Локация')] if group == 'Локации' else [('prop','Реквизит')]


def _default_prompt(group, obj, slot, project=None, is_variant=False):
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
    brief = (project.state.get('brief', {}) if project is not None else {})
    concept = (project.state.get('results', {}).get('concept', {}) if project is not None else {})
    style = concept.get('style', 'cinematic realism')
    setting = brief.get('idea', '')[:700]
    change = ("EDIT THE SUPPLIED APPROVED MASTER IMAGE. Change only the specified "
              "weather, lighting or time of day. Keep the exact same building, number "
              "and placement of windows, roof, doors, stairs, facade materials, "
              "perspective and neighboring buildings. No redesign. " if is_variant else '')
    return (
        'One single photorealistic film frame, no collage, no text or watermark. '
        + framing + '\n'
        + 'Film visual style: ' + str(style)[:400] + '.\n'
        + 'Story setting: ' + str(setting) + '.\n'
        + 'Subject: ' + str(name) + '. Physical description: ' + str(appearance)
        + '. Continuity: ' + str(extra) + '.\n' + change
        + 'Maintain historical and physical consistency with the film. '
        + ('Preserve the exact face from the supplied APPROVED portrait; change clothing only.'
           if group == 'Персонажи' and slot != 'portrait' else '')
    )



def _location_master_id(concept, obj):
    """Detect sibling location versions by stable ID, not by film-specific text."""
    import re
    identity = obj['id']
    match = re.fullmatch(r'(.+)_V(\d+)', identity, re.I)
    if not match:
        return identity
    prefix = match.group(1)
    matches = []
    for candidate in concept.get('locations', []):
        item = re.fullmatch(re.escape(prefix) + r'_V(\d+)', candidate['id'], re.I)
        if item:
            matches.append((int(item.group(1)), candidate['id']))
    return min(matches)[1] if matches else identity


def _candidate_sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_manifest(path):
    return json.loads(path.read_text(encoding='utf-8-sig')) if path.is_file() else None


def _rejected_hashes(directory):
    data = _read_manifest(directory / 'rejected.json') or {'hashes': []}
    return set(data.get('hashes', []))


def _master_sha(base, group, obj, concept):
    if group == 'Персонажи':
        path = _approved_image(base, obj['id'], 'portrait')
    elif group == 'Локации':
        master = _location_master_id(concept, obj)
        path = _approved_image(base, master, 'location')
    else:
        path = _approved_image(base, obj['id'], 'prop')
    return _candidate_sha(path) if path else None


def open_reference_window_v2(parent, repo, project):
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox as mb
    from az_reference_studio import MODELS, _key, _image_request

    root = Path(repo)
    base = project.folder / 'REFERENCES'
    base.mkdir(parents=True,exist_ok=True)
    concept = project.state.get('results',{}).get('concept',{})
    # AZ_LOCATION_VIEWS_V6: one left-hand entry per physical location.
    from az_location_views import groups as location_groups, primary as location_primary
    family_members = location_groups(concept.get('locations', []))
    items = []
    for group,key in [('Персонажи','characters'),('Локации','locations'),('Реквизит','props')]:
        if group == 'Локации':
            items.extend((group, location_primary(members)) for members in family_members.values())
        else:
            items.extend((group,obj) for obj in concept.get(key,[]))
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
        role=(' [ЛОКАЦИЯ: '+str(len(family_members.get(__import__('az_location_views').family_id(obj['id']), [])))+' состояний]' if group=='Локации' else '')
        selection.insert('end',f'{group}: {label} [{obj["id"]}]'+role)

    controls=ttk.Frame(right);controls.pack(fill='x')
    ttk.Label(controls,text='Образ:').pack(side='left')
    slot_var=tk.StringVar();slot_box=ttk.Combobox(controls,textvariable=slot_var,state='readonly',width=29)
    slot_box.pack(side='left',padx=4)
    ttk.Label(controls,text='OpenAI:').pack(side='left',padx=(12,2))
    model_var=tk.StringVar(value=MODELS[0]);ttk.Combobox(controls,textvariable=model_var,values=MODELS,state='readonly',width=27).pack(side='left')

    # Physical state is the existing concept object ID; camera is a new independent slot.
    from az_location_views import family_id as location_family_id, camera_slots, add as add_location_view
    from tkinter import simpledialog
    location_state=tk.StringVar()
    state_map={}
    views_bar=ttk.Frame(right);views_bar.pack(fill='x',pady=3)
    ttk.Label(views_bar,text='Состояние:').pack(side='left')
    state_box=ttk.Combobox(views_bar,textvariable=location_state,state='readonly',width=56)
    state_box.pack(side='left',padx=3)
    def new_camera():
        try:
            group,obj=chosen()
            if group!='Локации':
                raise ValueError('Выберите локацию слева')
            label=simpledialog.askstring('Новый ракурс',
               'Укажите направление камеры, например: «вид на камин от двери»',parent=win)
            if label is None:return
            save_text()
            sid=add_location_view(base,location_family_id(obj['id']),label)
            slots=slots_for_current(group,obj)
            slot_box['values']=[txt for _,txt in slots]
            slot_var.set(next(text for code,text in slots if code==sid))
            load_text();refresh()
            status.set('Ракурс добавлен для всех состояний этой локации. Изображений не создано.')
        except Exception as exc:
            mb.showerror('Ракурс',str(exc),parent=win)
    ttk.Button(views_bar,text='Добавить ракурс',command=new_camera).pack(side='left',padx=5)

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
        group, obj = items[ix[0]]
        if group == 'Локации' and location_state.get() in state_map:
            return group, state_map[location_state.get()]
        return group,obj

    def current_id():
        return chosen()[1]['id']


    def slots_for_current(group, obj):
        # Planned slots are scoped to the actual object, not to a universal costume menu.
        from az_reference_planner import load_plan
        plan = load_plan(project, obj['id'])
        if group == 'Персонажи':
            values = [('portrait', 'Портрет'), ('fullbody', 'Полный рост')]
            if plan is not None:
                values += [(s['slot'], s['label']) for s in plan['slots'] if s['slot'] not in ('portrait','fullbody')]
            # Keep pre-existing approved or manually prepared costume slots accessible.
            legacy = base / obj['id'] / 'SLOTS'
            if legacy.exists():
                for directory in sorted(legacy.iterdir()):
                    if directory.is_dir() and directory.name.startswith('costume_'):
                        if any(sid == directory.name for sid, _ in values):
                            continue
                        if (directory / 'approved.json').exists() or (directory / 'prompt.txt').exists():
                            values.append((directory.name, 'Существующий: ' + directory.name.replace('costume_', '').replace('_',' ')))
            return values
        return camera_slots(base,location_family_id(obj['id'])) if group == 'Локации' else [('prop', 'Реквизит')]

    def planned_prompt(group, obj, slot, project, is_variant):
        from az_reference_planner import load_plan, fallback_prompt
        plan = load_plan(project, obj['id'])
        if plan is not None:
            for part in plan['slots']:
                if part['slot'] == slot:
                    return part['prompt']
        if group == 'Локации' and slot.startswith('location_view_'):
            from az_location_views import read as read_location_views, prompt as camera_prompt
            view=next((v for v in read_location_views(base,location_family_id(obj['id'])) if v['slot']==slot),None)
            if view is None: raise ValueError('Ракурс отсутствует в плане локации')
            main=next((s['prompt'] for s in (plan or {}).get('slots',[]) if s['slot']=='location'),None)
            return camera_prompt(main or fallback_prompt(group,obj,'location',project,is_variant),view['label'],variant=is_variant)
        return fallback_prompt(group, obj, slot, project, is_variant)

    def slot_id():
        for code,label in slots_for_current(*chosen()):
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
        value=path.read_text(encoding='utf-8-sig') if path.is_file() else planned_prompt(group,obj,sid,project,group == 'Локации' and obj['id'] != _location_master_id(concept,obj))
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
        files=sorted((p for p in directory.glob('candidate_*.png') if _candidate_sha(p) not in _rejected_hashes(directory)),key=lambda p:p.stat().st_mtime,reverse=True)
        # Existing imported images from original module, visible in appropriate slot only.
        if sid in ('portrait','fullbody'):
            legacy=base/obj['id']
            names=('Emilia_portrait_candidate.png',) if sid=='portrait' else ('Emilia_fullbody_candidate.png',)
            files.extend(p for p in (legacy/n for n in names) if p.is_file() and _candidate_sha(p) not in _rejected_hashes(directory))
        if group == 'Локации' and sid=='location':
            legacy = base / obj['id']
            files.extend(p for p in sorted(legacy.glob('candidate_*.png'))
                         if p.is_file() and _candidate_sha(p) not in _rejected_hashes(directory)
                         and p not in files)
        return files

    def location_source(group,obj,sid):
        if group != 'Локации':return None
        master_id=_location_master_id(concept,obj)
        if sid=='location':
            return _approved_image(base,master_id,'location') if obj['id']!=master_id else None
        if sid.startswith('location_view_'):
            # The same approved camera view is required for state variants.
            if obj['id']!=master_id:
                camera=_approved_image(base,master_id,sid)
                if camera is None:return None
                metadata=_read_manifest(base/master_id/'SLOTS'/sid/'approved.json') or {}
                root_source=_approved_image(base,master_id,'location')
                root_hash=_candidate_sha(root_source) if root_source else None
                if not root_hash or metadata.get('master_sha256')!=root_hash:
                    raise ValueError('MASTER выбранного ракурса устарел после замены основной локации. Обновите ракурс.')
                return camera
            return _approved_image(base,master_id,'location')
        return None

    def location_source_hash(group,obj,sid):
        if group=='Локации':
            src=location_source(group,obj,sid)
            return _candidate_sha(src) if src else None
        return _master_sha(base,group,obj,concept)

    def refresh():
        try: directory=slot_dir(); sid=slot_id(); oid=current_id()
        except Exception: return
        shown[0]=listed_files()
        candidates.delete(0,'end')
        for path in shown[0]:candidates.insert('end',path.name)
        approved=_approved_image(base,oid,sid)
        if approved:
            manifest = _read_manifest(directory/'approved.json') or {}
            expected = manifest.get('master_sha256')
            group,obj=chosen()
            current_sha = location_source_hash(group,obj,sid)
            outdated = bool(expected and expected != current_sha)
            status.set(('УСТАРЕЛО: заменена база; пересоздайте вариант' if outdated else 'УТВЕРЖДЕНО: '+approved.name)+' | Слот: '+sid)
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
        try:
            ix=selection.curselection()
            if not ix:return
            group,obj=items[ix[0]]
        except Exception:return
        save_text();changing[0]=True
        state_map.clear()
        if group=='Локации':
            members=family_members[location_family_id(obj['id'])]
            for state in members:
                # Full descriptions appear on hover/dropdown, not as unrelated locations.
                label=state['id']+' · '+str(state.get('description',''))[:88]
                state_map[label]=state
            state_box['values']=list(state_map)
            location_state.set(next(iter(state_map)))
            state_box.configure(state='readonly')
        else:
            location_state.set(''); state_box['values']=[];state_box.configure(state='disabled')
        group,obj=chosen()
        slots=slots_for_current(group,obj); slot_box['values']=[label for _,label in slots]
        slot_var.set(slots[0][1]);changing[0]=False
        load_text();refresh()

    def changed_state(_=None):
        if changing[0]:return
        save_text();changing[0]=True
        group,obj=chosen()
        slots=slots_for_current(group,obj)
        old=slot_var.get()
        slot_box['values']=[label for _,label in slots]
        slot_var.set(old if old in [label for _,label in slots] else slots[0][1])
        changing[0]=False
        load_text();refresh()

    def changed_slot(_=None):
        if changing[0]:return
        save_text();changing[0]=True
        load_text();changing[0]=False;refresh()

    selection.bind('<<ListboxSelect>>',changed_object)
    state_box.bind('<<ComboboxSelected>>',changed_state)
    slot_box.bind('<<ComboboxSelected>>',changed_slot)
    candidates.bind('<<ListboxSelect>>',lambda e:view_image(current_candidate()))

    # Explicit, opt-in text planning. No images are generated by these buttons.
    plan_busy = [False]

    def apply_planned_prompt():
        from az_reference_planner import load_plan
        try:
            group, obj = chosen()
            sid = slot_id()
            plan = load_plan(project, obj['id'])
            entry = next((x for x in (plan or {}).get('slots', []) if x['slot'] == sid), None)
            if entry is None and group=='Локации' and sid.startswith('location_view_') and plan is not None:
                entry={'label':slot_var.get(),'prompt':planned_prompt(group,obj,sid,project,obj['id']!=_location_master_id(concept,obj))}
            if entry is None:
                raise ValueError('Сначала создайте план образов через OpenAI')
            if (slot_dir() / 'approved.json').exists():
                raise ValueError('Этот образ уже утверждён; менять его промпт без отдельной редакции нельзя')
            desc.delete('1.0', 'end')
            desc.insert('1.0', entry['prompt'])
            save_text()
            status.set('Промпт из плана применён: ' + entry['label'])
        except Exception as exc:
            mb.showerror('План референсов', str(exc), parent=win)

    def start_plan(all_objects=False):
        from az_reference_planner import planned_batches, generate_plans
        if busy[0] or plan_busy[0]:
            mb.showerror('План референсов', 'Уже выполняется операция', parent=win)
            return
        try:
            selected_id = None if all_objects else current_id()
            groups = planned_batches(project, selected_id)
            if not groups:
                status.set('Планы для всех объектов уже сохранены. Повторные платные запросы не нужны.')
                return
            amount = len(groups)
            prompt = ('Сформировать планы для ВСЕГО фильма?' if all_objects else 'Обновить план выбранного объекта?')
            if not mb.askyesno('Подтверждение платного OpenAI API',
                               prompt + '\n\n' + str(amount) + ' платных текстовых запросов OpenAI, ' +
                               'без создания изображений. Стоимость неизвестна заранее.\n' +
                               'Существующие утверждённые референсы не изменятся.\n' +
                               'Подписка ChatGPT не оплачивает API.\n\nПродолжить?', parent=win):
                return
            model_name = os.environ.get('OPENAI_MODEL', 'gpt-5.6')
            plan_busy[0] = True
            status.set('OpenAI: создание плана образов; число запросов: ' + str(amount))

            def worker():
                def progress(msg):
                    try:
                        win.after(0, lambda value=msg: status.set(value))
                    except RuntimeError:
                        pass
                try:
                    number = generate_plans(project, groups, model=model_name, progress=progress)
                    def completed():
                        plan_busy[0] = False
                        changed_object()
                        status.set('План OpenAI сохранён для ' + str(number) + ' объектов; изображения не генерировались')
                    win.after(0, completed)
                except Exception as exc:
                    def failure(message=str(exc)):
                        plan_busy[0] = False
                        status.set('Ошибка плана')
                        mb.showerror('План референсов', message, parent=win)
                    win.after(0, failure)
            threading.Thread(target=worker, daemon=True).start()
        except Exception as exc:
            mb.showerror('План референсов', str(exc), parent=win)

    planbar = ttk.Frame(right)
    planbar.pack(fill='x', pady=(2, 4), before=buttons)
    ttk.Button(planbar, text='План объекта (OpenAI)',
               command=lambda: start_plan(False)).pack(side='left', padx=3)
    ttk.Button(planbar, text='План фильма (OpenAI)',
               command=lambda: start_plan(True)).pack(side='left', padx=3)
    ttk.Button(planbar, text='Промпт из плана',
               command=apply_planned_prompt).pack(side='left', padx=3)



    # AZ_BATCH_IMAGES_V8: create image CANDIDATES from saved prompts; manual review only.
    batch_stop=[False]
    batch_running=[False]
    batch_button=ttk.Frame(right)
    batch_button.pack(fill='x',pady=(2,4),before=buttons)

    def stop_batch():
        batch_stop[0]=True
        status.set('Остановка запрошена: текущий вызов завершится, новые не начнутся')

    def generate_all_candidates():
        from az_reference_batch_v8 import preview as batch_preview, perform_job
        if busy[0] or plan_busy[0] or batch_running[0]:
            mb.showwarning('Пакетная генерация','Другая операция ещё выполняется',parent=win)
            return
        try:
            info=batch_preview(project)
            jobs=info['jobs']
            if not jobs:
                status.set('Новых доступных задач нет: утвердите существующие кандидаты и MASTER')
                mb.showinfo('Пакет референсов',
                  'Новых готовых к генерации задач: 0\n'
                  'Утверждено: %d\nОжидают проверки: %d\nЗаблокировано до MASTER: %d' %
                  (len(info['approved']),len(info['existing']),len(info['blocked'])),parent=win)
                return
            message=('Один пакет: %d ПЛАТНЫХ запросов к OpenAI Image API.\n'
               'Утверждено/пропущено: %d\nГотовые кандидаты/пропущено: %d\n'
               'Ожидают MASTER/пропущено: %d\n\n'
               'Каждое изображение будет сохранено как НЕУТВЕРЖДЁННЫЙ кандидат.\n'
               'Алёна проверяет и утверждает изображения вручную.\n'
               'Стоимость API зависит от модели и может быть существенной.\n'
               'ChatGPT Plus не включает оплату API.\n\n'
               'Модель: %s\nРазрешить ВСЕ %d платных вызовов?') % (
                len(jobs),len(info['approved']),len(info['existing']),len(info['blocked']),
                model_var.get(),len(jobs))
            if not mb.askyesno('Подтверждение расходов OpenAI Image API',message,parent=win):
                return
            api_key=_key(root)
            if not api_key:raise ValueError('OPENAI_API_KEY не найден')
            batch_running[0]=True
            batch_stop[0]=False
            model_name=model_var.get()
            status.set('Пакетная генерация: 0 / %d; все результаты требуют ручного утверждения' % len(jobs))
            def worker():
                results=[];errors=[]
                for n, job in enumerate(jobs,1):
                    if batch_stop[0]:break
                    try:
                        result=perform_job(job,model_name,api_key)
                        results.append(str(result))
                        msg='%d/%d: кандидат %s / %s сохранён' % (n,len(jobs),job.object_id,job.slot)
                    except Exception as exc:
                        errors.append('%s/%s: %s' % (job.object_id,job.slot,str(exc)[:260]))
                        msg='%d/%d: ошибка %s / %s' % (n,len(jobs),job.object_id,job.slot)
                    try:win.after(0,lambda v=msg:status.set(v))
                    except RuntimeError:break
                def finish_batch():
                    batch_running[0]=False
                    refresh()
                    summary=('Создано кандидатов: %d\nОшибок: %d\n'
                             'Заблокированы до утверждения MASTER: %d\n'
                             'Автоматически утверждено: 0'%
                             (len(results),len(errors),len(info['blocked'])))
                    if batch_stop[0]:summary+='\nПакет остановлен пользователем.'
                    if errors:summary+='\n\nПервые ошибки:\n'+'\n'.join(errors[:5])
                    status.set('Пакет завершён: %d кандидатов. Утверждение вручную.'%len(results))
                    mb.showinfo('Итоги пакетной генерации',summary,parent=win)
                try:win.after(0,finish_batch)
                except RuntimeError:pass
            threading.Thread(target=worker,daemon=True).start()
        except Exception as exc:
            mb.showerror('Пакетная генерация',str(exc),parent=win)

    ttk.Button(batch_button,text='Сгенерировать все референсы по промптам',
               command=generate_all_candidates).pack(side='left',padx=2)
    ttk.Button(batch_button,text='Остановить пакет',command=stop_batch).pack(side='left',padx=2)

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
            if group=='Локации' and (obj['id']!=_location_master_id(concept,obj) or sid!='location'):
                if location_source(group,obj,sid) is None:
                    raise ValueError('Сначала утвердите исходный ракурс MASTER этой локации.')
            approved=_approved_image(base,obj['id'],sid)
            old_manifest=_read_manifest(directory/'approved.json') or {}
            old_master=old_manifest.get('master_sha256')
            now_master=location_source_hash(group,obj,sid)
            stale=bool(old_master and old_master!=now_master)
            if approved and not stale:
                raise ValueError('Этот образ уже утверждён. Для замены MASTER используйте отдельную кнопку.')
            if group=='Локации' and (obj['id']!=_location_master_id(concept,obj) or sid!='location'):
                meta=_read_manifest(path.with_suffix('.json'))
                if not meta or meta.get('source_sha256') != now_master:
                    raise ValueError('Кандидат не связан с нужным MASTER-ракурсом. Создайте его от утверждённой базы.')
            if not mb.askyesno('Утверждение',f'Утвердить {path.name} для образа «{slot_var.get()}»?\nСценарий не меняется.',parent=win):return
            if stale:
                history=directory/'HISTORY';history.mkdir(parents=True,exist_ok=True)
                shutil.copy2(directory/'approved.json',history/('approved_'+uuid.uuid4().hex[:12]+'.json'))
            directory.mkdir(parents=True,exist_ok=True)
            dest=directory/('approved_image_'+uuid.uuid4().hex[:10]+'.png')
            shutil.copy2(path,dest)
            _write_json(directory/'approved.json',{
                'object_id':obj['id'],'slot':sid,'label':slot_var.get(),
                'filename':dest.name,'sha256':hashlib.sha256(dest.read_bytes()).hexdigest(),
                'prompt':desc.get('1.0','end-1c'),
                'master_sha256': (location_source_hash(group,obj,sid) if
                    (group=='Локации' and (obj['id']!=_location_master_id(concept,obj) or sid!='location')) or
                    (group=='Персонажи' and sid!='portrait') else None)
            })
            save_text();refresh();status.set('УТВЕРЖДЕНО: '+slot_var.get())
        except Exception as ex:mb.showerror('Утверждение',str(ex),parent=win)

    def reject_candidate():
        try:
            path=current_candidate()
            if path is None:raise ValueError('Выберите неудачный вариант')
            directory=slot_dir();directory.mkdir(parents=True,exist_ok=True)
            if not mb.askyesno('Отклонить кандидата',
                    'Отклонить выбранный кадр? Он останется на диске, но исчезнет из списка кандидатов.',parent=win):
                return
            data=_read_manifest(directory/'rejected.json') or {'hashes':[]}
            digest=_candidate_sha(path)
            if digest not in data['hashes']:data['hashes'].append(digest)
            _write_json(directory/'rejected.json',data)
            refresh()
            status.set('Кандидат отклонён. MASTER и другие варианты не изменились.')
        except Exception as ex:mb.showerror('Отклонить',str(ex),parent=win)

    def replace_master():
        try:
            group,obj=chosen();sid=slot_id()
            master = ((group=='Персонажи' and sid=='portrait') or
                      (group=='Локации' and obj['id']==_location_master_id(concept,obj) and
                       (sid=='location' or sid.startswith('location_view_'))) or
                      (group=='Реквизит' and sid=='prop'))
            if not master:raise ValueError('Эта кнопка предназначена только для MASTER-референса')
            path=current_candidate()
            if path is None:raise ValueError('Выберите новый кадр для MASTER')
            directory=slot_dir();old=_read_manifest(directory/'approved.json')
            if old is None:
                raise ValueError('Текущая база ещё не утверждена. Используйте «Утвердить выбранный».')
            if group=='Локации' and sid.startswith('location_view_'):
                expected=location_source_hash(group,obj,sid)
                meta=_read_manifest(path.with_suffix('.json'))
                if not expected or not meta or meta.get('source_sha256')!=expected:
                    raise ValueError('Кандидат вторичного MASTER-ракурса должен быть создан от основной базы.')
            if not mb.askyesno('ЗАМЕНА КАНОНА',
                'Заменить утверждённую базу? Все связанные варианты с предыдущей базой '
                'получат статус «УСТАРЕЛО». Файлы и прежняя база сохраняются. Продолжить?',parent=win):return
            history=directory/'HISTORY';history.mkdir(parents=True,exist_ok=True)
            old_manifest=directory/'approved.json'
            shutil.copy2(old_manifest,history/('approved_'+uuid.uuid4().hex[:12]+'.json'))
            directory.mkdir(parents=True,exist_ok=True)
            dest=directory/('approved_image_'+uuid.uuid4().hex[:12]+'.png')
            shutil.copy2(path,dest)
            _write_json(old_manifest,{
                'object_id':obj['id'],'slot':sid,'label':slot_var.get(),
                'filename':dest.name,'sha256':_candidate_sha(dest),
                'prompt':desc.get('1.0','end-1c'),
                'master_sha256':location_source_hash(group,obj,sid) if group=='Локации' and sid!='location' else None})
            refresh();status.set('MASTER заменён. Варианты, связанные со старой базой, устарели.')
        except Exception as ex:mb.showerror('Замена MASTER',str(ex),parent=win)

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
            if group=='Локации':
                source=location_source(group,obj,sid)
                requires_source=(obj['id']!=_location_master_id(concept,obj) or sid!='location')
                if requires_source and source is None:
                    raise ValueError('Сначала утвердите MASTER именно этого ракурса. Генерация заблокирована.')
                if source is not None:
                    prompt=('EDIT THE SUPPLIED APPROVED REFERENCE OF THIS EXACT LOCATION. '
                            'Preserve room/building geometry, all windows, doors, fireplace, walls and fixed objects. '
                            + ('Change viewpoint only as specified by the camera slot; preserve spatial consistency.\n'
                               if obj['id']==_location_master_id(concept,obj) and sid!='location' else
                               'Preserve the camera angle; apply only the changes described for this state.\n') + prompt)
            action=('редактирование по УТВЕРЖДЁННОЙ базе '+source.name) if source else 'генерация нового изображения'
            if not mb.askyesno('ПЛАТНЫЙ API',
                'Ровно ОДИН платный запрос к OpenAI Image API.\n'
                f'Персонаж/объект: {obj.get("name",obj.get("id"))}\nОбраз: {slot_var.get()}\n'
                f'Модель: {model_var.get()}\nИсточник: {action}\n'
                'Точная стоимость заранее неизвестна. Продолжить?',parent=win):return
            key=_key(root)
            if not key:raise ValueError('Не найден OPENAI_API_KEY')
            directory=slot_dir();directory.mkdir(parents=True,exist_ok=True)
            save_text();output=directory/('candidate_'+uuid.uuid4().hex[:12]+'.png')
            size='1536x1024' if group=='Локации' else '1024x1536'
            model=model_var.get()
            busy[0]=True;status.set('Выполняется один запрос OpenAI...')
            def worker():
                try:
                    data=_image_request(key,model,prompt,source,size)
                    output.write_bytes(data)
                    if source is not None:
                        _write_json(output.with_suffix('.json'),{
                            'source_sha256':_candidate_sha(source),
                            'source_path':str(source),
                            'generation_kind':'image_edit',
                            'prompt_sha256':hashlib.sha256(prompt.encode('utf-8')).hexdigest()
                        })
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

    review_buttons=ttk.Frame(right)
    review_buttons.pack(before=candidates,fill='x',pady=2)
    ttk.Button(review_buttons,text='Отклонить кандидата',command=reject_candidate).pack(side='left',padx=2)
    ttk.Button(review_buttons,text='Заменить MASTER',command=replace_master).pack(side='left',padx=2)

    selection.selection_set(0)
    changed_object()
    def close():
        if batch_running[0]:
            mb.showwarning('Пакетная генерация','Сначала нажмите «Остановить пакет» и дождитесь текущего запроса.',parent=win)
            return
        save_text();win.destroy()
    win.protocol('WM_DELETE_WINDOW',close)
    return win
