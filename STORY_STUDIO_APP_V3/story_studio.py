# -*- coding: utf-8 -*-
import os, sys, json, queue, time, threading, subprocess, shutil, re, uuid, csv
from pathlib import Path
APP=Path(__file__).resolve().parent
PREPRODUCTION=APP.parent / "AZ_PREPRODUCTION"
if str(PREPRODUCTION) not in sys.path: sys.path.append(str(PREPRODUCTION))
import az_clipboard
import tkinter as tk
from tkinter import ttk, filedialog as fd, messagebox as mb, simpledialog as sd
import studio_core as c
import az_scene_refs_gallery_v2
import az_ux_afterfilm_v1
import director_ru as dr
import leonardo_studio as leo
import az_leonardo_profiles as az_lp
import az_leonardo_ref_priority as az_rp
import az_director_shotplan_v1 as az_dir4
import az_leonardo_auto_director as az_auto
import az_story06_batch
import az_production_review_v1 as az_review
import az_approved_montage as az_montage_only
import az_wardrobe_v3
import az_costume_autopick

def txt(w):return w.get('1.0','end-1c')
def settext(w,s):w.delete('1.0','end');w.insert('1.0',s)
def openfile(p):
    if sys.platform=='win32':os.startfile(str(p))
    else:subprocess.Popen(['xdg-open',str(p)])

