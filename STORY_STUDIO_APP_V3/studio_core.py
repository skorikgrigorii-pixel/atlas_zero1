# -*- coding: utf-8 -*-
"""Project authoring layer over V2's shared photo renderer. No network."""
import csv, hashlib, json, re, shutil, subprocess, time, unicodedata, uuid
from pathlib import Path

IMG={'.jpg','.jpeg','.png','.webp','.bmp'}
def ident(s):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,60}',s): raise ValueError('ID: только латинские буквы, цифры, _ и -')
    return s

def read(p): return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,x):
    p=Path(p); p.parent.mkdir(parents=True,exist_ok=True); tmp=p.with_name(p.name+'.'+uuid.uuid4().hex+'.tmp')
    tmp.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf-8'); tmp.replace(p)
def norm(s): return re.sub(r'\s+',' ',s.strip())
def fold(s): return ''.join(c for c in unicodedata.normalize('NFKD',s.casefold()) if not unicodedata.combining(c))
def digest(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def probe(p):
    return json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(p)],encoding='utf-8'))
def duration(p): return float(probe(p)['format']['duration'])
def locate(script,rows):
    t=norm(script); last=-1; out=[]
    for i,r in enumerate(rows,1):
        a=norm(r['anchor']); p=t.find(a,last+1)
        if not a or p<0:raise ValueError(f'Кадр {i}: якорь не найден после предыдущего: {a}')
        last=p;out.append(p)
    if not out: raise ValueError('Нет сцен')
    return out

def import_plan(text,script):
    chunks=re.split(r'(?m)^\s*(?:SHOT|FRAME)\s+\d+[^\n]*\n',text)[1:]; rows=[]
    for c in chunks:
        a=re.search(r'(?m)^AUDIO ANCHOR \([^)]*\):\s*(.+)$',c)
        p=re.search(r'(?ms)^LEONARDO PROMPT \(EN\):\s*(.+?)(?=\n\s*(?:$|[A-Z][A-Z _]+:)|\Z)',c)
        if not a or not p:raise ValueError('В одной из сцен нет AUDIO ANCHOR или LEONARDO PROMPT')
        rows.append({'anchor':a.group(1).strip(),'prompt':p.group(1).strip(),'image':'','refs':[],'refs_confirmed':False})
    t=norm(script); last=-1
    for i,r in enumerate(rows,1):
        a=norm(r['anchor']); m=re.search(re.escape(a),t[last+1:],re.I)
        if not m:raise ValueError(f'Кадр {i}: фраза не найдена: {a}')
        p=last+1+m.start();r['anchor']=t[p:p+len(m.group())];last=p
    locate(script,rows);return rows

def draft(script,n):
    # Exact source excerpts, not semantic director decisions. Partition by sentences.
    t=norm(script)
    if not t:raise ValueError('Загрузите сценарий')
    starts=[0]+[m.end() for m in re.finditer(r'[.!?…][»”]?\s+',t) if m.end()<len(t)]
    chosen=[starts[0]]
    for k in range(1,n):
        candidates=[p for p in starts if p>chosen[-1] and p<len(t)]
        if not candidates:break
        chosen.append(min(candidates,key=lambda p:abs(p-len(t)*k/n)))
    rows=[]
    for i,p in enumerate(chosen):
        end=chosen[i+1] if i+1<len(chosen) else len(t); excerpt=t[p:end]; anchor=excerpt[:min(100,len(excerpt))].strip()
        rows.append({'anchor':anchor,'prompt':'DRAFT — Adapt the following story beat into one cinematic photorealistic 16:9 still. Describe visible action, approved characters and location before generation. Story beat: '+excerpt,'image':'','refs':[],'refs_confirmed':False})
    locate(script,rows);return rows

def suggest_refs(row,refs):
    text=fold(row['prompt']); return [r['id'] for r in refs if any(re.search(r'(?<!\w)'+re.escape(fold(t))+r'(?!\w)',text) for t in r['tags'] if t.strip())]
def validate_refs(row,refs):
    by={r['id']:r for r in refs if r.get('status')=='APPROVED'}
    if not row.get('refs_confirmed'):raise ValueError('Подбор референсов не подтверждён')
    for k in row.get('refs',[]):
        r=by.get(k)
        if not r or not Path(r['file']).is_file() or digest(r['file'])!=r['sha256']:raise ValueError('Референс отсутствует/изменён: '+k)
    return [by[k] for k in row.get('refs',[])]
