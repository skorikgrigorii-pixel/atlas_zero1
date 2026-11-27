import tempfile, tkinter as tk
from tkinter import ttk,simpledialog
from unittest.mock import patch
from pathlib import Path
import story_studio as s
import az_clipboard as cb
import az_ux_telemetry

def run():
 with tempfile.TemporaryDirectory() as d:
  r=s.Studio(d);r.update();print('PASS studio startup and telemetry import')
  try:
   with patch.object(s.sd,'askstring',side_effect=['STORY07_EP01','ES']),patch.object(s.sd,'askinteger',return_value=1): r.new_project()
   p=Path(d)/'sample.txt';p.write_text('Hola mundo. Otra frase.',encoding='utf-8')
   with patch.object(s.fd,'askopenfilename',return_value=str(p)):r.load_script()
   assert 'Hola mundo' in (r.current/'state.json').read_text();print('PASS project creation, TXT import and save')
   with patch.object(s.sd,'askinteger',return_value=2):r.new_chapter()
   r.script.insert('1.0','Second chapter');r.save();r.chapter.set('01');r.switch_chapter();assert r.script.get('1.0','end-1c')==p.read_text();print('PASS chapter switch and preservation')
   for tab,w in [(0,r.script),(2,r.prompt),(2,r.anchor)]:
    r.nb.select(tab);r.update();w.delete('1.0','end');w.insert('1.0','abc');w.focus_force();r.update()
    def check_key(key):
     w.event_generate('<Control-'+key+'>');r.update()
    check_key('a');assert cb.selection(w)=='abc',('select',str(w),cb.selection(w))
    check_key('c');assert r.clipboard_get()=='abc',('copy',str(w),repr(r.clipboard_get()))
    assert cb.selection(w)=='abc',('selection after copy',str(w),cb.selection(w))
    r.clipboard_clear();r.clipboard_append('XYZ');r.update()
    check_key('v');assert w.get('1.0','end-1c')=='XYZ',('paste replace',str(w),repr(w.get('1.0','end-1c')))
    check_key('a');check_key('x');assert w.get('1.0','end-1c')=='',('cut',str(w),repr(w.get('1.0','end-1c')))
    assert r.clipboard_get()=='XYZ';print('PASS text shortcuts',str(w))
   errors=[]
   def interact():
    dlg=[w for w in r.winfo_children() if isinstance(w,tk.Toplevel)][-1]
    def walk(w):
     for x in w.winfo_children():
      if isinstance(x,tk.Entry):return x
      y=walk(x)
      if y:return y
    try:
     w=walk(dlg);w.focus_force();r.clipboard_clear();r.clipboard_append('STORY07_EP02');w.event_generate('<Control-v>');assert w.get()=='STORY07_EP02';w.event_generate('<Control-a>');w.event_generate('<Control-c>');assert r.clipboard_get()=='STORY07_EP02';dlg.ok()
    except Exception as exc:errors.append(exc);dlg.cancel()
   r.after(200,interact);assert simpledialog.askstring('Project','ID',parent=r)=='STORY07_EP02',errors;print('PASS real modal paste and copy')
   r.nb.select(0);r.update();w=r.script;w.event_generate('<Button-3>',x=10,y=10,rootx=100,rooty=100);r.update();m=w._az_clipboard_menu;assert m.winfo_exists();m.invoke(3);assert w.tag_ranges('sel') or not w.get('1.0','end-1c');m.unpost();print('PASS context menu')
   r.clipboard_clear();r.clipboard_append('INVALID');before=r.pc.get();cb.perform(r.pc,'paste');cb.perform(r.pc,'cut');assert r.pc.get()==before;print('PASS readonly protection')
   import runpy, os, wave
   from PIL import Image
   os.environ['AZ_UX_DATA_DIR']=str(Path(d)/'telemetry')
   win_before=set(r.winfo_children())
   runpy.run_path(str(s.PREPRODUCTION/'az_preproduction.py'))['open_window'](r,Path(d),'STORY07_EP01')
   r.update();wins=[w for w in r.winfo_children() if w not in win_before and isinstance(w,tk.Toplevel)];assert wins;wins[0].destroy();print('PASS actual preproduction window')
   r.nb.select(0);r.update();s.settext(r.script,p.read_text());r.save()
   with patch.object(s.sd,'askinteger',return_value=2):r.make_draft()
   assert len(r.rows)==2;print('PASS draft scenes')
   img=Path(d)/'ref.png';Image.new('RGB',(64,36)).save(img)
   with patch.object(s.fd,'askopenfilenames',return_value=(str(img),)):r.add_ref()
   r.update();dlg=[w for w in r.winfo_children() if isinstance(w,tk.Toplevel)][-1]
   with patch.object(s.mb,'showinfo'):
    next(w for w in dlg.winfo_children() if isinstance(w,ttk.Checkbutton)).invoke()
    next(w for w in dlg.winfo_children() if isinstance(w,ttk.Button) and w.cget('text').startswith('Добавить')).invoke()
   assert len(r.refs)==1 and r.refs[0]['status']=='APPROVED';print('PASS reference import')
   audio=Path(d)/'audio.wav'
   with wave.open(str(audio),'wb') as f:f.setparams((1,2,8000,0,'NONE','not compressed'));f.writeframes(b'\x00\x00'*16000)
   r.audio.set(str(audio));r.rows[0]['image']=str(img);r.rows[0]['leo_approved_sha256']=s.c.digest(img);assert r.check()==audio and len(r._az_montage_rows)==2;print('PASS montage input check and approved frame reuse')
   assert cb.KEYS['cyrillic_em']=='paste' and cb.WIN_KEYS[86]=='paste';print('PASS Russian/Windows key mapping (static)')
  finally:r.destroy()
if __name__=='__main__':run()
