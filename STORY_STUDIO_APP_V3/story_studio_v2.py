# -*- coding: utf-8 -*-
"""ATLAS ZERO STORY STUDIO: thin local GUI over unmodified STORY05 builders.
Only Python stdlib + ffmpeg/ffprobe. Never writes inside original chapter sources.
"""
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

CHAPTERS = {
    '01': ('AZ_STORY05_CH01_STAGE', 'STORY05_CH01_REVIEW_BUILD_V1', 'build_story05_ch01.py', 'STORY05_CH01_SHOT_MAP_V2.csv', 'SHOTS', 43),
    '02': ('AZ_STORY05_CH02_BUILD', 'STORY05_CH02_REVIEW_BUILD_V1', 'build_story05_ch02.py', 'STORY05_ES_CH02_TIMELINE_APPROX_V1.csv', 'FRAMES', 45),
    '03': ('AZ_STORY05_CH03_BUILD', 'STORY05_CH03_REVIEW_BUILD_V1', 'build_story05_ch03.py', 'STORY05_CH03_SHOT_MAP_V1.csv', 'frames', 33),
    '04': ('AZ_STORY05_CH04_BUILD', 'STORY05_CH04_REVIEW_BUILD_V1', 'build_story05_ch04.py', 'STORY05_ES_CH04_SHOT_MAP_V1.csv', 'frames', 24),
    '05': ('AZ_STORY05_CH05_BUILD', 'STORY05_CH05_REVIEW_BUILD_V1', 'build_story05_ch05.py', 'STORY05_ES_CH05_SHOT_MAP_V1.csv', 'images', 22),
}


APP_DIR = Path(__file__).resolve().parent

def prepared_manifest(number):
    p = APP_DIR / 'prepared_chapters' / number / 'chapter.json'
    return p if p.is_file() else None

def available_chapters():
    p = APP_DIR / 'prepared_chapters'
    return sorted(set(CHAPTERS) | {x.name for x in p.iterdir() if x.is_dir() and re.fullmatch(r'[0-9]{2}', x.name) and (x/'chapter.json').is_file()}) if p.is_dir() else list(CHAPTERS)

def chapter_paths(repo, number):
    manifest = prepared_manifest(number)
    if manifest and number not in CHAPTERS:
        base = manifest.parent
        count = int(json.loads(manifest.read_text(encoding='utf-8'))['expected_shots'])
        return base, APP_DIR/'build_photo_chapter_v2_snapshot.py', base/'shot_map.csv', base/'images', count
    a, b, script, csv, photos, count = CHAPTERS[number]
    base = Path(repo) / a / b
    return base, base / script, base / csv, base / photos, count


def file_hash(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024*1024), b''):
            h.update(chunk)
    return h.hexdigest()


def probe(path):
    r = subprocess.run(['ffprobe','-v','error','-show_entries','format=duration:stream=codec_type,width,height',
                        '-of','json',str(path)], capture_output=True,text=True,encoding='utf-8',errors='replace')
    if r.returncode: raise RuntimeError('ffprobe: '+r.stderr[-800:])
    return json.loads(r.stdout)