def make_package(project,chapter,script,rows,audio,dest,language='ES'):
    pos=locate(script,rows); audio=Path(audio).resolve(); info=probe(audio)
    if not any(x['codec_type']=='audio' for x in info['streams']):raise ValueError('Нет аудиопотока')
    dur=float(info['format']['duration']);
    if dur<=0:raise ValueError('Некорректная длительность')
    for i,r in enumerate(rows,1):
        p=Path(r['image'])
        if not p.is_file() or p.suffix.lower() not in IMG:raise ValueError(f'Кадр {i}: выберите изображение')
    dest=Path(dest);dest.mkdir(parents=True,exist_ok=False); (dest/'images').mkdir()
    (dest/'script.txt').write_text(script,encoding='utf-8')
    with (dest/'shot_map.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['shot','image','anchor_character_position','audio_anchor_es','sha256']);w.writeheader()
        for i,(r,p) in enumerate(zip(rows,pos),1):
            src=Path(r['image']); rel='images/SHOT_%03d%s'%(i,src.suffix.lower()); shutil.copy2(src,dest/rel)
            w.writerow({'shot':i,'image':rel,'anchor_character_position':p,'audio_anchor_es':norm(r['anchor']),'sha256':digest(dest/rel)})
    cfg={'chapter':chapter,'expected_shots':len(rows),'audio_filename':audio.name,'audio_min_seconds':max(.01,dur-.1),'audio_max_seconds':dur+.1,'audio_sha256':digest(audio),'output_filename':f'{project}_{language}_CH{chapter}_REVIEW_V1.mp4','normalize_images':True}
    write(dest/'chapter.json',cfg);return dest/'chapter.json'

def approved(path):
    path=Path(path); marker=path.with_name(path.stem+'.approval.json'); d=read(marker)
    if d.get('status')!='APPROVED_BY_USER' or d.get('video_sha256')!=digest(path):raise ValueError('Нет действующего утверждения: '+str(path))
    return True

def compile_film(items,dest,log=print,*,require_approval=True):
    # User-provided approvals are checked before every render. Normalize different legacy formats.
    items=[Path(p).resolve() for p in items];
    if not items or len(set(items))!=len(items):raise ValueError('Нет глав или есть дубликаты')
    if require_approval:
        for p in items:approved(p)
    dest=Path(dest);dest.mkdir(parents=True,exist_ok=False);out=dest/'FULL_REVIEW.mp4'; tmp=dest/'segments';tmp.mkdir(); segments=[]; expected=0
    def run(args):subprocess.run(args,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    try:
        for i,p in enumerate(items,1):
            log(f'Глава {i}/{len(items)}: нормализация');expected+=duration(p); q=tmp/f'{i:03d}.mp4'
            run(['ffmpeg','-v','error','-nostdin','-n','-i',str(p),'-map','0:v:0','-map','0:a:0','-vf','fps=25,scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p','-c:v','libx264','-preset','veryfast','-crf','19','-c:a','aac','-ar','44100','-ac','2','-b:a','192k',str(q)]);segments.append(q)
        offsets=[]; offset=0.0
        for q in segments:
            offsets.append(offset);offset+=duration(q)
        manifest=tmp/'join.ffconcat';manifest.write_text('ffconcat version 1.0\n'+''.join("file '"+p.name+"'\n" for p in segments),encoding='utf-8')
        log('Объединение и декодирование');partial=dest/'full.partial.mp4'
        run(['ffmpeg','-v','error','-nostdin','-n','-f','concat','-safe','0','-i',str(manifest),'-c','copy','-movflags','+faststart',str(partial)])
        run(['ffmpeg','-v','error','-xerror','-nostdin','-i',str(partial),'-f','null','-'])
        if abs(duration(partial)-expected)>max(.5,len(items)*.12):raise ValueError('Не совпадает суммарная длительность')
        partial.rename(out);write(dest/'full_report.json',{'status':'REVIEW_NOT_APPROVED','inputs':[{'path':str(p),'sha256':digest(p)} for p in items],'duration':duration(out),'sha256':digest(out),'segment_offsets':offsets,'draft':not require_approval});return out
    finally:shutil.rmtree(tmp,ignore_errors=True)
