"""Read-only director-friendly browser for AZ visual drafts. No API calls."""
from __future__ import annotations
import json
import tkinter as tk
from tkinter import ttk, messagebox


def unwrap(data):
    if not isinstance(data, dict):
        raise ValueError('Данные раскадровки должны быть объектом JSON.')
    scenes = data.get('scenes')
    if not isinstance(scenes, list):
        scenes = data.get('result', {}).get('scenes') if isinstance(data.get('result'), dict) else None
    if not isinstance(scenes, list) or not scenes:
        raise ValueError('В раскадровке не обнаружен список сцен.')
    for index, item in enumerate(scenes, 1):
        if not isinstance(item, dict):
            raise ValueError('Некорректная сцена №{}'.format(index))
    return scenes


def _objects(project, category):
    state = getattr(project, 'state', {}) or {}
    concept = (state.get('results') or {}).get('concept') or {}
    items = concept.get(category) or []
    return {str(item.get('id')): item for item in items if isinstance(item, dict)}


def describe_scene(scene, project):
    characters = _objects(project, 'characters')
    costumes = _objects(project, 'costumes')
    locations = _objects(project, 'locations')
    props = _objects(project, 'props')
    blocks = []

    def add(title, content):
        if content is None:
            return
        if isinstance(content, (list, tuple)):
            content = ', '.join(str(i) for i in content)
        content = str(content).strip()
        if content:
            blocks.append('{}\n{}'.format(title, content))

    def references(key, catalog, main_key):
        return '\n'.join('{} — {}'.format(ref, catalog.get(str(ref), {}).get(main_key) or catalog.get(str(ref), {}).get('description') or 'Описание отсутствует') for ref in scene.get(key, []) or [])

    add('ДЕЙСТВИЕ', scene.get('action'))
    add('ЭМОЦИИ', scene.get('emotion'))
    add('КАМЕРА И РАКУРС', scene.get('camera'))
    add('СВЕТ', scene.get('light'))
    add('ПЕРСОНАЖИ', references('character_ids', characters, 'name'))
    add('КОСТЮМЫ', references('costume_ids', costumes, 'description'))
    location_id = str(scene.get('location_id') or '')
    if location_id:
        loc = locations.get(location_id, {})
        add('ЛОКАЦИЯ', location_id + '\n' + str(loc.get('description') or 'Нет описания в художественной концепции'))
    add('РЕКВИЗИТ', references('prop_ids', props, 'description'))
    add('ПРЕЕМСТВЕННОСТЬ', scene.get('continuity'))
    add('ПРОМПТ ДЛЯ КАДРА', scene.get('prompt_ru'))
    add('МЕТОД', scene.get('method'))
    add('ВОЗМОЖНЫЕ ПРОБЛЕМЫ', scene.get('risk'))
    add('ЗВУК', scene.get('sound'))
    add('ЯКОРЬ ИЗ СЦЕНАРИЯ', scene.get('anchor'))
    return '\n\n'.join(blocks)


def open_scene_review(parent, project, chapter, data):
    scenes = unwrap(data)
    win = tk.Toplevel(parent)
    win.title('ATLAS ZERO — Режиссёрский просмотр · Глава {:02d}'.format(int(chapter)))
    win.geometry('1250x790')
    win.minsize(800, 490)
    root = ttk.Frame(win, padding=12)
    root.pack(fill='both', expand=True)
    ttk.Label(root, text='Глава {:02d} · {} сцен · ЧЕРНОВИК, НЕ УТВЕРЖДЕНО'.format(int(chapter), len(scenes)), font=('Segoe UI', 12, 'bold')).pack(anchor='w')
    ttk.Label(root, text='Слева выберите сцену. Справа — описание кадра, промпт и привязка к референсам. Просмотр не изменяет проект.').pack(anchor='w', pady=(3, 10))
    pane = ttk.Panedwindow(root, orient='horizontal')
    pane.pack(fill='both', expand=True)
    left = ttk.Frame(pane)
    right = ttk.Frame(pane)
    pane.add(left, weight=1)
    pane.add(right, weight=3)
    tree = ttk.Treeview(left, columns=('location',), show='tree headings', selectmode='browse')
    tree.heading('#0', text='Сюжетный кадр')
    tree.heading('location', text='Локация')
    tree.column('#0', minwidth=180, width=230)
    tree.column('location', minwidth=95, width=125)
    scroll_left = ttk.Scrollbar(left, orient='vertical', command=tree.yview)
    tree.configure(yscrollcommand=scroll_left.set)
    tree.pack(side='left', fill='both', expand=True)
    scroll_left.pack(side='right', fill='y')
    for i, scene in enumerate(scenes):
        action = ' '.join(str(scene.get('action') or '').split())
        label = '{:02d} · {}'.format(i + 1, action[:58] + ('…' if len(action) > 58 else ''))
        tree.insert('', 'end', iid=str(i), text=label, values=(scene.get('location_id', ''),))
    heading = ttk.Label(right, font=('Segoe UI', 11, 'bold'), anchor='w', wraplength=750)
    heading.pack(fill='x', padx=(12, 0), pady=(0, 5))
    frame = ttk.Frame(right)
    frame.pack(fill='both', expand=True, padx=(12, 0))
    detail = tk.Text(frame, wrap='word', font=('Segoe UI', 10), padx=10, pady=10, state='disabled')
    scroll_right = ttk.Scrollbar(frame, orient='vertical', command=detail.yview)
    detail.configure(yscrollcommand=scroll_right.set)
    scroll_right.pack(side='right', fill='y')
    detail.pack(side='left', fill='both', expand=True)

    def update(_event=None):
        selection = tree.selection()
        if not selection:
            return
        i = int(selection[0]); scene = scenes[i]
        heading.configure(text='Кадр {:02d}/{} · {}'.format(i + 1, len(scenes), scene.get('id', '')))
        detail.configure(state='normal')
        detail.delete('1.0', 'end')
        detail.insert('1.0', describe_scene(scene, project))
        detail.configure(state='disabled')
        detail.yview_moveto(0)

    tree.bind('<<TreeviewSelect>>', update)
    tree.selection_set('0')
    update()
    ttk.Button(root, text='Закрыть просмотр', command=win.destroy).pack(anchor='e', pady=(10, 0))
    win.transient(parent)
    return win