def requirements(repo, number, audio):
    base, script, mapping, photos, expected = chapter_paths(repo, number)
    errors = []
    if not script.is_file(): errors.append('Нет сборщика: '+str(script))
    if not mapping.is_file(): errors.append('Нет монтажной карты: '+str(mapping))
    if not photos.is_dir(): errors.append('Нет каталога фотографий: '+str(photos))
    if not Path(audio).is_file(): errors.append('Не выбрана доступная озвучка')
    for exe in ('ffmpeg','ffprobe'):
        if not shutil.which(exe): errors.append(exe+' не найден в PATH')
    if mapping.is_file() and photos.is_dir():
        import csv
        try:
            with mapping.open('r',encoding='utf-8-sig',newline='') as f:
                rows=list(csv.DictReader(f,delimiter=';' if number=='01' else ','))
            if len(rows)!=expected: errors.append(f'Карта: {len(rows)} строк вместо {expected}')
            missing=[]
            for idx,row in enumerate(rows,1):
                if number=='01':
                    hits=list(photos.glob('STORY05_CH01_SHOT_'+str(row.get('shot',''))+'.*'))
                    ok=len(hits)==1
                elif number=='02':
                    ok=(photos/row['Frame_file']).is_file()
                elif number=='03':
                    ok=(photos/f'SHOT_{idx:03d}.jpg').is_file()
                elif number=='04':
                    ok=(base/row['IMAGE_FILE']).is_file()
                else:
                    ok=(base/row['image']).is_file()
                if not ok: missing.append(str(idx))
            if missing: errors.append('Отсутствуют/неоднозначны фотографии № '+', '.join(missing[:12]) + ('…' if len(missing)>12 else ''))
        except Exception as e: errors.append('Ошибка чтения монтажной карты: '+str(e))
    if number=='04' and not (base/'STORY05_CH04_AUDIO_ANCHOR_OFFSETS.json').is_file():
        errors.append('Нет файла аудио-привязок CH04')
    if number=='05' and not (base/'STORY05_ES_CH05_SCRIPT.txt').is_file():
        errors.append('Нет сценария CH05')
    if number not in CHAPTERS:
        if not (base/'script.txt').is_file(): errors.append('Нет сценария главы')
        if not errors:
            try:
                from build_photo_chapter_v2_snapshot import prepare
                prepare(prepared_manifest(number), Path(audio).resolve())
            except Exception as e: errors.append('Проверка карты/озвучки: '+str(e))
    return errors


