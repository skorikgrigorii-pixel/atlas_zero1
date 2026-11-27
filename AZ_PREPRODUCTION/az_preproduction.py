"""AZ PRE-PRODUCTION 1.0 — local, provider-neutral production contracts."""
# AZ_UX_TELEMETRY_V1: local-only opt-out button callback telemetry
import az_ux_telemetry as _az_ux
_az_ux.install()
import json, hashlib, os, re, time, tempfile
from pathlib import Path

VERSION='1.0.0'
ROLES={
 'concept':'Главный сценарист; драматург; аналитик аудитории; главный режиссёр; художник-постановщик; художник по персонажам; художник по костюмам; художник по локациям; технический контролёр; экономический контролёр',
 'chapter':'Сценарист эпизодов; литературный редактор; контролёр сценария; визуальный сценарист; оператор-постановщик; художник-раскадровщик; контролёр визуальной преемственности; инженер промптов; специалист по генерации; режиссёр анимации; звукорежиссёр',
 'translation':'Переводчик; литературный редактор; контролёр сценария'}

def canonical(x): return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def digest(x): return hashlib.sha256(canonical(x).encode()).hexdigest()
def atomic(path,obj):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=path.parent,suffix='.tmp')
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f: json.dump(obj,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def require(ok,msg):
    if not ok:raise ValueError(msg)
def nonempty(v):return isinstance(v,str) and bool(v.strip())
def fields(obj,keys):
    require(isinstance(obj,dict),'Ожидается объект JSON')
    for k in keys:require(nonempty(obj.get(k)),f'Заполните поле {k}')
def ids(items,keys):
    require(isinstance(items,list),'Ожидается список')
    out=set()
    for x in items:
        fields(x,('id',*keys));require(x['id'] not in out,'Повтор ID: '+x['id']);out.add(x['id'])
    return out

class Project:
    def __init__(self,repo,project):
        require(isinstance(project,str) and re.fullmatch(r'[\w.-]+',project) and project not in ('.','..'),'Некорректный ID проекта')
        self.folder=Path(repo)/'AZ_PREPRODUCTION_PROJECTS'/project;self.path=self.folder/'state.json';self.project=project
        self.state=json.loads(self.path.read_text(encoding='utf-8')) if self.path.exists() else {'schema':VERSION,'project':project,'brief':{},'results':{},'approved':{}}
    def save(self):atomic(self.path,self.state)
    def brief(self,title,idea,kind,minutes,chapters,languages,cta):
        require(nonempty(title) and nonempty(idea),'Заполните название и идею');require(1<=minutes<=240 and 1<=chapters<=40,'Допустимо: 1–240 минут, 1–40 глав')
        require(set(languages)<= {'ES','EN'},'Неверный язык')
        b=dict(title=title,idea=idea,kind=kind,minutes=minutes,chapters=chapters,languages=sorted(set(languages)),cta=cta)
        if self.state['brief']!=b:
            require(not self.state['results'],'Бриф уже связан с результатами. Создайте новый ID проекта для изменения брифа.')
            self.state['brief']=b;self.save()
    def stages(self):
        b=self.state['brief'];return ['concept']+[f'chapter:{i:02}' for i in range(1,b.get('chapters',0)+1)]+[f'translation:{lang}:{i:02}' for lang in b.get('languages',[]) for i in range(1,b.get('chapters',0)+1)]
    def next(self):return next((s for s in self.stages() if not self.valid_approval(s)),None)
    def valid_approval(self,s):return s in self.state['results'] and self.state['approved'].get(s)==digest(self.state['results'][s])
    def request(self,s):
        require(bool(self.state['brief']),'Сначала сохраните бриф');require(s==self.next(),'Этапы выполняются последовательно')
        b=self.state['brief'];p=s.split(':');kind=p[0];r=self.state['results']
        context={'brief':b,'stage':s,'roles':ROLES[kind]}
        if kind=='concept':
            spec={'style':'единая художественная концепция','synopsis':'сюжет','characters':[{'id':'CHAR_01','name':'имя','appearance':'внешность и возраст','biography':'характер и биография'}],'costumes':[{'id':'COST_01','character_id':'CHAR_01','description':'одежда и условия использования'}],'locations':[{'id':'LOC_01_V01','description':'архитектура, планировка, состояние, свет, ракурсы','continuity':'что нельзя менять'}],'props':[{'id':'PROP_01','description':'реквизит'}],'outline':[{'number':1,'summary':'события, конфликт и визуальные состояния','minutes':b['minutes']/b['chapters']}],'risks':'сложности и альтернативы постановки','sound':'концепция голосов и звука'}
        elif kind=='chapter':
            context['bible']=r['concept'];context['previous']=[{'stage':k,'continuity':v['continuity'],'summary':v['summary']} for k,v in r.items() if k.startswith('chapter:') and self.valid_approval(k)]
            spec={'number':int(p[1]),'script_ru':'полный художественный текст главы, без сокращений','summary':'события главы','continuity':'состояния героев, одежды, предметов и локаций к концу главы','scenes':[{'id':'SHOT_001','anchor':'точная уникальная цитата начала сцены из script_ru','character_ids':['CHAR_01'],'costume_ids':['COST_01'],'location_id':'LOC_01_V01','prop_ids':[],'action':'видимое действие','emotion':'эмоции','camera':'план и ракурс','light':'освещение и время суток','continuity':'что сохранить из предыдущего кадра','prompt_ru':'готовый самодостаточный промпт на русском','method':'PHOTO / I2V / VIDEO / COMPOSITE','risk':'сложность и безопасная альтернатива','sound':'звук'}],'qc':'редакторская и визуальная проверка; нерешённые проблемы указать явно'}
        else:
            context['source']=r['chapter:'+p[2]];context['language']=p[1]
            spec={'number':int(p[2]),'language':p[1],'script':'полная художественная адаптация без сокращений','anchors':[{'scene_id':'SHOT_001','anchor':'точная цитата из переведённого текста'}],'qc':'сверка всех событий, диалогов и CTA'}
        key=digest(context)
        return {'request_id':key,'instructions': 'Выполни функции перечисленных ролей совместно. Не меняй утверждённый сюжет и канон. Учитывай реализуемость генераций, визуальную преемственность, длительность и CTA. Для concept создай ровно указанное число глав, бюджет времени по главам и все нужные версии локаций/костюмов. Для chapter разбей весь текст на последовательные визуальные сцены; не пропускай события. Для translation сохрани весь текст и привязку каждой сцены. Не заявляй о выполненных внешних проверках или фактических ценах без данных. Верни только JSON с request_id и result согласно образцу; списки в образце расширяй по необходимости.','context':context,'response_example':{'request_id':key,'result':spec}}
    def import_result(self,s,envelope):
        req=self.request(s);require(envelope.get('request_id')==req['request_id'],'Ответ не соответствует текущему заданию');v=envelope.get('result');self.validate(s,v)
        require(not self.valid_approval(s),'Утверждённый этап нельзя перезаписать');self.state['results'][s]=v;self.state['approved'].pop(s,None);self.save()
    def validate(self,s,v):
        b=self.state['brief'];kind=s.split(':')[0]
        if kind=='concept':
            fields(v,['style','synopsis','risks','sound']);ch=ids(v.get('characters'),['name','appearance','biography']);ids(v.get('costumes'),['character_id','description']);ids(v.get('locations'),['description','continuity']);ids(v.get('props'),['description']);require(all(c['character_id'] in ch for c in v['costumes']),'Неизвестный персонаж костюма');o=v.get('outline');require(isinstance(o,list) and len(o)==b['chapters'],'Неверное число глав');require([x.get('number') for x in o]==list(range(1,b['chapters']+1)),'Неверная нумерация глав')
            for x in o:fields(x,['summary']);require(isinstance(x.get('minutes'),(int,float)) and x['minutes']>0,'Неверный хронометраж')
            require(abs(sum(x['minutes'] for x in o)-b['minutes'])<0.1,'Сумма минут не соответствует брифу')
        elif kind=='chapter':
            fields(v,['script_ru','summary','continuity','qc']);require(v.get('number')==int(s.split(':')[1]),'Неверная глава');sc=v.get('scenes');ids(sc,['anchor','location_id','action','emotion','camera','light','continuity','prompt_ru','method','risk','sound']);require(bool(sc),'Нет сцен');bib=self.state['results']['concept'];sets={k:{x['id'] for x in bib[k]} for k in ['characters','costumes','locations','props']};pos=-1
            for x in sc:
                for field,group in [('character_ids','characters'),('costume_ids','costumes'),('prop_ids','props')]:require(isinstance(x.get(field),list) and set(x[field])<=sets[group],f'Неизвестные ID: {field}')
                require(x['location_id'] in sets['locations'],'Неизвестная локация');require(x['method'] in ['PHOTO','I2V','VIDEO','COMPOSITE'],'Неизвестный метод генерации');a=x['anchor'];i=v['script_ru'].find(a);require(i>pos and v['script_ru'].count(a)==1,'Якорь отсутствует, повторяется или нарушает последовательность: '+a);pos=i
                require(all(c['character_id'] in x['character_ids'] for c in bib['costumes'] if c['id'] in x['costume_ids']),'Костюм не соответствует персонажу')
        else:
            _,lang,n=s.split(':');fields(v,['script','qc']);require(v.get('number')==int(n) and v.get('language')==lang,'Неверные язык или глава');src=self.state['results']['chapter:'+n];anchors=v.get('anchors');require(isinstance(anchors,list) and [x.get('scene_id') for x in anchors]==[x['id'] for x in src['scenes']],'Нарушена последовательность сцен');pos=-1
            for x in anchors:
                fields(x,['anchor']);a=x['anchor'];i=v['script'].find(a);require(i>pos and v['script'].count(a)==1,'Неверный якорь перевода: '+a);pos=i
    def approve(self,s):
        require(s==self.next() and s in self.state['results'],'Нет результата для утверждения');self.validate(s,self.state['results'][s]);self.state['approved'][s]=digest(self.state['results'][s]);self.save()
    def export(self):
        require(self.state['brief'] and self.next() is None,'Пакет ещё не утверждён полностью');out=self.folder/'EXPORT';out.mkdir(exist_ok=True);atomic(out/'production_package.json',self.state)
        r=self.state['results'];atomic(out/'visual_bible.json',r['concept'])
        for s,v in r.items():
            if s.startswith('chapter:'):
                n=s.split(':')[1];(out/f'RU_CH{n}.txt').write_text(v['script_ru'],encoding='utf-8');atomic(out/f'SCENES_CH{n}.json',v['scenes'])
            elif s.startswith('translation:'):
                _,lang,n=s.split(':');(out/f'{lang}_CH{n}.txt').write_text(v['script'],encoding='utf-8');atomic(out/f'{lang}_ANCHORS_CH{n}.json',v['anchors'])
        return out

def open_window(parent,repo,project_id):
    import tkinter as tk
    from tkinter import ttk, messagebox as mb, filedialog as fd
    win=tk.Toplevel(parent);win.title('ATLAS ZERO — PRE-PRODUCTION '+VERSION);win.geometry('1050x760');win.minsize(850,600)
    project_var=tk.StringVar(value=str(project_id));status=tk.StringVar();stage_var=tk.StringVar();title=tk.StringVar();kind=tk.StringVar(value='Художественный фильм');minutes=tk.StringVar(value='60');chapters=tk.StringVar(value='9');es=tk.BooleanVar(value=True);en=tk.BooleanVar(value=False);cta=tk.StringVar(value='Начало второй главы');session=[None]
    root=ttk.Frame(win,padding=10);root.pack(fill='both',expand=True)
    def safe(fn):
        def run():
            try:fn()
            except Exception as e:mb.showerror('PRE-PRODUCTION',str(e),parent=win)
        return run
    def btn(p,t,fn):ttk.Button(p,text=t,command=safe(fn)).pack(side='left',padx=4,pady=3)
    row=ttk.Frame(root);row.pack(fill='x');ttk.Label(row,text='ID проекта').pack(side='left');ttk.Entry(row,textvariable=project_var,width=25).pack(side='left',padx=4)
    def load():
        p=Project(repo,project_var.get().strip());session[0]=p;b=p.state['brief'];title.set(b.get('title',''));kind.set(b.get('kind','Художественный фильм'));minutes.set(str(b.get('minutes',60)));chapters.set(str(b.get('chapters',9)));es.set('ES' in b.get('languages',['ES']));en.set('EN' in b.get('languages',[]));cta.set(b.get('cta','Начало второй главы'));idea.delete('1.0','end');idea.insert('1.0',b.get('idea',''));refresh()
    btn(row,'Открыть / новый проект',load)
    ttk.Label(root,text='OpenAI: платные вызовы только после подтверждения. Ручной импорт JSON также доступен.',wraplength=950).pack(anchor='w',pady=5)
    form=ttk.LabelFrame(root,text='1. Авторский бриф',padding=8);form.pack(fill='x')
    for i,(lab,var) in enumerate([('Название',title),('Формат',kind),('Минуты',minutes),('Главы',chapters),('CTA',cta)]):
        ttk.Label(form,text=lab).grid(row=i//2,column=(i%2)*2,sticky='w');ttk.Entry(form,textvariable=var,width=40).grid(row=i//2,column=(i%2)*2+1,sticky='ew',padx=4,pady=2)
    form.columnconfigure(1,weight=1);form.columnconfigure(3,weight=1)
    idea=tk.Text(form,height=5,wrap='word');idea.grid(row=3,column=0,columnspan=4,sticky='ew',pady=4)
    langs=ttk.Frame(form);langs.grid(row=4,column=0,columnspan=4,sticky='w');ttk.Checkbutton(langs,text='ES',variable=es).pack(side='left');ttk.Checkbutton(langs,text='EN',variable=en).pack(side='left')
    def pget():require(session[0] is not None,'Откройте проект');require(session[0].project==project_var.get().strip(),'Сначала откройте выбранный проект');return session[0]
    def savebrief():p=pget();p.brief(title.get(),idea.get('1.0','end-1c'),kind.get(),int(minutes.get()),int(chapters.get()),[x for x,v in [('ES',es),('EN',en)] if v.get()],cta.get());refresh()
    btn(langs,'Сохранить бриф',savebrief)
    ttk.Label(root,textvariable=status).pack(anchor='w',pady=(8,2));bar=ttk.Progressbar(root,mode='determinate');bar.pack(fill='x')
    actions=ttk.LabelFrame(root,text='Управление этапом',padding=6);actions.pack(side='bottom',fill='x',pady=4)
    pan=ttk.Panedwindow(root,orient='horizontal');pan.pack(fill='both',expand=True,pady=6);left=ttk.Frame(pan);right=ttk.Frame(pan);pan.add(left,weight=1);pan.add(right,weight=3)
    tree=ttk.Treeview(left,columns=('status',),show='tree headings');tree.heading('#0',text='Этап');tree.heading('status',text='Статус');tree.column('#0',width=130);tree.column('status',width=110);tree.pack(fill='both',expand=True)
    text=tk.Text(right,wrap='word');scroll=ttk.Scrollbar(right,command=text.yview);text.configure(yscrollcommand=scroll.set);scroll.pack(side='right',fill='y');text.pack(fill='both',expand=True)
    from az_chapter_split import split_full_draft, read_chapter_text
    from az_script_approval import approve_script, approval_status
    def show(obj):text.delete('1.0','end');text.insert('1.0',json.dumps(obj,ensure_ascii=False,indent=2))
    def refresh():
        p=session[0];tree.delete(*tree.get_children());st=p.stages() if p.state['brief'] else [];done=sum(p.valid_approval(s) for s in st);bar.configure(maximum=max(1,len(st)),value=done);n=p.next() if st else None
        for s in st:tree.insert('','end',iid=s,text=s,values=('Утверждён' if p.valid_approval(s) else 'На проверке' if s in p.state['results'] else 'Ожидает',))
        status.set(f'Утверждено {done} из {len(st)} этапов ({round(100*done/len(st)) if st else 0}%). Следующий: {n or "—"}');stage_var.set(n or '')
        if n:tree.selection_set(n);view()
    def selected():return tree.selection()[0] if tree.selection() else stage_var.get()
    def view(_=None):
        p=pget();s=selected();body=read_chapter_text(p,s);text.delete('1.0','end');text.insert('1.0',body if body is not None else json.dumps(p.state['results'].get(s,{}),ensure_ascii=False,indent=2))
    tree.bind('<<TreeviewSelect>>',lambda e:view(e))
    row=actions
    def request():
        p=pget();q=p.request(selected());show(q);p.folder.mkdir(parents=True,exist_ok=True);atomic(p.folder/'REQUEST.json',q);win.clipboard_clear();win.clipboard_append(json.dumps(q,ensure_ascii=False,indent=2));status.set('Задание сохранено и скопировано в буфер. Вставьте его в ChatGPT.')
    def importfile():
        p=pget();f=fd.askopenfilename(parent=win,filetypes=[('JSON','*.json')]);
        if f:p.import_result(selected(),json.loads(Path(f).read_text(encoding='utf-8-sig')));refresh()
    def importtext():p=pget();p.import_result(selected(),json.loads(text.get('1.0','end-1c')));refresh()
    def approve():
        p=pget();s=selected()
        if mb.askyesno('Утверждение','Утвердить сохранённый результат? Проверьте текст, канон и QC. Изменения в поле сначала импортируйте как JSON-ответ.',parent=win):p.approve(s);refresh()
    def export():
        out=pget().export();status.set('Пакет сохранён: '+str(out));
        if os.name=='nt':os.startfile(str(out))
    def full_script_open():
        p=pget()
        source=p.folder/'FULL_SCRIPT_DRAFT_RU.txt'
        require(source.exists(),'Полный черновик пока не создан.')
        raw=source.read_text(encoding='utf-8')
        text.delete('1.0','end')
        text.insert('1.0',raw)
        status.set('Полный русский черновик открыт на чтение; утверждённые главы не изменены.')
    def full_script_generate():
        p_check=pget()
        if approval_status(p_check)!='not_approved':
            raise ValueError('Русский сценарий уже утверждён или изменён после утверждения. Генерация заблокирована.')
        from tkinter import messagebox as mb
        import queue, threading, sys
        p=pget()
        if not p.valid_approval('concept'):
            raise ValueError('Сначала утвердите концепцию.')
        if full_script_busy[0]:
            raise ValueError('Генерация уже выполняется.')
        remaining=sum(not p.valid_approval(f'chapter:{i:02d}') for i in range(1,int(p.state['brief']['chapters'])+1))
        if not mb.askyesno(
            'Подтверждение платного API',
            f'Создать полный русский черновик?\n\n'
            f'Утверждённые главы сохранятся.\n'
            f'Возможно до {remaining} НОВЫХ ПЛАТНЫХ запросов OpenAI; '
            f'точная стоимость заранее неизвестна.\n'
            f'Это отдельная оплата API, не включённая в подписку ChatGPT.\n\n'
            'Разрешить запуск платных запросов?', parent=win):
            return
        full_script_busy[0]=True
        messages=queue.Queue()
        def worker():
            try:
                sys.path.insert(0,str(Path(__file__).parent))
                from az_full_script import generate
                generate(repo,p,progress=lambda msg:messages.put(('progress',msg)))
                messages.put(('done','Готово. Полный сценарий сохранён и доступен для чтения.'))
            except Exception as exc:
                messages.put(('error',str(exc)))
        def poll():
            try:
                while True:
                    typ,msg=messages.get_nowait()
                    status.set(msg)
                    if typ in ('done','error'):
                        full_script_busy[0]=False
                        if typ=='done':
                            full_script_open()
                        else:
                            mb.showerror('Полный сценарий',msg,parent=win)
                        return
            except queue.Empty:
                pass
            if win.winfo_exists(): win.after(250,poll)
        threading.Thread(target=worker,daemon=True).start()
        win.after(250,poll)
    def approve_full_script():
        p=pget()
        state=approval_status(p)
        if state=='approved':
            status.set('Русский сценарий уже утверждён. Текст защищён контрольными суммами.')
            mb.showinfo('Утверждение сценария','Сценарий уже утверждён.',parent=win)
            return
        if state=='modified':
            raise ValueError('Утверждённый сценарий изменён или повреждён. Нужна проверка, повторно утверждать нельзя.')
        count=int(p.state['brief']['chapters'])
        if not mb.askyesno('Утверждение русского сценария',
            f'Зафиксировать утверждение всех {count} глав русского художественного текста?\n\n'
            'Тексты и границы глав будут защищены контрольными суммами.\n'
            'Визуальные сцены и перевод утверждаются отдельно.\n\n'
            'Подтвердить авторское утверждение?',parent=win):
            return
        count,_=approve_script(p)
        status.set(f'Русский сценарий утверждён: {count} глав. Визуальные сцены пока не утверждены.')
        mb.showinfo('Утверждение сценария',
            f'Утверждено {count} глав.\nТекст и главы сохранены без изменений.',parent=win)
        art_package_run()
    def create_visual_scenes():
        import queue, threading
        from az_visual_scenes import estimate, generate
        p=pget()
        if visual_busy[0]:
            raise ValueError('Раскадровка уже выполняется.')
        pending=estimate(p)
        calls=sum(item[2] for item in pending)
        shots=sum(item[1] for item in pending)
        if not pending:
            mb.showinfo('Визуальные сцены','Все главы уже утверждены как производственные этапы.',parent=win)
            return
        if not calls:
            status.set('Все подготовленные визуальные сцены уже сохранены. Откройте их для проверки.')
            return
        if not mb.askyesno('Платная раскадровка через OpenAI',
            f'Подготовить визуальные сцены для {len(pending)} глав?\n'
            f'План: {shots} кадров, до {calls} НОВЫХ ПЛАТНЫХ запросов.\n\n'
            'Стоимость зависит от модели, объёма ответа и тарифа API.\n'
            'Это отдельные платежи, не входящие в подписку ChatGPT.\n\n'
            'Утверждённый текст будет неизменен. Результаты сохраняются\n'
            'как черновики, без автоматического утверждения.\n\n'
            'РАЗРЕШИТЬ ПЛАТНЫЕ ВЫЗОВЫ?',parent=win):
            return
        visual_busy[0]=True
        messages=queue.Queue()
        def worker():
            try:
                count=generate(repo,p,progress=lambda msg:messages.put(('progress',msg)))
                messages.put(('done',f'Готово: подготовлены раскадровки для {count} глав. Выберите главу и нажмите «Просмотр сцен».'))
            except Exception as exc:
                messages.put(('error',str(exc)))
        def poll():
            try:
                while True:
                    typ,msg=messages.get_nowait()
                    status.set(msg)
                    if typ in ('done','error'):
                        visual_busy[0]=False
                        if typ=='error':mb.showerror('Визуальные сцены',msg,parent=win)
                        return
            except queue.Empty:
                pass
            if win.winfo_exists():win.after(300,poll)
        threading.Thread(target=worker,daemon=True).start()
        win.after(300,poll)
    def preview_visual_scenes():
        from az_visual_scenes import preview
        p=pget();s=selected()
        if not s.startswith('chapter:'):
            raise ValueError('Выберите главу в списке слева.')
        n=int(s.split(':')[1]);data=preview(p,n)
        # AZ_DIRECTOR_SCENE_REVIEW_V1
        from az_scene_review import open_scene_review
        open_scene_review(win, p, n, data)
        status.set(f'Глава {n}: {len(data["scenes"])} сцен открыты в режиссёрском просмотре. Черновик.')
    def import_visual_scenes():
        from az_visual_scenes import import_next
        p=pget();s=p.next()
        if not s or not s.startswith('chapter:'):
            raise ValueError('Нет ожидающей импорта главы. Переводы выполняются отдельно.')
        if not mb.askyesno('Импорт визуальных сцен',
            f'Импортировать раскадровку {s} на проверку?\n'
            'Текст утверждённого сценария не изменится.\n'
            'Это НЕ утверждение сцен. После просмотра нажмите «Утвердить этап».',parent=win):
            return
        n,count=import_next(p)
        refresh()
        status.set(f'Глава {n}: {count} сцен импортированы на проверку. После проверки используйте «Утвердить этап».')
    visual_busy=[False]
    def split_chapters():
        p=pget()
        folder,manifest=split_full_draft(p)
        refresh()
        status.set(f'Сценарий разделён на {manifest["chapter_count"]} глав. Текст проверен, утверждения сохранены.')
        if os.name=='nt':os.startfile(str(folder))
    full_script_busy=[False]
    full_script_row=ttk.Frame(actions)
    full_script_row.pack(side='bottom',fill='x')
    btn(full_script_row,'Создать полный сценарий',full_script_generate)
    btn(full_script_row,'Разделить сценарий на главы',split_chapters)

    # Hand-off from script department to the existing V4 art reference planner.
    # Costs are never incurred without an explicit confirmation dialog.
    art_busy = [False]

    def art_package_run():
        from az_art_pipeline import prepare, run, save_report
        import os
        import threading
        p = pget()
        if art_busy[0]:
            mb.showinfo('Художественный отдел', 'Планирование уже выполняется', parent=win)
            return
        try:
            info = prepare(p)
            if not info['calls']:
                path, data = save_report(p)
                status.set('Художественный пакет готов: ' + str(len(data['objects'])) + ' объектов')
                mb.showinfo('Художественный отдел',
                    'Все планы референсов уже сохранены. Повторных запросов нет.\nОтчёт: ' + str(path),parent=win)
                return
            message = ('Подготовить единый художественный пакет по утверждённому сценарию?\n\n'
                       + 'Объектов: ' + str(info['objects']) + '\nБез плана: ' + str(info['pending'])
                       + '\nПлатных текстовых вызовов OpenAI: ' + str(info['calls']) + '\n\n'
                       + 'Изображения НЕ создаются. Сценарий и утверждённые изображения НЕ меняются.\n'
                       + 'Подписка ChatGPT не включает расходы API.\n\nРазрешить?')
            if not mb.askyesno('Художественный отдел — платный API', message,parent=win):
                return
            art_busy[0] = True
            status.set('Художественный отдел: планирование ' + str(info['pending']) + ' объектов')
            model_name = os.environ.get('OPENAI_MODEL', 'gpt-5.6')
            def worker():
                try:
                    def progress(text):
                        try: win.after(0, lambda s=text:status.set('Художественный отдел: ' + s))
                        except RuntimeError: pass
                    path, data = run(p, model=model_name, progress=progress)
                    def complete():
                        art_busy[0] = False
                        status.set('Художественный пакет готов: ' + str(len(data['objects'])) + ' объектов')
                        mb.showinfo('Художественный отдел',
                            'Пакет готов. Откройте Библиотеку референсов для проверки образов.\n'
                            + 'Отчёт: ' + str(path),parent=win)
                    win.after(0,complete)
                except Exception as exc:
                    def failed(message=str(exc)):
                        art_busy[0] = False
                        status.set('Ошибка художественного планирования')
                        mb.showerror('Художественный отдел',message,parent=win)
                    try:win.after(0,failed)
                    except RuntimeError:pass
            threading.Thread(target=worker,daemon=True).start()
        except Exception as exc:
            mb.showerror('Художественный отдел',str(exc),parent=win)

    btn(full_script_row,'Утвердить сценарий',approve_full_script)
    btn(full_script_row,'Художественный пакет',art_package_run)
    # AZ_BULK_SCENE_APPROVAL_V1
    def bulk_approve_scenes():
        from az_bulk_scene_approval import preflight, approve_all
        p = pget()
        plan = preflight(p)
        if not plan['ready']:
            mb.showinfo('Раскадровка', 'Нет новых глав для утверждения.', parent=win)
            return
        new_chapters = ', '.join(f"{item['number']:02d}" for item in plan['ready'])
        old_chapters = ', '.join(f"{n:02d}" for n in plan['already']) or 'нет'
        warning = ('\nВНИМАНИЕ: для уже утверждённых глав ' + ', '.join(f"{n:02d}" for n in plan['stale_approved'])
                   + ' существуют отличающиеся черновики. Они НЕ будут заменены!\n') if plan['stale_approved'] else ''
        message = (f"Будут импортированы и УТВЕРЖДЕНЫ главы: {new_chapters}\n"
                   f"Сюжетных сцен: {plan['total_shots']}\n"
                   f"Ранее утверждены (не изменяются): {old_chapters}\n"
                   + warning +
                   '\nПодтверждение относится ко всем перечисленным главам без отдельного просмотра каждой.\n'
                   'Тексты сценария, озвучка и референсы не меняются.\n'
                   'Никаких платных API-вызовов.\n\nУТВЕРДИТЬ ВСЕ?')
        if not mb.askyesno('Массовая приёмка раскадровки', message, parent=win):
            return
        completed = []
        try:
            completed = approve_all(p, plan, progress=lambda message: status.set(message))
        finally:
            refresh()
        mb.showinfo('Раскадровка',
                    f"Утверждены главы: {', '.join(f'{n:02d}' for n in completed)}.\n"
                    'Утверждения защищены контрольными суммами.', parent=win)
    visual_row=ttk.Frame(actions); visual_row.pack(fill='x')
    btn(visual_row,'Создать визуальные сцены',create_visual_scenes)
    btn(visual_row,'Просмотр сцен',preview_visual_scenes)
    btn(visual_row,'Импортировать сцены главы',import_visual_scenes)
    btn(visual_row,'Утвердить все сцены',bulk_approve_scenes)
    btn(row,'Задание → буфер',request);btn(row,'Импорт JSON',importfile);btn(row,'Импорт из поля',importtext);btn(row,'Утвердить этап',approve);btn(row,'Экспорт пакета',export);btn(row,'Озвучка ES',lambda: __import__('az_tts_production').open_tts_window(win,pget()))
    btn(row,'Библиотека референсов',lambda: __import__('az_reference_studio').open_reference_window(win,repo,pget()))
    safe(load)();return win
