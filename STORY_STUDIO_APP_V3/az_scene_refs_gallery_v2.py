# -*- coding: utf-8 -*-
"""Scene reference gallery: side arrows and a visible selection checkbox.

Selection is staged in the existing picker Listbox, not written to project
state. The picker's 'Применить выбор' and studio's explicit save remain authoritative.
"""
from pathlib import Path
import tkinter as tk
from tkinter import ttk


def open_gallery(studio, picker, listbox, items, initial):
    try:
        from PIL import Image, ImageTk
    except ImportError as exc:
        raise RuntimeError('Требуется Pillow: python -m pip install Pillow') from exc
    if not items:
        raise ValueError('В списке нет референсов')

    index = max(0, min(int(initial), len(items) - 1))
    state = {'index': index, 'preview': None, 'resize': None, 'size': None, 'syncing': False}
    window = tk.Toplevel(picker)
    window.title('Просмотр и выбор референсов сцены')
    window.geometry('1080x790')
    window.minsize(680, 420)
    window.transient(picker)
    window.grab_set()

    window.grid_columnconfigure(0, weight=1)
    window.grid_rowconfigure(2, weight=1)
    title = ttk.Label(window, anchor='center', font=('Segoe UI', 11, 'bold'))
    title.grid(row=0, column=0, sticky='ew', padx=12, pady=(8, 1))

    top = ttk.Frame(window)
    top.grid(row=1, column=0, sticky='ew', padx=15, pady=(1, 4))
    top.grid_columnconfigure(0, weight=1)
    subtitle = ttk.Label(top, anchor='w')
    subtitle.grid(row=0, column=0, sticky='ew')
    selected = tk.BooleanVar(master=window, value=False)

    def update_selection():
        i = state['index']
        state['syncing'] = True
        try:
            selected.set(i in listbox.curselection())
        finally:
            state['syncing'] = False

    def toggle_selection():
        if state['syncing']:
            return
        i = state['index']
        if selected.get():
            listbox.selection_set(i)
        else:
            listbox.selection_clear(i)
        # Keep picker selection in sync while preserving the entire multi-select.
        listbox.see(i)
        update_count()

    check = ttk.Checkbutton(top, text='Выбрать этот референс', variable=selected,
                            command=toggle_selection)
    check.grid(row=0, column=1, sticky='e', padx=(12, 0))

    stage = ttk.Frame(window)
    stage.grid(row=2, column=0, sticky='nsew', padx=10, pady=5)
    stage.grid_columnconfigure(0, weight=0)
    stage.grid_columnconfigure(1, weight=1)
    stage.grid_columnconfigure(2, weight=0)
    stage.grid_rowconfigure(0, weight=1)
    picture = ttk.Label(stage, anchor='center', justify='center')
    picture.grid(row=0, column=1, sticky='nsew', padx=6)

    count = ttk.Label(window, anchor='center')
    count.grid(row=3, column=0, sticky='ew', pady=(1, 2))
    def update_count():
        count.configure(text=f'Отмечено для сцены: {len(listbox.curselection())}. '
                             'Чтобы применить изменения, закройте просмотр и нажмите «Применить выбор».')

    def show():
        ref = items[state['index']]
        file = Path(ref.get('file', ''))
        title.configure(text=f'{state["index"] + 1} / {len(items)}   {ref.get("id", file.name)}')
        subtitle.configure(text=', '.join(str(x) for x in ref.get('tags', [])))
        update_selection()
        update_count()
        if not file.is_file():
            state['preview'] = None
            picture.configure(image='', text='Файл недоступен: ' + str(file))
            return
        try:
            max_width = max(220, stage.winfo_width() - 175)
            max_height = max(180, stage.winfo_height() - 18)
            with Image.open(file) as im:
                im.load()
                im.thumbnail((max_width, max_height), Image.Resampling.LANCZOS)
                photo = ImageTk.PhotoImage(im.copy(), master=window)
            state['preview'] = photo
            picture.configure(image=photo, text='')
        except Exception as exc:
            state['preview'] = None
            picture.configure(image='', text=f'Ошибка изображения: {exc}')

    def move(step):
        state['index'] = (state['index'] + step) % len(items)
        show()

    back = ttk.Button(stage, text='◀', width=5, command=lambda: move(-1))
    back.grid(row=0, column=0, sticky='ns', padx=(0, 2))
    forward = ttk.Button(stage, text='▶', width=5, command=lambda: move(1))
    forward.grid(row=0, column=2, sticky='ns', padx=(2, 0))
    if len(items) == 1:
        back.state(['disabled'])
        forward.state(['disabled'])

    footer = ttk.Frame(window)
    footer.grid(row=4, column=0, sticky='ew', padx=14, pady=(2, 9))
    ttk.Label(footer, text='← / → — листать; Пробел — выбрать / снять; Esc — закрыть').pack(side='left')

    def close():
        if state['resize']:
            window.after_cancel(state['resize'])
        try:
            window.grab_release()
        except tk.TclError:
            pass
        window.destroy()
        try:
            if picker.winfo_exists():
                picker.grab_set()
                picker.focus_set()
        except tk.TclError:
            pass

    ttk.Button(footer, text='Закрыть просмотр', command=close).pack(side='right')

    def resize(event):
        if event.widget not in (window, stage):
            return
        size = (stage.winfo_width(), stage.winfo_height())
        if size == state['size']:
            return
        state['size'] = size
        if state['resize']:
            window.after_cancel(state['resize'])
        state['resize'] = window.after(150, show)

    window.bind('<Left>', lambda event: move(-1))
    window.bind('<Right>', lambda event: move(1))
    def space(event):
        # ttk.Checkbutton handles the Space key itself when focused.
        if event.widget is check:
            return
        selected.set(not selected.get())
        toggle_selection()
        return 'break'
    window.bind('<space>', space)
    window.bind('<Escape>', lambda event: close())
    window.bind('<Configure>', resize)
    window.protocol('WM_DELETE_WINDOW', close)
    window.after(160, lambda: (show(), window.focus_set()))
    return window