class Studio(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('ATLAS ZERO — STORY STUDIO · Фотоистории')
        self.geometry('980x750')
        self.minsize(750,570)
        default_repo=Path(r'C:\Users\3dtool\OneDrive\Документы\GitHub\atlas_zero1')
        self.repo=tk.StringVar(value=str(default_repo if default_repo.exists() else Path.cwd()))
        self.chapter=tk.StringVar(value='06' if prepared_manifest('06') else '05')
        self.audio=tk.StringVar()
        self.output=tk.StringVar()
        self.status=tk.StringVar(value='Готово к проверке входных материалов')
        self.events=queue.Queue()
        self.busy=False
        self.last_video=None
        self._build()
        self._chapter_changed()
        self.after(150,self._pump)

    def _build(self):
        panel=ttk.Frame(self,padding=14)
        panel.pack(fill='both',expand=True)
        ttk.Label(panel,text='STORY STUDIO · PHOTO EDITION',font=('Segoe UI',16,'bold')).pack(anchor='w',pady=(0,8))
        ttk.Label(panel,text='STORY 05 · главы 01–05: исходные сборщики; новые главы: общий монтаж по карте.').pack(anchor='w',pady=(0,12))
        r=ttk.Frame(panel);r.pack(fill='x',pady=4)
        ttk.Label(r,text='Папка ATLAS ZERO',width=19).pack(side='left')
        ttk.Entry(r,textvariable=self.repo).pack(side='left',fill='x',expand=True)
        ttk.Button(r,text='Обзор…',command=self._pick_repo).pack(side='left',padx=5)
        r=ttk.Frame(panel);r.pack(fill='x',pady=4)
        ttk.Label(r,text='Глава STORY 05',width=19).pack(side='left')
        self.chapter_box=ttk.Combobox(r,textvariable=self.chapter,values=available_chapters(),width=8,state='readonly')
        self.chapter_box.pack(side='left')
        self.chapter_box.bind('<<ComboboxSelected>>',self._chapter_changed)
        ttk.Label(r,text='(подготовленные главы STORY 05)').pack(side='left',padx=12)
        r=ttk.Frame(panel);r.pack(fill='x',pady=4)
        ttk.Label(r,text='Готовая озвучка',width=19).pack(side='left')
        ttk.Entry(r,textvariable=self.audio).pack(side='left',fill='x',expand=True)
        ttk.Button(r,text='MP3 / WAV…',command=self._pick_audio).pack(side='left',padx=5)
        r=ttk.Frame(panel);r.pack(fill='x',pady=4)
        ttk.Label(r,text='Новая папка вывода',width=19).pack(side='left')
        ttk.Entry(r,textvariable=self.output).pack(side='left',fill='x',expand=True)
        ttk.Button(r,text='Выбрать…',command=self._pick_output).pack(side='left',padx=5)
        ttk.Label(panel,text='По умолчанию: STORY_STUDIO_OUTPUT/CHxx_дата-время. Существующие файлы не перезаписываются.',foreground='#606060').pack(anchor='w',pady=5)
        buttons=ttk.Frame(panel);buttons.pack(fill='x',pady=(12,9))
        self.check_btn=ttk.Button(buttons,text='1. Проверить входы',command=self.check);self.check_btn.pack(side='left',padx=2)
        self.render_btn=ttk.Button(buttons,text='2. Собрать главу MP4',command=self.render);self.render_btn.pack(side='left',padx=2)
        ttk.Button(buttons,text='3. Открыть MP4',command=self.open_video).pack(side='left',padx=2)
        ttk.Button(buttons,text='4. Утвердить после просмотра',command=self.approve).pack(side='left',padx=2)
        ttk.Label(panel,textvariable=self.status,font=('Segoe UI',10,'bold')).pack(anchor='w',pady=6)
        ttk.Label(panel,text='Журнал выполнения (не является художественной приёмкой):').pack(anchor='w')
        fr=ttk.Frame(panel);fr.pack(fill='both',expand=True)
        self.log=tk.Text(fr,wrap='word',height=15,font=('Consolas',9))
        self.log.pack(side='left',fill='both',expand=True)
        scroll=ttk.Scrollbar(fr,command=self.log.yview);scroll.pack(side='right',fill='y');self.log.config(yscrollcommand=scroll.set)
        ttk.Label(panel,text='Важно: монтажные переходы приблизительны; проверяйте сцены и речь до утверждения.',foreground='#8a5b15').pack(anchor='w',pady=(8,0))

    def _write(self,line):
        self.log.insert('end',str(line).rstrip()+'\n');self.log.see('end')

    def _pick_repo(self):
        p=filedialog.askdirectory(initialdir=self.repo.get(),title='Папка репозитория ATLAS ZERO')
        if p:self.repo.set(p)

    def _chapter_changed(self, event=None):
        if self.busy: return
        self.last_video=None
        self.output.set('')
        n=self.chapter.get()
        candidate=Path.home()/'Downloads'/'STORY05_TTS_V2'/'STORY05_ES_TTS_V2'/'OUTPUT'/'CHAPTERS_CLEAN'/f'STORY05_ES_CH{n}_CLEAN.mp3'
        self.audio.set(str(candidate) if candidate.is_file() else '')
        self.status.set('Готово к проверке входных материалов')

    def _pick_audio(self):
        p=filedialog.askopenfilename(title='Выбери озвучку выбранной главы',filetypes=[('Аудио','*.mp3 *.wav *.m4a *.aac'),('Все файлы','*.*')])
        if p:self.audio.set(p)

    def _pick_output(self):
        p=filedialog.askdirectory(title='Выбери родительский каталог для нового результата')
        if p:
            # Always generate a new child; never render into a selected existing folder.
            self.output.set(str(Path(p)/('CH'+self.chapter.get()+'_'+time.strftime('%Y%m%d_%H%M%S'))))

    def _destination(self):
        if self.output.get().strip():return Path(self.output.get().strip()).expanduser().resolve()
        return Path(self.repo.get())/'STORY_STUDIO_OUTPUT'/('CH'+self.chapter.get()+'_'+time.strftime('%Y%m%d_%H%M%S'))

    def _safety(self):
        repo=Path(self.repo.get()).resolve()
        dest=self._destination().resolve()
        base,_,_,_,_=chapter_paths(repo,self.chapter.get())
        if dest==repo or dest==base or base in dest.parents:
            raise RuntimeError('Папка результата не должна находиться внутри папки исходного сборщика.')
        if dest.exists():raise RuntimeError('Папка результата уже существует. Укажи новый путь (во избежание перезаписи).')
        if not repo.is_dir():raise RuntimeError('Репозиторий не найден')
        return repo,dest

    def check(self):
        if self.busy:return
        self.log.delete('1.0','end')
        errors=requirements(self.repo.get(),self.chapter.get(),self.audio.get().strip())
        base,script,_,_,_=chapter_paths(self.repo.get(),self.chapter.get())
        self._write('Исходная папка: '+str(base))
        self._write('Сборщик: '+str(script))
        self._write('Исходники не изменяются.')
        try:self._safety()
        except Exception as e:errors.append(str(e))
        if errors:
            self.status.set('Входы не готовы — рендер заблокирован')
            for e in errors:self._write('ОШИБКА: '+e)
        else:
            self.status.set('Предварительная проверка пройдена')
            self._write('Все файлы и инструменты обнаружены.' + (' Карта, SHA-256 и длительность озвучки проверены.' if self.chapter.get() not in CHAPTERS else ' Для аудио остаётся проверка длительности самим сборщиком.'))

    def render(self):
        if self.busy:return
        self.check()
        errors=requirements(self.repo.get(),self.chapter.get(),self.audio.get().strip())
        try:repo,dest=self._safety()
        except Exception as e:errors.append(str(e))
        if errors:return
        _,script,_,_,_=chapter_paths(repo,self.chapter.get())
        cmd=[sys.executable,'-u',str(script),'--audio',str(Path(self.audio.get()).resolve()),'--destination',str(dest)]
        if self.chapter.get() not in CHAPTERS:
            cmd += ['--manifest',str(prepared_manifest(self.chapter.get()))]
        self.busy=True;self.render_btn.state(['disabled']);self.check_btn.state(['disabled']);self.chapter_box.state(['disabled'])
        self.last_video=None
        self.status.set('Монтируется глава '+self.chapter.get()+'…')
        self._write('Запускается существующий Python-сборщик. Результат: '+str(dest))
        threading.Thread(target=self._work,args=(cmd,dest,self.chapter.get()),daemon=True).start()

    def _work(self,cmd,dest,chapter):
        try:
            # Never use shell=True; capture original script output directly.
            p=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,
                               encoding='utf-8',errors='replace',bufsize=1,env={**os.environ,'PYTHONIOENCODING':'utf-8'})
            for line in p.stdout:self.events.put(('line',line))
            code=p.wait()
            if code:raise RuntimeError('Сборщик завершился с кодом '+str(code))
            expected=dest/('STORY05_ES_CH'+chapter+'_REVIEW_V1.mp4')
            if not expected.is_file():raise RuntimeError('Готовый MP4 не найден: '+str(expected))
            data=probe(expected)
            types={s['codec_type'] for s in data.get('streams',[])}
            if not {'video','audio'}<=types:raise RuntimeError('MP4 не содержит оба потока')
            self.events.put(('done',str(expected)))
        except Exception as e:self.events.put(('error',str(e)))

    def _pump(self):
        try:
            while True:
                kind,payload=self.events.get_nowait()
                if kind=='line':self._write(payload)
                elif kind in ('done','error'):
                    self.busy=False;self.render_btn.state(['!disabled']);self.check_btn.state(['!disabled']);self.chapter_box.state(['!disabled','readonly'])
                    if kind=='done':
                        self.last_video=Path(payload)
                        self.status.set('MP4 готов; требуется художественная приёмка')
                        self._write('ГОТОВО: '+payload)
                    else:
                        self.status.set('Ошибка или неполный рендер')
                        self._write('ОШИБКА: '+payload)
        except queue.Empty:pass
        self.after(150,self._pump)

    def open_video(self):
        p=self.last_video
        if not p or not p.is_file():
            p=filedialog.askopenfilename(title='Выбери созданный REVIEW MP4',filetypes=[('MP4','*.mp4')])
            if not p:return
            p=Path(p)
            self.last_video=p
        if sys.platform=='win32':os.startfile(str(p))
        else:messagebox.showinfo('MP4','Открой в видеопроигрывателе:\n'+str(p))
        self._write('Открыт для просмотра: '+str(p))

    def approve(self):
        p=self.last_video
        if not p or not p.is_file():messagebox.showwarning('Нет MP4','Сначала выбери или собери REVIEW MP4.');return
        if self.busy:return
        if not messagebox.askyesno('Подтверждение режиссёрской приёмки',
                'Ты лично просмотрел(а) весь MP4 со звуком и утверждаешь его для финального фильма?\n\n'+p.name):return
        marker=p.with_name(p.stem+'.approval.json')
        if marker.exists():messagebox.showwarning('Уже утверждено','Файл подтверждения существует; не перезаписываем.');return
        value={'status':'APPROVED_BY_USER','video':str(p),'video_sha256':file_hash(p),
               'timestamp_local':time.strftime('%Y-%m-%dT%H:%M:%S'),
               'method':'explicit GUI confirmation; not automated artistic scoring'}
        marker.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
        self.status.set('Утверждено пользователем')
        self._write('Файл утверждения: '+str(marker))


if __name__=='__main__':
    Studio().mainloop()
