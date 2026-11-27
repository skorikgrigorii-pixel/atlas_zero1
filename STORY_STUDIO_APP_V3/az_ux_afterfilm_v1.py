# -*- coding: utf-8 -*-
"""Non-destructive UX improvements for ATLAS ZERO Story Studio V3.3.5.
- Timed persistence of chapter script / existing row state
- Reference viewer with arrow navigation
No approvals, image generation, or paid calls.
"""
from __future__ import annotations
import json
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox


def install(Studio):
    """Patch class before creating its GUI. Idempotent for one process."""
    if getattr(Studio, '_az_ux_afterfilm_installed', False):
        return
    Studio._az_ux_afterfilm_installed = True
    original_init = Studio.__init__
    original_view = Studio.view_ref

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        self._az_auto_save_count = 0
        self._az_auto_save_interval_ms = 6000
        self.after(self._az_auto_save_interval_ms, lambda: _autosave_tick(self))

    def view_ref(self):
        selection = self.ref_list.selection()
        if not selection:
            return original_view(self)
        approved = [r for r in self.refs if r.get('status') == 'APPROVED' and Path(str(r.get('file',''))).is_file()]
        if not approved:
            raise ValueError('Нет доступных утверждённых изображений.')
        selected_id = self.ref_list.item(selection[0], 'values')[0]
        index = next((i for i, r in enumerate(approved) if r.get('id') == selected_id), 0)
        _reference_viewer(self, approved, index)

    Studio.__init__ = __init__
    Studio.view_ref = view_ref


def _snapshot(studio):
    # Mirrors Studio.save_previous; editor text for an unconfirmed scene is
    # intentionally NOT copied into rows (which would approve unreviewed edits).
    return {
        'script': studio.script.get('1.0', 'end-1c'),
        'rows': studio.rows,
        'audio': studio.audio.get(),
        'video': str(studio.video or ''),
    }


def _autosave_tick(studio):
    try:
        if studio.winfo_exists() and studio.current is not None and not studio.busy:
            file = studio.current / 'state.json'
            current = _snapshot(studio)
            existing = None
            if file.is_file():
                try:
                    existing = json.loads(file.read_text(encoding='utf-8-sig'))
                except (ValueError, UnicodeError):
                    existing = None
            if existing is not None and any(existing.get(k) != current[k] for k in current):
                import studio_core as core
                core.write(file, current)
                studio._az_auto_save_count += 1
                # Avoid changing status during active QC or showing intrusive dialogs.
                studio.status.set('Изменения главы сохранены автоматически')
    except Exception as exc:
        # Do not silently claim a successful save. No modal dialogs on a timer.
        try: studio.status.set('Автосохранение: ошибка — ' + str(exc)[:120])
        except Exception: pass
    finally:
        try:
            if studio.winfo_exists():
                studio.after(studio._az_auto_save_interval_ms, lambda: _autosave_tick(studio))
        except tk.TclError: pass


def _reference_viewer(studio, refs, start):
    try:
        from PIL import Image, ImageTk
    except ImportError as exc:
        raise RuntimeError('Для листания референсов нужен Pillow: python -m pip install Pillow') from exc
    win = tk.Toplevel(studio)
    win.title('Референсы — просмотр')
    win.geometry('1050x800')
    win.minsize(650, 480)
    win.transient(studio)
    win.grab_set()
    state = {'index': start}
    header = ttk.Label(win, text='', font=('Segoe UI', 11, 'bold'), anchor='center')
    header.pack(fill='x', padx=12, pady=(10, 2))
    tags = ttk.Label(win, text='', anchor='center', wraplength=980)
    tags.pack(fill='x', padx=12, pady=(0, 8))
    picture = ttk.Label(win, anchor='center')
    picture.pack(fill='both', expand=True, padx=14, pady=6)
    footer = ttk.Frame(win)
    footer.pack(fill='x', padx=12, pady=10)
    note = ttk.Label(footer, text='← / → — листать; Esc — закрыть')
    note.pack(side='left')

    def show():
        i = state['index']
        ref = refs[i]
        src = Path(ref['file'])
        header.configure(text=f'{i+1} / {len(refs)}    {ref.get("id", src.stem)}')
        tags.configure(text=', '.join(ref.get('tags', [])))
        try:
            with Image.open(src) as im:
                im.load()
                iw, ih = im.size
                avail_width = max(450, win.winfo_width() - 50)
                avail_height = max(260, win.winfo_height() - 165)
                im.thumbnail((avail_width, avail_height), Image.Resampling.LANCZOS)
                preview = ImageTk.PhotoImage(im.copy(), master=win)
            win._az_reference_preview = preview
            picture.configure(image=preview, text='')
        except Exception as exc:
            picture.configure(image='', text=f'Не удалось открыть {src.name}: {exc}')

    def move(delta):
        state['index'] = (state['index'] + delta) % len(refs)
        show()

    ttk.Button(footer, text='← Предыдущий', command=lambda: move(-1)).pack(side='left', padx=10)
    ttk.Button(footer, text='Следующий →', command=lambda: move(1)).pack(side='left', padx=5)
    ttk.Button(footer, text='Закрыть', command=win.destroy).pack(side='right')
    win.bind('<Left>', lambda e: move(-1))
    win.bind('<Right>', lambda e: move(1))
    win.bind('<Escape>', lambda e: win.destroy())
    # Keep enough focus for arrows even when clicked on the image.
    win.after(75, lambda: (show(), win.focus_set()))
    return win