class Studio(tk.Tk):
    def __init__(self,root=None):
        super().__init__();az_clipboard.install(self);self.title('ATLAS ZERO · STORY STUDIO V3.3.5');self.geometry('1180x780');self.minsize(900,640)
        self.repo=Path(root or os.getenv('AZ_STUDIO_REPO') or APP.parent).resolve();self.home=self.repo/'STORY_STUDIO_PROJECTS';self.home.mkdir(exist_ok=True)
        self.events=queue.Queue();self.busy=False;self.rows=[];self.refs=[];self.current=None;self.selected=None;self.video=None;self.dur=0;self.loading=False;self.leo_key=None;self.leo_index=None
        self.az_leo_profile=tk.StringVar(value=az_lp.load_preference(self.repo));self.az_director_enabled=tk.BooleanVar(value=False);self.project=tk.StringVar();self.chapter=tk.StringVar();self.audio=tk.StringVar();self.status=tk.StringVar(value='Готово');self.language=tk.StringVar(value='ES')
        self.build(); self.seed();self.refresh_projects('STORY05');self.after(150,self.pump);self.protocol('WM_DELETE_WINDOW',self.close)
    def safe(self,fn):
        def f(*_):
            try:
                if self.busy:raise ValueError('Дождитесь окончания текущей операции')
                return fn()
            except Exception as e:mb.showerror('STORY STUDIO',str(e),parent=self)
        return f
    def button(self,p,label,fn):b=ttk.Button(p,text=label,command=self.safe(fn));b.pack(side='left',padx=3,pady=3);return b
    def build(self):
        top=ttk.Frame(self,padding=10);top.pack(fill='x');ttk.Label(top,text='ATLAS ZERO  /  STORY STUDIO V3.3.5',font=('Segoe UI',17,'bold')).pack(anchor='w')
        row=ttk.Frame(top);row.pack(fill='x',pady=5);ttk.Label(row,text='Проект').pack(side='left');self.pc=ttk.Combobox(row,textvariable=self.project,state='readonly',width=22);self.pc.pack(side='left',padx=6);self.pc.bind('<<ComboboxSelected>>',self.safe(self.switch_project));self.button(row,'Новый проект',self.new_project)
        ttk.Label(row,text='Глава').pack(side='left',padx=4);self.cc=ttk.Combobox(row,textvariable=self.chapter,state='readonly',width=8);self.cc.pack(side='left');self.cc.bind('<<ComboboxSelected>>',self.safe(self.switch_chapter));self.button(row,'Новая глава',self.new_chapter);self.button(row,'Сохранить',self.save);self.button(row,'V2: главы 01–06',self.legacy)
        self.nb=ttk.Notebook(self);self.nb.pack(fill='both',expand=True,padx=10,pady=3)
        tabs=[ttk.Frame(self.nb,padding=8) for _ in range(5)]
        for t,n in zip(tabs,['1. Сценарий','2. Референсы','3. Сцены и фотографии','4. Монтаж / приёмка','5. Полный фильм']):self.nb.add(t,text=n)
        t=tabs[0];r=ttk.Frame(t);r.pack(fill='x');self.button(r,'Загрузить TXT',self.load_script);self.button(r,'Сценарно-художественный модуль',lambda: __import__('runpy').run_path(str(self.repo / 'AZ_PREPRODUCTION' / 'az_preproduction.py'))['open_window'](self,self.repo,self.project.get()));self.button(r,'Сохранить сценарий',self.save);ttk.Label(r,text='Язык проекта:').pack(side='left',padx=6);ttk.Label(r,textvariable=self.language,width=5).pack(side='left');self.script=tk.Text(t,wrap='word',font=('Segoe UI',11));self.script.pack(fill='both',expand=True,pady=5)
        t=tabs[1];r=ttk.Frame(t);r.pack(fill='x');self.button(r,'Добавить референсы (несколько)',self.add_ref);self.button(r,'Открыть изображение',self.view_ref);self.button(r,'Изменить теги',self.edit_ref_tags);self.button(r,'Открыть папку референсов',self.ref_folder);ttk.Label(t,text='Теги — имена и обозначения в промптах. Подбор по тегам требует подтверждения; файлы копируются.').pack(anchor='w');self.ref_list=ttk.Treeview(t,columns=('id','tags','file'),show='headings');self.ref_list.pack(fill='both',expand=True);[(self.ref_list.heading(k,text=l),self.ref_list.column(k,width=w)) for k,l,w in [('id','ID',180),('tags','Теги',250),('file','Файл',480)]]
        t=tabs[2];r=ttk.Frame(t);r.pack(fill='x');self.button(r,'Импорт режиссёрских промптов TXT',self.load_plan);self.button(r,'Черновик сцен из текста',self.make_draft);self.button(r,'Добавить сцену',self.add_scene);self.button(r,'Подобрать все референсы',self.auto_all_refs);self.button(r,'Экспорт пакета промптов',self.export_prompts)
        r=ttk.Frame(t);r.pack(fill='x');ttk.Label(r,text='Профиль Leonardo:').pack(side='left');self.az_leo_box=ttk.Combobox(r,textvariable=self.az_leo_profile,values=list(az_lp.PROFILES),state='readonly',width=19);self.az_leo_box.pack(side='left',padx=3);self.az_leo_box.bind('<<ComboboxSelected>>',self.safe(self.az_change_leo_profile));self.button(r,'Параметры профиля',self.az_show_leo_profile);self.button(r,'План главы (без API)',self.az_preview_director_plan);self.button(r,'Leonardo: проверить ключ',self.leo_check);self.button(r,'Сгенерировать / повторить сцену',self.leo_generate);self.button(r,'Сгенерировать главу',self.az_generate_chapter);self.button(r,'Просмотр результата / приёмка',self.leo_review);self.button(r,'Получить готовый кадр',self.leo_recover)
        r=ttk.Frame(t);r.pack(fill='x');self.button(r,'Приоритеты референсов сцены (без API)',self.az_preview_reference_weights);self.button(r,'Разблокировать после пополнения',lambda:az_review.unlock_chapter(self))
        r=ttk.Frame(t);r.pack(fill='x');self.button(r,'Режиссёрский план главы (без API)',self.az_director_preview);ttk.Checkbutton(r,text='Добавлять режиссёрские указания в новые генерации',variable=self.az_director_enabled).pack(side='left',padx=10)
        r=ttk.Frame(t);r.pack(fill='both',expand=True);left=ttk.Frame(r);left.pack(side='left',fill='both',expand=True);self.tree=ttk.Treeview(left,columns=('n','anchor','img','refs'),show='headings',height=10,selectmode='browse');self.tree.pack(fill='both',expand=True);[(self.tree.heading(k,text=l),self.tree.column(k,width=w)) for k,l,w in [('n','№',42),('anchor','Фраза (начало)',250),('img','Фото',125),('refs','Реф.',65)]];self.tree.bind('<<TreeviewSelect>>',self.select_scene)
        b=ttk.Frame(left);b.pack(fill='x');self.button(b,'Фото для сцены',self.pick_image);self.button(b,'Импорт папки по номерам',self.import_images);self.button(b,'Открыть фото',self.view_image);self.button(b,'Удалить сцену',self.remove_scene)
        ed=ttk.Frame(r,padding=6);ed.pack(side='left',fill='both',expand=True);ttk.Label(ed,text='Точная фраза из сценария (сохраняйте сцену кнопкой ниже)').pack(anchor='w');self.anchor=tk.Text(ed,height=3,wrap='word');self.anchor.pack(fill='x');ttk.Label(ed,text='Промпт (редактируемый)').pack(anchor='w');self.prompt=tk.Text(ed,height=9,wrap='word');self.prompt.pack(fill='both',expand=True);ttk.Label(ed,text='ID референсов через запятую').pack(anchor='w');self.ref_ids=tk.StringVar();ttk.Entry(ed,textvariable=self.ref_ids).pack(fill='x');rr=ttk.Frame(ed);rr.pack(fill='x');self.button(rr,'Подобрать',self.auto_refs);self.button(rr,'Подтвердить и сохранить',self.commit_scene);self.button(rr,'Копировать промпт',self.copy_prompt);cr=ttk.Frame(ed);cr.pack(fill='x');self.button(cr,'Копировать все',self.copy_all);self.button(cr,'Промпт + ID',self.copy_with_refs);self.button(cr,'Выбрать референсы',self.choose_refs);self.button(cr,'Подтвердить все',self.confirm_all);self.use_next=tk.BooleanVar(value=False);self.next_toggle=ttk.Checkbutton(ed,text='Использовать этот кадр в следующей сцене',variable=self.use_next,command=self.safe(self.toggle_next));self.next_toggle.pack(anchor='w');self.next_toggle.state(['disabled']);self.ref_info=tk.StringVar();ttk.Label(ed,textvariable=self.ref_info,wraplength=520,justify='left').pack(anchor='w');self.ref_ids.trace_add('write',lambda *_:self.show_ref_info());self.prompt.bind('<Control-KeyPress>',self.prompt_keys,add='+')
        t=tabs[3];r=ttk.Frame(t);r.pack(fill='x');ttk.Label(r,text='Озвучка').pack(side='left');ttk.Entry(r,textvariable=self.audio).pack(side='left',fill='x',expand=True,padx=3);self.button(r,'Выбрать',self.pick_audio);self.button(r,'Найти автоматически',self.find_audio)
        r=ttk.Frame(t);r.pack(fill='x');self.button(r,'Проверить карту и входы',self.check);self.button(r,'Собрать MP4',self.render);self.button(r,'Открыть MP4',self.view_video);self.button(r,'Утвердить после просмотра',self.approve_video);ttk.Label(t,text='Тайминг по позиции текста, не по словам аудио. Монтаж без API.').pack(anchor='w');self.log=tk.Text(t,wrap='word',font=('Consolas',10));self.log.pack(fill='both',expand=True,pady=5)
        t=tabs[4];r=ttk.Frame(t);r.pack(fill='x');self.button(r,'Добавить утверждённый MP4',self.add_film);self.button(r,'Удалить из списка',self.remove_film);self.button(r,'Собрать полный фильм',self.render_film);self.button(r,'Открыть фильм',self.view_full);ttk.Label(t,text='Числовой порядок глав. Только явное утверждение пользователя и SHA-256. Проверка полного фильма обязательна.').pack(anchor='w');self.filmlist=ttk.Treeview(t,columns=('n','file'),show='headings');self.filmlist.heading('n',text='Глава');self.filmlist.column('n',width=70);self.filmlist.heading('file',text='Утверждённый MP4');self.filmlist.column('file',width=850);self.filmlist.pack(fill='both',expand=True)
        r=ttk.Frame(tabs[4]);r.pack(fill='x');self.button(r,'Собрать черновой фильм (без API)',lambda:az_review.build_draft(self));self.button(r,'Режиссёрская приёмка фильма',lambda:az_review.review(self))
        bottom=ttk.Frame(self,padding=8);bottom.pack(fill='x');ttk.Label(bottom,textvariable=self.status).pack(side='left');self.progress=ttk.Progressbar(bottom,maximum=100,length=320);self.progress.pack(side='right')
    def seed(self):
        p=self.home/'STORY05'/'chapters'/'07';
        if not p.exists() and (APP/'chapter07.txt').is_file():
            p.mkdir(parents=True);c.write(p/'state.json',{'script':(APP/'chapter07.txt').read_text(encoding='utf-8'),'rows':[],'audio':'','video':''})
            if not (p.parents[1]/'project.json').exists():c.write(p.parents[1]/'project.json',{'language':'ES'})
    def pp(self):return self.home/c.ident(self.project.get())
    def cp(self):return self.pp()/'chapters'/c.ident(self.chapter.get())
    def refresh_projects(self,want=None):
        vals=sorted(p.name for p in self.home.iterdir() if p.is_dir() and re.fullmatch(r'[A-Za-z0-9_-]+',p.name));self.pc['values']=vals
        if vals:self.project.set(want if want in vals else vals[0]);self.switch_project()
    def new_project(self):
        n=sd.askstring('Проект','ID проекта (например STORY06):',parent=self)
        if not n:return
        lang=sd.askstring('Язык проекта','ES, EN или RU (отдельный проект для каждого языка):',initialvalue='ES',parent=self)
        if not lang:return
        lang=lang.strip().upper()
        if lang not in ('ES','EN','RU'):raise ValueError('Допустимы ES, EN, RU')
        p=self.home/c.ident(n);p.mkdir(exist_ok=False);(p/'chapters').mkdir();c.write(p/'project.json',{'language':lang});self.refresh_projects(n);self.new_chapter()
    def switch_project(self):
        self.save_previous();self.current=None;self.refs=c.read(self.pp()/'references.json') if (self.pp()/'references.json').exists() else [];self.refresh_refs();self.refresh_film();self.language.set(c.read(self.pp()/'project.json').get('language','ES'));self.refresh_chapters()
    def refresh_chapters(self,want=None):
        p=self.pp()/'chapters';p.mkdir(exist_ok=True);vals=sorted(x.name for x in p.iterdir() if x.is_dir() and (x/'state.json').exists());self.cc['values']=vals;self.chapter.set(want if want in vals else (vals[0] if vals else ''));self.switch_chapter()
    def new_chapter(self):
        n=sd.askinteger('Глава','Номер главы:',minvalue=1,maxvalue=99,parent=self)
        if not n:return
        if self.current:self.save()
        p=self.pp()/'chapters'/f'{n:02}';p.mkdir(parents=True,exist_ok=False);c.write(p/'state.json',{'script':'','rows':[],'audio':'','video':''});self.refresh_chapters(f'{n:02}')
    def save_previous(self):
        if self.current:c.write(self.current/'state.json',{'script':txt(self.script),'rows':self.rows,'audio':self.audio.get(),'video':str(self.video or '')})
    def switch_chapter(self):
        self.save_previous();self.selected=None;self.current=None;self.rows=[];self.video=None;self.audio.set('');settext(self.script,'');self.clear_editor()
        if self.chapter.get():
            self.current=self.cp();d=c.read(self.cp()/'state.json');settext(self.script,d.get('script',''));self.rows=d.get('rows',[]);self.audio.set(d.get('audio',''));self.video=Path(d['video']) if d.get('video') else None
            if not self.audio.get():self.find_audio(quiet=True)
        self.refresh_rows()
    def require(self):
        if not self.current:raise ValueError('Создайте главу')
    def save(self):
        self.require();c.write(self.current/'state.json',{'script':txt(self.script),'rows':self.rows,'audio':self.audio.get(),'video':str(self.video or '')});c.write(self.pp()/'project.json',{'language':self.language.get()});self.status.set('Сохранено')
    def legacy(self):subprocess.Popen([sys.executable,str(APP/'story_studio_v2.py')],cwd=self.repo)
    def load_script(self):
        self.require();p=fd.askopenfilename(filetypes=[('TXT','*.txt')]);
        if p:settext(self.script,Path(p).read_text(encoding='utf-8-sig'));self.save()
    def ref_folder(self):
        p=self.pp()/'references';p.mkdir(exist_ok=True);openfile(p)
    def add_ref(self):
        paths=fd.askopenfilenames(parent=self,title='Выберите утверждённые референсы (Ctrl / Shift)',filetypes=[('Изображения','*.jpg *.jpeg *.png *.webp *.bmp')])
        if not paths:return
        folder=self.pp()/'references';folder.mkdir(exist_ok=True)
        occupied={r['id'].casefold() for r in self.refs}; hashes={r['sha256'] for r in self.refs if Path(r['file']).is_file() and c.digest(r['file'])==r['sha256']}; items=[]; skipped=0
        aliases={'лаура':'Laura','матео':'Mateo','росарио':'Rosario','инес':'Ines','инэс':'Ines','наранхо':'Naranjo','гостиная':'living room','кухня':'kitchen','спальня':'bedroom','мастерская':'workshop','дом':'house'}
        for name in paths:
            path=Path(name); h=c.digest(path)
            if h in hashes:skipped+=1;continue
            hashes.add(h)
            words=re.findall(r'[^\W\d_]+',path.stem.casefold());tag=next((aliases[w] for w in words if w in aliases),'')
            base=re.sub(r'[^A-Za-z0-9_-]','_',tag.upper()) if tag else 'REF'
            k=base+'_'+h[:10];n=1
            while k.casefold() in occupied or (folder/(k+path.suffix.lower())).exists():n+=1;k=base+'_'+h[:10]+'_'+str(n)
            occupied.add(k.casefold());items.append((path,h,k,tag))
        if not items:mb.showinfo('Референсы',f'Новых файлов нет. Дубликатов: {skipped}',parent=self);return
        win=tk.Toplevel(self);win.title('Пакетное добавление референсов');win.geometry('1000x620');win.transient(self);win.grab_set()
        ttk.Label(win,text='Проверьте теги. Для файлов с непонятными именами укажите персонажа или локацию. Пустые теги допустимы: автоподбор их пропустит.',wraplength=940).pack(anchor='w',padx=10,pady=8)
        body=ttk.Frame(win);body.pack(fill='both',expand=True,padx=10);can=tk.Canvas(body,highlightthickness=0);bar=ttk.Scrollbar(body,orient='vertical',command=can.yview);bar.pack(side='right',fill='y');can.pack(side='left',fill='both',expand=True);can.configure(yscrollcommand=bar.set);inner=ttk.Frame(can);wid=can.create_window((0,0),window=inner,anchor='nw');inner.bind('<Configure>',lambda e:can.configure(scrollregion=can.bbox('all')));can.bind('<Configure>',lambda e:can.itemconfigure(wid,width=e.width));inner.columnconfigure(2,weight=1)
        entries=[]
        for i,(path,h,k,tag) in enumerate(items):
            ttk.Label(inner,text=path.name,wraplength=420).grid(row=i,column=0,sticky='w',padx=4,pady=3)
            ttk.Button(inner,text='Фото',command=lambda p=path:openfile(p)).grid(row=i,column=1,padx=4)
            var=tk.StringVar(value=tag);ttk.Entry(inner,textvariable=var).grid(row=i,column=2,sticky='ew',padx=4);entries.append(var)
        approved=tk.BooleanVar(value=False);ttk.Checkbutton(win,text='Подтверждаю: все выбранные изображения утверждены для текущего проекта.',variable=approved).pack(anchor='w',padx=10,pady=8)
        def commit():
            if not approved.get():mb.showwarning('Подтверждение','Подтвердите утверждение выбранных изображений.',parent=win);return
            new=[];created=[]
            try:
                for (path,h,k,tag),var in zip(items,entries):
                    dest=folder/(k+path.suffix.lower())
                    if c.digest(path)!=h:raise ValueError('Исходник изменился: '+path.name)
                    with path.open('rb') as src, dest.open('xb') as out:
                        created.append(dest);shutil.copyfileobj(src,out)
                    if c.digest(dest)!=h:raise ValueError('Ошибка копирования: '+path.name)
                    new.append({'id':k,'file':str(dest),'tags':list(dict.fromkeys(x.strip() for x in var.get().split(',') if x.strip())),'sha256':h,'status':'APPROVED'})
                c.write(self.pp()/'references.json',self.refs+new)
            except Exception as e:
                for f in created:f.unlink(missing_ok=True)
                mb.showerror('Импорт',str(e),parent=win);return
            self.refs.extend(new);self.refresh_refs();self.status.set(f'Добавлено: {len(new)}. Дубликатов: {skipped}');win.destroy();mb.showinfo('Референсы',f'Добавлено: {len(new)}. Дубликатов: {skipped}.',parent=self)
        ttk.Button(win,text=f'Добавить все ({len(items)})',command=commit).pack(side='left',padx=10,pady=10);ttk.Button(win,text='Отмена',command=win.destroy).pack(side='left',padx=4)
    def refresh_refs(self):
        self.ref_list.delete(*self.ref_list.get_children())
        for x in self.refs:self.ref_list.insert('','end',values=(x['id'],', '.join(x['tags']),x['file']))
    def view_ref(self):
        s=self.ref_list.selection();
        if s:openfile(self.ref_list.item(s[0],'values')[2])
    def load_plan(self):
        self.require();p=fd.askopenfilename(filetypes=[('TXT','*.txt')]);
        if not p:return
        rows=c.import_plan(Path(p).read_text(encoding='utf-8-sig'),txt(self.script))
        if self.rows and not mb.askyesno('Замена','Заменить текущую карту сцен? Исходные фото не удаляются.'):return
        self.rows=rows;self.selected=None;self.clear_editor();self.refresh_rows();self.save()
    def make_draft(self):
        self.require();n=sd.askinteger('Черновик','Количество сцен (ориентир):',initialvalue=22,minvalue=1,maxvalue=100,parent=self)
        if not n:return
        if self.rows and not mb.askyesno('Замена','Заменить текущую карту сцен?'):return
        self.rows=c.draft(txt(self.script),n);self.selected=None;self.clear_editor();self.refresh_rows();self.save()
    def add_scene(self):
        self.require();self.rows.append({'anchor':'','prompt':'','image':'','refs':[],'refs_confirmed':False});self.refresh_rows();self.tree.selection_set(str(len(self.rows)-1));self.select_scene()
    def refresh_rows(self):
        self.tree.delete(*self.tree.get_children())
        for i,r in enumerate(self.rows):self.tree.insert('','end',iid=str(i),values=(i+1,r['anchor'],Path(r['image']).name if r['image'] else '—',('OK ' if r.get('refs_confirmed') else '? ')+str(len(r.get('refs',[]))+int(self.previous_frame(i) is not None))))
    def clear_editor(self):settext(self.anchor,'');settext(self.prompt,'');self.ref_ids.set('');self.use_next.set(False);self.next_toggle.state(['disabled'])
    def select_scene(self,*_):
        s=self.tree.selection()
        if not s:return
        self.selected=int(s[0]);r=self.rows[self.selected];settext(self.anchor,r['anchor']);settext(self.prompt,r['prompt']);self.ref_ids.set(', '.join(r.get('refs',[])));self.sync_next();self.show_ref_info()
    def previous_frame(self,i,strict=False):
        if i<=0 or i>=len(self.rows) or not self.rows[i-1].get('use_this_frame_for_next'):return None
        r=self.rows[i-1];p=Path(r.get('image') or '')
        if not p.is_file() or p.suffix.lower() not in c.IMG:
            if strict:raise ValueError(f'Фото сцены {i} недоступно. Назначьте его заново или выключите переключатель.')
            return None
        return {'id':f'PREV_SCENE_{i:03d}','file':str(p),'sha256':c.digest(p),'kind':'previous_generated_frame'}
    def sync_next(self):
        r=self.getrow();self.use_next.set(bool(r.get('use_this_frame_for_next')));self.next_toggle.state(['!disabled'] if self.selected+1<len(self.rows) and (r.get('use_this_frame_for_next') or Path(r.get('image') or '').is_file()) else ['disabled'])
    def toggle_next(self):
        r=self.getrow();on=bool(self.use_next.get())
        if on and (self.selected+1>=len(self.rows) or not Path(r.get('image') or '').is_file()):
            self.use_next.set(False);raise ValueError('Сначала назначьте фото; должна существовать следующая сцена.')
        r['use_this_frame_for_next']=on;self.save();i=self.selected
        # Update count without rebuilding the tree or losing unsaved editor text.
        j=i+1
        if j<len(self.rows):
            q=self.rows[j];self.tree.set(str(j),'refs',('OK ' if q.get('refs_confirmed') else '? ')+str(len(q.get('refs',[]))+int(on)))
        self.status.set('Кадр добавлен в референсы следующей сцены' if on else 'Кадр исключён из референсов следующей сцены')
    def getrow(self):
        if self.selected is None or self.selected>=len(self.rows):raise ValueError('Выберите сцену')
        return self.rows[self.selected]
    def auto_refs(self):
        return az_wardrobe_v3.auto_one(self)
    def auto_all_refs(self):
        return az_wardrobe_v3.auto_all(self)
    def edit_ref_tags(self):
        ss=self.ref_list.selection()
        if not ss:raise ValueError('Выберите референс')
        key=self.ref_list.item(ss[0],'values')[0];r=next(x for x in self.refs if x['id']==key)
        val=sd.askstring('Теги','Теги через запятую (например Laura, face или Naranjo):',initialvalue=', '.join(r['tags']),parent=self)
        if val is None:return
        r['tags']=list(dict.fromkeys(x.strip() for x in val.split(',') if x.strip()));c.write(self.pp()/'references.json',self.refs);self.refresh_refs()
    def show_ref_info(self):
        if not hasattr(self,'ref_info'):return
        by={r['id']:r for r in self.refs};ids=[x.strip() for x in self.ref_ids.get().split(',') if x.strip()]
        parts=[k+' · '+', '.join(by[k]['tags']) if k in by else k+' (не найден)' for k in ids]
        if self.selected is not None and self.selected<len(self.rows):
            prev=self.previous_frame(self.selected)
            if prev:parts.append('Кадр предыдущей сцены: '+Path(prev['file']).name)
            elif self.selected>0 and self.rows[self.selected-1].get('use_this_frame_for_next'):parts.append('ВНИМАНИЕ: предыдущий кадр недоступен')
            r=self.rows[self.selected];missing=r.get('director_missing',[])
            if missing:parts.append('Нет подходящих: '+', '.join(missing))
            if r.get('director_notes'):parts.append(' '.join(r['director_notes']))
        self.ref_info.set(' | '.join(parts) if parts else 'Референсы не выбраны')
    def choose_refs(self):
        self.getrow();win=tk.Toplevel(self);win.title('Референсы сцены');win.geometry('780x500');win.transient(self);win.grab_set()
        lb=tk.Listbox(win,selectmode='multiple',exportselection=False);lb.pack(fill='both',expand=True);old={x.strip() for x in self.ref_ids.get().split(',')};items=[r for r in self.refs if r.get('status')=='APPROVED']
        for i,r in enumerate(items):
            lb.insert('end',r['id']+' | '+', '.join(r['tags'])+' | '+Path(r['file']).name)
            if r['id'] in old:lb.selection_set(i)
        prev=self.previous_frame(self.selected)
        if prev:ttk.Label(win,text='Дополнительно: кадр предыдущей сцены — '+Path(prev['file']).name).pack(anchor='w');ttk.Button(win,text='Открыть предыдущий кадр',command=lambda:openfile(prev['file'])).pack(anchor='w')
        def done():self.ref_ids.set(', '.join(items[i]['id'] for i in lb.curselection()));win.destroy()
        def view():
            ss=lb.curselection()
            if ss:az_scene_refs_gallery_v2.open_gallery(self,win,lb,items,int(ss[0]))
        ttk.Button(win,text='Применить выбор',command=done).pack(side='left');ttk.Button(win,text='Открыть выбранное фото',command=view).pack(side='left')
    def clipboard_text(self,s):
        if not s.strip():raise ValueError('Нет текста')
        self.clipboard_clear();self.clipboard_append(s);self.update_idletasks();self.status.set('Скопировано в буфер обмена')
    def continuity_prompt(self,i,prompt):
        original=prompt
        if self.previous_frame(i,strict=True):
            original=original+'\nИспользовать приложенный кадр предыдущей сцены для визуальной преемственности внешности, одежды и обстановки, если они совпадают по сюжету. Новое действие и композиция — согласно текущей сцене.'
        # Only modify the outgoing text, never saved rows/prompts, refs, or approvals.
        # CURRENT_API always retains its exact legacy prompt for comparison.
        enabled=bool(getattr(self,'az_director_enabled',None) and self.az_director_enabled.get())
        if enabled and self.az_leo_profile.get()!='CURRENT_API':
            return az_dir4.apply(i,original,self.rows)
        return original
    def copy_prompt(self):self.getrow();self.clipboard_text(self.continuity_prompt(self.selected,txt(self.prompt)))
    def copy_with_refs(self):
        self.getrow();prev=self.previous_frame(self.selected,strict=True);self.clipboard_text(self.continuity_prompt(self.selected,txt(self.prompt))+'\nРеференсы: '+self.ref_ids.get()+(' ; '+prev['file'] if prev else ''))
    def copy_all(self):
        if not self.rows:raise ValueError('Нет сцен')
        self.clipboard_text('\n\n'.join(f"СЦЕНА {i:03d}\n{self.continuity_prompt(i-1,r['prompt'])}\nРеференсы: {', '.join(r.get('refs',[]))}" for i,r in enumerate(self.rows,1)))
    def prompt_keys(self,event):
        # Windows sends keycode 67 for physical C, including Russian layout.
        if event.keysym.lower() in ('c','cyrillic_es') or (sys.platform=='win32' and event.keycode==67):
            try:self.clipboard_text(self.prompt.get('sel.first','sel.last'))
            except tk.TclError:self.copy_prompt()
            return 'break'
    def confirm_all(self):
        if not self.rows:raise ValueError('Нет сцен')
        if any(not r['prompt'].strip() or r['prompt'].startswith('DRAFT') for r in self.rows):raise ValueError('Сначала подготовьте все художественные промпты')
        if self.selected is not None and self.selected<len(self.rows):
            r=self.rows[self.selected]
            if txt(self.prompt).strip()!=r['prompt'].strip() or txt(self.anchor).strip()!=r['anchor'].strip() or [x.strip() for x in self.ref_ids.get().split(',') if x.strip()]!=r.get('refs',[]):raise ValueError('Есть несохранённые правки сцены. Нажмите «Подтвердить и сохранить».')
        missing=[str(i) for i,r in enumerate(self.rows,1) if r.get('director_missing')]
        msg='Подтвердить все назначения только после проверки изображений и одежды?'
        if missing:msg+='\nНе найдено часть референсов для сцен '+', '.join(missing)+'. Можно продолжить только если вы сознательно принимаете эти пропуски.'
        if not mb.askyesno('Приёмка референсов',msg,parent=self):return
        for r in self.rows:c.validate_refs({**r,'refs_confirmed':True},self.refs)
        for r in self.rows:r['refs_confirmed']=True
        i=self.selected;self.refresh_rows();self.save()
        if i is not None and i<len(self.rows):self.tree.selection_set(str(i));self.select_scene()
    def commit_scene(self):
        r=self.getrow();ids=[x.strip() for x in self.ref_ids.get().split(',') if x.strip()];new={**r,'anchor':txt(self.anchor).strip(),'prompt':txt(self.prompt).strip(),'refs':list(dict.fromkeys(ids)),'refs_confirmed':True};c.validate_refs(new,self.refs);r.update(new);i=self.selected;self.refresh_rows();self.tree.selection_set(str(i));self.save()
    def pick_image(self):
        r=self.getrow();p=fd.askopenfilename(filetypes=[('Изображения','*.jpg *.jpeg *.png *.webp *.bmp')]);
        if p:r['image']=str(Path(p).resolve());i=self.selected;self.refresh_rows();self.tree.selection_set(str(i));self.select_scene();self.save()
    def import_images(self):
        if not self.rows:raise ValueError('Сначала создайте или импортируйте сцены')
        p=fd.askdirectory();
        if not p:return
        by={}
        for f in Path(p).iterdir():
            if f.is_file() and f.suffix.lower() in c.IMG:
                m=re.fullmatch(r'(?:SHOT[_ -]?)?(\d{1,3})',f.stem,re.I)
                if m:
                    n=int(m.group(1));
                    if n in by:raise ValueError('Дубликат номера '+str(n))
                    by[n]=str(f.resolve())
        if not by:raise ValueError('Нужны имена SHOT_001.jpg, SHOT_002.png и т. п. Ненумерованные файлы назначайте вручную.')
        for i,r in enumerate(self.rows,1):
            if i in by:r['image']=by[i]
        self.selected=None;self.clear_editor();self.refresh_rows();self.save();self.status.set('Назначено по номерам; проверьте соответствие')
    def view_image(self):
        p=self.getrow()['image'];
        if not p:raise ValueError('Фото не выбрано')
        openfile(p)
    def remove_scene(self):
        self.getrow();
        if mb.askyesno('Удалить','Удалить сцену из карты? Фото останется на диске.'):
            self.rows.pop(self.selected);self.selected=None;self.clear_editor();self.refresh_rows();self.save()
    def export_prompts(self):
        self.require();c.locate(txt(self.script),self.rows);data=[]
        for i,r in enumerate(self.rows,1):
            if not r['prompt'] or r['prompt'].startswith('DRAFT'):raise ValueError(f'Кадр {i}: доработайте черновик промпта')
            refs=c.validate_refs(r,self.refs);prev=self.previous_frame(i-1,strict=True)
            if prev:refs.append(prev)
            data.append((i,{**r,'prompt':self.continuity_prompt(i-1,r['prompt'])},refs))
        dest=self.current/'prompt_exports'/time.strftime('%Y%m%d_%H%M%S');dest.mkdir(parents=True,exist_ok=False);(dest/'references').mkdir();lines=[];manifest=[]
        for i,r,refs in data:
            paths=[]
            for ref in refs:
                src=Path(ref['file']);name=('CONTINUITY_'+ref['id'] if ref.get('kind')=='previous_generated_frame' else ref['id'])+src.suffix.lower();target=dest/'references'/name
                if not target.exists():shutil.copy2(src,target)
                paths.append({'id':ref['id'],'file':'references/'+name,'sha256':c.digest(target),**({'kind':ref['kind']} if ref.get('kind') else {})})
            lines.extend([f'SHOT {i:03d}',r['prompt'],'REFERENCE INPUTS: '+', '.join(x['file'] for x in paths),'']);manifest.append({'shot':i,'prompt':r['prompt'],'anchor':r['anchor'],'reference_inputs':paths})
        (dest/'prompts.txt').write_text('\n'.join(lines),encoding='utf-8');c.write(dest/'generation_package.json',manifest)
        with (dest/'prompts.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(['shot','anchor','prompt','reference_files']);w.writerows((r['shot'],r['anchor'],r['prompt'],'; '.join(x['file'] for x in r['reference_inputs'])) for r in manifest)
        self.status.set('Пакет промптов сохранён; прикрепите фото в генераторе вручную');openfile(dest)
    def az_change_leo_profile(self):
        name=self.az_leo_profile.get()
        az_lp.save_preference(self.repo,name)
        p=az_lp.get_profile(name)
        self.status.set(f'Leonardo: {name} · {p["model"]} · {p["width"]}x{p["height"]} (без генерации)')
    def az_show_leo_profile(self):
        name=self.az_leo_profile.get()
        p=az_lp.get_profile(name)
        # Validate a representative request offline, without uploading references.
        demo=[{'image':{'id':'00000000-0000-4000-8000-000000000001','type':'UPLOADED'},'strength':'HIGH'}]
        demo_plan=az_auto.select(name,'TEST (not submitted)',demo)
        payload=az_lp.build_payload(demo_plan['profile'],'TEST (not submitted)',demo)
        mb.showinfo('Профиль Leonardo (без API)',
            f'Профиль: {name}\nМодель: {p["model"]}\nРазмер: {p["width"]}x{p["height"]}\n'
            f'Стиль: {p["style"] or "по умолчанию"}\nPrompt Enhance: {p["prompt_enhance"]}\n'
            f'Референсы: {len(payload["parameters"]["guidances"]["image_reference"])} (тестовый образец)\n\n'
            +p['description']+'\n\nСведения о стоимости API отсутствуют; любое создание кадра требует отдельного подтверждения.',parent=self)
    def az_preview_director_plan(self):
        if not self.rows:
            mb.showinfo('Режиссёрский план','Нет сцен для планирования',parent=self);return
        name=self.az_leo_profile.get()
        lines=[];totals={};excluded=0
        for i,row in enumerate(self.rows,1):
            if row.get('image') and Path(row['image']).is_file():
                excluded+=1;continue
            if row.get('leo_candidate') and Path(row['leo_candidate']).is_file():
                excluded+=1;continue
            # Offline simulation only. No reference upload or API calls.
            reflookup={v.get('id'):v for v in self.refs}
            refs=[reflookup.get(k,{'id':k}) for k in row.get('refs',[])]
            plan=az_auto.select(name,row.get('prompt',''),refs)
            actual=plan['profile'];totals[actual]=totals.get(actual,0)+1
            weights=az_rp.preview(actual,refs) if refs else '(референсы не назначены)'
            lines.append(f'{i:03d}: {actual} — {plan["reason"]}\n' +
                         '\n'.join('    '+x for x in weights.splitlines()))
        summary='\n'.join(f'{k}: {v}' for k,v in sorted(totals.items()))
        result=(f'Проект {self.project.get()}, глава {self.chapter.get()}\n'
                f'Режим: {name}\nУже есть изображение/кандидат: {excluded}\n'
                f'Сцен без готового изображения: {sum(totals.values())}\n{summary}\n\n'
                +'\n'.join(lines))
        win=tk.Toplevel(self);win.title('План генераций по сценам — без API');win.geometry('840x600');win.transient(self)
        area=tk.Text(win,wrap='word');area.pack(fill='both',expand=True,padx=10,pady=10)
        area.insert('1.0',result);area.configure(state='disabled')
        ttk.Button(win,text='Закрыть',command=win.destroy).pack(pady=8)
    def az_preview_reference_weights(self):
        r=self.getrow()
        selected=self.az_leo_profile.get()
        reflookup={x.get('id'):x for x in self.refs}
        refs=[reflookup.get(k,{'id':k}) for k in r.get('refs',[])]
        if not refs:
            mb.showinfo('Приоритеты референсов','У сцены пока не выбраны референсы.',parent=self);return
        profile=az_auto.select(selected,r.get('prompt',''),refs)['profile']
        mb.showinfo('Референсы сцены — без API',
                    f'Сцена {self.selected+1:03d}\nПрофиль: {profile}\n\n'+az_rp.preview(profile,refs),parent=self)
    def az_director_preview(self):
        self.require()
        if not self.rows:raise ValueError('Нет сцен для режиссёрского плана')
        win=tk.Toplevel(self);win.title('Режиссёрский план главы — без API');win.geometry('1000x720');win.transient(self)
        body=ttk.Frame(win,padding=8);body.pack(fill='both',expand=True)
        scroll=ttk.Scrollbar(body,orient='vertical');scroll.pack(side='right',fill='y')
        field=tk.Text(body,wrap='word',font=('Consolas',10),yscrollcommand=scroll.set)
        field.pack(side='left',fill='both',expand=True);scroll.configure(command=field.yview)
        field.insert('1.0',az_dir4.preview(self.rows));field.configure(state='disabled')
        ttk.Button(win,text='Закрыть',command=win.destroy).pack(pady=8)

    def az_generate_chapter(self):
        az_story06_batch.generate_chapter(self,c,leo)
    def leo_provider(self):
        p=leo.provider(self.repo,self.leo_key)
        if not p.api_key:
            raise RuntimeError('Leonardo: ключ не найден в окружении или общей конфигурации .env ATLAS ZERO. Проверьте штатный загрузчик настроек ОС. Повторный ввод ключа не требуется.')
        return p
    def leo_check(self):
        p=self.leo_provider()
        if not p:return
        self.busy=True;self.freeze();self.status.set('Leonardo: проверка доступа (без генерации)')
        def worker():
            try:p._request_json(method='GET',path='/me');self.events.put(('leo_check','Leonardo: доступ подтверждён'))
            except Exception as e:self.events.put(('leo_error',str(e).replace(p.api_key,'[REDACTED]')))
        threading.Thread(target=worker,daemon=True).start()
    def leo_generate(self):
        r=self.getrow();i=self.selected;prompt=txt(self.prompt).strip()
        if not prompt or prompt.startswith('DRAFT'):raise ValueError('Доработайте промпт')
        if not r.get('refs_confirmed') or prompt!=r['prompt'] or txt(self.anchor).strip()!=r['anchor'] or [x.strip() for x in self.ref_ids.get().split(',') if x.strip()]!=r.get('refs',[]):raise ValueError('Сначала подтвердите и сохраните промпт и референсы сцены')
        refs=c.validate_refs(r,self.refs);prev=self.previous_frame(i,strict=True)
        if prev:refs.append(prev)
        if not 1<=len(refs)<=6:raise ValueError('Нужно 1–6 референсов, включая предыдущий кадр')
        leo.prepare_prompt(self.continuity_prompt(i,prompt))
        p=self.leo_provider()
        if not p:return
        requested=self.az_leo_profile.get();decision=az_auto.select(requested,prompt,refs);profile_name=decision['profile'];pr=az_lp.get_profile(profile_name)
        if not mb.askyesno('Платная генерация',f'Сцена {i+1:03d}\nРежим: {requested}\nПрофиль сцены: {profile_name}\nПричина: {decision["reason"]}\nМодель: {pr["model"]}\n{pr["width"]}×{pr["height"]}, 1 изображение, {len(refs)} референсов.\nСтоимость зависит от тарифа Leonardo и не проверена.\nРазрешаете отправку файлов и одну платную генерацию?',parent=self):return
        dest=self.current/'leonardo'/f'SHOT_{i+1:03d}'/uuid.uuid4().hex
        prompt=self.continuity_prompt(i,prompt);self.leo_index=i;self.busy=True;self.freeze();self.next_toggle.state(['disabled']);self.progress.configure(mode='indeterminate');self.progress.start(10)
        def worker():
            try:
                path=leo.generate(p,prompt,refs,dest,lambda msg:self.events.put(('status',msg)),profile_name=profile_name);self.events.put(('leo_image',path))
            except Exception as e:self.events.put(('leo_error',str(e).replace(p.api_key,'[REDACTED]')))
        threading.Thread(target=worker,daemon=True).start()
    def leo_recover(self):
        self.getrow();i=self.selected
        found=leo.recoverable(self.current/'leonardo'/f'SHOT_{i+1:03d}')
        if not found:raise ValueError('Нет сохранённого ID генерации для этой сцены. Новая генерация не отправлена.')
        dest,gid=found;p=self.leo_provider()
        self.leo_index=i;self.busy=True;self.freeze();self.next_toggle.state(['disabled']);self.progress.configure(mode='indeterminate');self.progress.start(10)
        self.status.set('Leonardo: получение готового кадра без новой генерации')
        def worker():
            try:self.events.put(('leo_image',leo.recover(p,dest,gid,lambda msg:self.events.put(('status',msg)))))
            except Exception as e:self.events.put(('leo_error',str(e).replace(p.api_key,'[REDACTED]')))
        threading.Thread(target=worker,daemon=True).start()
    def leo_review(self):
        r=self.getrow();path=Path(r.get('leo_candidate') or '')
        if not path.is_file():raise ValueError('Нет нового результата Leonardo для этой сцены')
        i=self.selected;win=tk.Toplevel(self);win.title(f'Приёмка сцены {i+1:03d}');win.geometry('900x660');win.transient(self);win.grab_set()
        try:
            from PIL import Image,ImageTk
            im=Image.open(path);im.thumbnail((850,530));win.preview=ImageTk.PhotoImage(im);ttk.Label(win,image=win.preview).pack(expand=True)
        except Exception:ttk.Label(win,text='Предпросмотр недоступен. Откройте фотографию кнопкой ниже.').pack(expand=True)
        buttons=ttk.Frame(win);buttons.pack(pady=10)
        ttk.Button(buttons,text='Открыть фото',command=self.safe(lambda:openfile(path))).pack(side='left',padx=5)
        def finish(ok):
            if ok:r['image']=str(path);r['leo_approved_sha256']=c.digest(path)
            r['leo_candidate']='';self.save();self.refresh_rows();self.tree.selection_set(str(i));self.select_scene();win.destroy();self.status.set('Кадр утверждён' if ok else 'Кадр отклонён; прежнее фото сохранено')
        ttk.Button(buttons,text='Утвердить',command=self.safe(lambda:finish(True))).pack(side='left',padx=5)
        ttk.Button(buttons,text='Отклонить',command=self.safe(lambda:finish(False))).pack(side='left',padx=5)
    def pick_audio(self):
        p=fd.askopenfilename(filetypes=[('Audio','*.mp3 *.wav *.m4a *.aac')]);
        if p:self.audio.set(p);self.save()
    def find_audio(self,quiet=False):
        p=az_montage_only.find_existing_audio(self.repo,self.project.get(),self.chapter.get(),self.language.get(),self.audio.get())
        if p:self.audio.set(str(p));self.save() if self.current and not quiet else None
        elif not quiet:mb.showinfo('Озвучка','Файл этой главы автоматически не найден. Выберите готовый MP3 вручную.',parent=self)
    def check(self):
        self.require()
        p=az_montage_only.find_existing_audio(self.repo,self.project.get(),self.chapter.get(),self.language.get(),self.audio.get())
        if p:self.audio.set(str(p))
        audio=Path(self.audio.get())
        if not audio.is_file():raise ValueError('Озвучка главы не найдена. Проверьте ES_TTS_OUTPUT или нажмите «Выбрать».')
        if not all(shutil.which(x) for x in ('ffmpeg','ffprobe')):raise ValueError('FFmpeg/ffprobe отсутствуют в PATH')
        prepared,approved,reused=az_montage_only.montage_rows(self.rows)
        c.locate(txt(self.script),prepared)
        self._az_montage_rows=prepared
        self.dur=c.duration(audio)
        self.status.set(f'Монтаж: {approved} утверждённых фото, {reused} сцен покрыто повторами; аудио {self.dur:.1f} с')
        return audio
    def freeze(self):
        self.frozen=[]
        def walk(w):
            for child in w.winfo_children():
                if isinstance(child,(ttk.Button,ttk.Entry,ttk.Combobox,tk.Text,ttk.Treeview)):
                    try:
                        if isinstance(child,tk.Text):old=child.cget('state');child.configure(state='disabled')
                        else:old=child.state();child.state(['disabled'])
                        self.frozen.append((child,old))
                    except tk.TclError:pass
                walk(child)
        walk(self)
        # log must remain writable
        self.log.configure(state='normal')
    def unfreeze(self):
        for w,old in getattr(self,'frozen',[]):
            if isinstance(w,tk.Text):w.configure(state=old)
            else:
                w.state(['!disabled']);w.state(old)
        self.frozen=[]
    def render(self):
        audio=self.check();self.save();self.video=None;self.save();self.busy=True;self.progress['value']=0;self.status.set('Готовится монтаж');project,chapter,language=self.project.get(),self.chapter.get(),self.language.get();script=txt(self.script);rows=json.loads(json.dumps(self._az_montage_rows));base=self.current/'runs'/time.strftime('%Y%m%d_%H%M%S');base=base.with_name(base.name+'_'+uuid.uuid4().hex[:6]);self.log.delete('1.0','end');self.freeze()
        def work():
            try:
                manifest=c.make_package(project,chapter,script,rows,audio,base/'input',language);dest=base/'output';cmd=[sys.executable,'-u',str(APP/'build_photo_chapter.py'),'--manifest',str(manifest),'--audio',str(audio),'--destination',str(dest)];p=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding='utf-8',errors='replace',env={**os.environ,'PYTHONIOENCODING':'utf-8'});stage=''
                for line in p.stdout:
                    s=line.strip()
                    if s.startswith('STAGE '):stage=s;self.events.put(('status',{'STAGE VIDEO':'Рендер видео','STAGE AUDIO':'Сборка аудио','STAGE CHECK':'Декодирование и проверка'}.get(s,s)));self.events.put(('progress',{'STAGE VIDEO':10,'STAGE AUDIO':90,'STAGE CHECK':95}.get(s,0)))
                    elif s.startswith('out_time_us=') and stage=='STAGE VIDEO':
                        try:self.events.put(('progress',10+79*min(1,max(0,int(s.split('=')[1])/1e6/self.dur))))
                        except ValueError:pass
                    elif s.startswith(('PREPARE','COMMAND','SUCCESS','REVIEW','AUDIO','Error','Traceback')):self.events.put(('log',s))
                    elif '=' not in s or s.startswith('ValueError'):self.events.put(('log',s))
                if p.wait():raise ValueError('Сборщик завершился с ошибкой; см. журнал')
                out=dest/c.read(manifest)['output_filename'];
                if not out.is_file():raise ValueError('MP4 не найден')
                self.events.put(('video',str(out)))
            except Exception as e:self.events.put(('error',str(e)))
        threading.Thread(target=work,daemon=True).start()
    def view_video(self):
        if not self.video or not self.video.is_file():raise ValueError('Сначала соберите главу')
        openfile(self.video)
    def approve_video(self):
        if not self.video or not self.video.is_file():raise ValueError('Нет MP4')
        if not mb.askyesno('Приёмка','Весь MP4 со звуком просмотрен и утверждён?',parent=self):return
        self.mark(self.video);self.register_film(int(self.chapter.get()),self.video);self.status.set('Утверждено пользователем; включено в список фильма')
    def mark(self,p):
        p=Path(p);marker=p.with_name(p.stem+'.approval.json');
        if marker.exists():c.approved(p);return
        with marker.open('x',encoding='utf-8') as f:json.dump({'status':'APPROVED_BY_USER','video':str(p),'video_sha256':c.digest(p),'timestamp_local':time.strftime('%Y-%m-%dT%H:%M:%S')},f,ensure_ascii=False,indent=2)
    def film_data(self):
        p=self.pp()/'film.json';return c.read(p) if p.exists() else {}
    def register_film(self,n,p):
        d=self.film_data();k=str(n)
        if k in d and d[k]!=str(p) and not mb.askyesno('Версия','Заменить выбранную версию главы в списке фильма? Старый файл останется.'):return
        d[k]=str(p);c.write(self.pp()/'film.json',d);self.refresh_film()
    def refresh_film(self):
        self.filmlist.delete(*self.filmlist.get_children())
        for n,p in sorted(self.film_data().items(),key=lambda x:int(x[0])):self.filmlist.insert('','end',iid=n,values=(n,p))
    def add_film(self):
        p=fd.askopenfilename(filetypes=[('MP4','*.mp4')]);
        if not p:return
        n=sd.askinteger('Глава','Номер главы в этом проекте:',minvalue=1,maxvalue=99,parent=self)
        if not n:return
        p=Path(p).resolve();
        if not mb.askyesno('Приёмка','Подтверждаете, что это правильная полностью просмотренная и утверждённая глава текущего проекта и языка?',parent=self):return
        self.mark(p);self.register_film(n,p)
    def remove_film(self):
        s=self.filmlist.selection();
        if s:d=self.film_data();d.pop(s[0]);c.write(self.pp()/'film.json',d);self.refresh_film()
    def render_film(self):
        d=self.film_data();nums=sorted(map(int,d));
        if not nums or nums!=list(range(1,max(nums)+1)):raise ValueError('В списке отсутствуют главы. Нужна последовательность с 01 без пропусков.')
        if not mb.askyesno('Полный фильм',f'Собрать {len(nums)} утверждённых глав? Проверьте, что это все главы проекта. Возможен большой временный объём диска.',parent=self):return
        paths=[d[str(n)] for n in nums];dest=self.pp()/'films'/(time.strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:6]);self.busy=True;self.progress.configure(mode='indeterminate');self.progress.start(15);self.status.set('Сборка полного фильма');self.freeze()
        def work():
            try:self.events.put(('full',str(c.compile_film(paths,dest,lambda s:self.events.put(('status',s))))))
            except Exception as e:self.events.put(('error',str(e)))
        threading.Thread(target=work,daemon=True).start()
    def view_full(self):
        p=self.pp()/'last_film.json';
        if not p.is_file():raise ValueError('Полный фильм ещё не создан')
        openfile(c.read(p)['path'])
    def pump(self):
        try:
            while True:
                k,v=self.events.get_nowait()
                if k=='az_batch_image':
                    idx,path,done=v
                    try:
                        self.rows[idx]['leo_candidate']=path
                        self.save()
                        done.set()
                    except Exception:
                        done.set()
                        raise
                    continue
                if k=='az_batch_progress':
                    self.progress['value']=v
                    continue
                if k=='az_batch_done':
                    made,total,failed,message=v
                    self.busy=False;self.unfreeze()
                    self.progress.configure(mode='determinate',maximum=total,value=made)
                    i=self.selected
                    self.refresh_rows()
                    if i is not None and i<len(self.rows):self.tree.selection_set(str(i));self.select_scene()
                    self.status.set(f'Генерация главы: {made}/{total}, кандидаты сохранены для приёмки')
                    if failed:
                        mb.showerror('Leonardo: пакетная генерация',f'Готовых новых кадров: {made}/{total}\nПроблемные сцены: {failed}\n{message}\nОстальные сцены обработаны. Не повторяйте пакет без проверки журнала.',parent=self)
                    else:
                        mb.showinfo('Leonardo: пакетная генерация',f'Кандидаты готовы: {made}\nОткройте «Просмотр результата / приёмка» для утверждения. Ни один кадр не утверждён автоматически.',parent=self)
                    continue
                if k=='log':self.log.insert('end',v+'\n');self.log.see('end')
                elif k=='status':self.status.set(v)
                elif k=='progress':self.progress['value']=v
                else:
                    self.busy=False;self.unfreeze();self.progress.stop();self.progress.configure(mode='determinate');self.progress['value']=0 if k=='error' else 100
                    if k.startswith('leo_'):
                        if self.selected is not None:self.sync_next()
                        if k=='leo_error':self.status.set('Leonardo: ошибка');mb.showerror('Leonardo',v,parent=self)
                        elif k=='leo_check':self.status.set(v);mb.showinfo('Leonardo',v,parent=self)
                        elif k=='leo_image':
                            i=self.leo_index;self.rows[i]['leo_candidate']=v;self.save();self.tree.selection_set(str(i));self.select_scene();self.status.set('Leonardo: кадр готов, требуется приёмка');self.leo_review()
                    elif k=='error':self.status.set('Ошибка: '+v);self.log.insert('end',v+'\n');mb.showerror('Монтаж',v,parent=self)
                    elif k=='video':self.video=Path(v);self.save();self.status.set('MP4 готов — требуется просмотр');self.log.insert('end',v+'\n')
                    elif k=='az_director_draft_done':self.status.set('Черновой фильм готов — откройте режиссёрскую приёмку');mb.showinfo('Черновой фильм',v,parent=self)
                    elif k=='full':c.write(self.pp()/'last_film.json',{'path':v});self.status.set('Полный фильм готов — требуется просмотр')
        except queue.Empty:pass
        self.after(150,self.pump)
    def close(self):
        if self.busy:mb.showwarning('Монтаж','Дождитесь завершения монтажа');return
        self.save_previous();self.destroy()

az_ux_afterfilm_v1.install(Studio)

if __name__=='__main__':Studio().mainloop()
