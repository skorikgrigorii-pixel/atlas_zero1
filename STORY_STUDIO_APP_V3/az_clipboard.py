"""Shared clipboard bindings for Tk text controls, including modal dialogs."""
import sys
import tkinter as tk
from tkinter import ttk

TAG = 'AZClipboard'
KEYS = {'a':'all','c':'copy','v':'paste','x':'cut','z':'undo',
        'cyrillic_ef':'all','cyrillic_es':'copy','cyrillic_em':'paste',
        'cyrillic_che':'cut','cyrillic_ya':'undo'}
WIN_KEYS = {65:'all',67:'copy',86:'paste',88:'cut',90:'undo'}
TYPES = (tk.Text, tk.Entry, tk.Spinbox, ttk.Entry, ttk.Combobox, ttk.Spinbox)

def editable(w):
    if isinstance(w,ttk.Widget): return not (w.instate(['disabled']) or w.instate(['readonly']))
    return str(w.cget('state')) not in ('readonly','disabled')

def selection(w):
    try:
        if isinstance(w,tk.Text): return w.get('sel.first','sel.last')
        return w.get()[w.index('sel.first'):w.index('sel.last')]
    except tk.TclError: return ''

def selected_range(w):
    try:
        if isinstance(w,tk.Text):
            return tuple(str(x) for x in w.tag_ranges('sel')) or None
        if w.selection_present(): return (w.index('sel.first'),w.index('sel.last'))
    except tk.TclError: pass
    return None

def restore_selection(w,rng):
    if not rng: return
    if isinstance(w,tk.Text):
        w.tag_remove('sel','1.0','end'); w.tag_add('sel',*rng)
    else: w.selection_range(*rng)

def perform(w,action):
    if action in ('paste','cut','undo') and not editable(w): return 'break'
    is_text=isinstance(w,tk.Text)
    rng=selected_range(w)
    if action == 'all':
        if is_text: w.tag_add('sel','1.0','end-1c')
        else: w.selection_range(0,'end')
    elif action in ('copy','cut'):
        value=selection(w)
        if not value: return None if action=='copy' else 'break'
        w.clipboard_clear(); w.clipboard_append(value)
        if action=='cut':
            w.delete(*rng)
        else: restore_selection(w,rng)
    elif action == 'undo':
        if not is_text or not w.cget('undo'): return None
        try: w.edit_undo()
        except tk.TclError: pass
    elif action == 'paste':
        try: value=w.clipboard_get()
        except tk.TclError: return 'break'
        if rng:
            w.delete(*rng)
            if is_text: w.mark_set('insert',rng[0])
            else: w.icursor(rng[0])
        w.insert('insert',value)
        if is_text: w.see('insert')
    return 'break'

def install(root):
    if getattr(root,'_az_clipboard_installed',False): return
    root._az_clipboard_installed=True
    def attach(w):
        if isinstance(w,TYPES):
            # Keep selection independent of OS clipboard ownership.
            w.configure(exportselection=False)
            tags=w.bindtags()
            if TAG not in tags: w.bindtags((TAG,)+tags)
    def mapped(e): attach(e.widget)
    def key(e):
        action=WIN_KEYS.get(e.keycode) if sys.platform=='win32' else None
        action=action or KEYS.get(e.keysym.lower())
        if action: return perform(e.widget,action)
    def menu(e):
        w=e.widget; w.focus_set()
        previous=getattr(w,'_az_clipboard_menu',None)
        if previous is not None: previous.destroy()
        m=tk.Menu(w,tearoff=False); w._az_clipboard_menu=m
        for label,action in [('Вырезать','cut'),('Копировать','copy'),('Вставить','paste'),('Выделить всё','all'),('Отменить','undo')]:
            enabled=action in ('copy','all') or editable(w)
            if action=='undo': enabled=enabled and isinstance(w,tk.Text) and bool(w.cget('undo'))
            m.add_command(label=label,state='normal' if enabled else 'disabled',command=lambda a=action:perform(w,a))
        try: m.tk_popup(e.x_root,e.y_root)
        finally: m.grab_release()
        return 'break'
    root.bind_class(TAG,'<Control-KeyPress>',key)
    root.bind_class(TAG,'<Button-3>',menu)
    root.bind_all('<Map>',mapped,add='+')
    def walk(w):
        attach(w)
        for child in w.winfo_children(): walk(child)
    walk(root)
