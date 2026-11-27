# -*- coding: utf-8 -*-
"""Safe wardrobe mapper for Story Studio V3.3.5; no paid calls.
Keeps already approved scene refs and Leonardo images unchanged.
"""
import json, re, hashlib, os, shutil, datetime
from pathlib import Path
from tkinter import messagebox as mb

# Established matches for Story06 only. Further projects may use exact COST_ID tags.
STORY06 = {
 'COST_01':('CHAR_01','costume_home'), 'COST_02':('CHAR_01','costume_arrival'),
 'COST_03':('CHAR_01','costume_day'), 'COST_04':('CHAR_01','costume_garden'),
 'COST_05':('CHAR_01','costume_evening'), 'COST_06':('CHAR_01','costume_emerald'),
 'COST_07':('CHAR_01','costume_best_worn'), 'COST_08':('CHAR_01','costume_wedding'),
 'COST_09':('CHAR_02','costume_day'), 'COST_10':('CHAR_02','costume_garden'),
 'COST_11':('CHAR_02','costume_evening'), 'COST_12':('CHAR_02','costume_travel'),
 'COST_13':('CHAR_02','costume_wedding'),
 'COST_15':('CHAR_03','costume_travel'), 'COST_17':('CHAR_03','costume_evening'),
 'COST_19':('CHAR_04','costume_day'), 'COST_20':('CHAR_04','costume_garden'),
 'COST_21':('CHAR_04','costume_wedding'),
 'COST_22':('CHAR_05','costume_home'), 'COST_23':('CHAR_05','costume_ill'),
 'COST_24':('CHAR_05','costume_wedding'), 'COST_25':('CHAR_06','costume_uniform'),
 'COST_26':('CHAR_06','costume_civilian'), 'COST_27':('CHAR_07','costume_home'),
 'COST_28':('CHAR_08','costume_day'), 'COST_30':('CHAR_10','costume_day'),
}


def source_costumes(root, project):
    path=root/'AZ_PREPRODUCTION_PROJECTS'/('STORY06' if project=='STORY6' else project)/'state.json'
    if not path.is_file():return {}
    doc=json.loads(path.read_text(encoding='utf-8-sig'))
    return {r['id']:r for r in doc.get('results',{}).get('concept',{}).get('costumes',[]) if isinstance(r,dict) and r.get('id')}


def reference_index(refs):
    index={}; valid={}
    for r in refs:
        if r.get('status')!='APPROVED' or not r.get('id'):continue
        path=Path(r.get('file') or '')
        if not path.is_file() or path.suffix.lower() not in ('.png','.jpg','.jpeg','.webp','.bmp'):continue
        rid=r['id'];valid[rid]=r
        tags=[str(t) for t in r.get('tags',[]) if t]
        for key in (rid,*tags):index.setdefault(('exact',key.lower()),set()).add(rid)
        # Character/slot from canonical imported tags, or stable imported ID.
        if len(tags)>=2 and tags[0].startswith('CHAR_') and tags[1].startswith('costume_'):
            index.setdefault(('slot',tags[0],tags[1]),set()).add(rid)
        match=re.match(r'^(CHAR_\d+)_{1,2}(costume_[a-z0-9_]+)$',rid,re.I)
        if match:index.setdefault(('slot',match.group(1).upper(),match.group(2).lower()),set()).add(rid)
    return valid,index


def costume_ids(row):
    ids=row.get('az_costume_ids')
    if ids is None:ids=row.get('az_requested_reference_ids',[])
    if isinstance(ids,str):ids=[ids]
    return list(dict.fromkeys(str(v).upper() for v in ids if re.fullmatch(r'COST_[A-Z0-9_-]+',str(v),re.I)))


def assignable(cost, row, concept, index, project, custom):
    matches=index.get(('exact',cost.lower()),set())
    if len(matches)==1:return next(iter(matches)),None
    if len(matches)>1:return None,'несколько референсов с точным ID'
    meta=concept.get(cost,{})
    owner=meta.get('character_id')
    spec=custom.get(cost)
    if spec is None and project=='STORY6':spec=STORY06.get(cost)
    if spec is None:return None,'нет достоверной карты костюма'
    char,slot=spec
    if owner and owner!=char:return None,'не совпадает владелец костюма'
    scene_chars={x for x in row.get('az_requested_reference_ids',[]) if isinstance(x,str) and re.fullmatch(r'CHAR_\d+',x)}
    if scene_chars and char not in scene_chars:return None,'персонажа нет в сцене'
    options=index.get(('slot',char,slot),set())
    if len(options)!=1:return None,('не найден '+char+' '+slot if not options else 'несколько изображений '+char+' '+slot)
    return next(iter(options)),None


def apply(root, project='STORY6', dry_run=False):
    root=Path(root).resolve();base=root/'STORY_STUDIO_PROJECTS'/project
    if not (base/'project.json').is_file():raise ValueError('Нет производственного проекта: '+str(base))
    refpath=base/'references.json'
    if not refpath.is_file():raise ValueError('Нет библиотеки референсов Story Studio')
    refs=json.loads(refpath.read_text(encoding='utf-8-sig'))
    valid,index=reference_index(refs)
    concept=source_costumes(root,project)
    custom={}
    custom_path=base/'az_costume_map.json'
    if custom_path.is_file():
        raw=json.loads(custom_path.read_text(encoding='utf-8-sig'))
        if not isinstance(raw,dict):raise ValueError('az_costume_map.json должен быть словарём')
        for k,v in raw.items():
            if not isinstance(v,list) or len(v)!=2:raise ValueError('Неверное назначение '+k)
            custom[k]=tuple(v)
    files=sorted((base/'chapters').glob('*/state.json'))
    report={'project':project,'chapters':0,'scenes':0,'outfit_mentions':0,'added':0,'already_present':0,'confirmed_untouched':0,'images_untouched':0,'unresolved':{},'changed':[]}
    changes=[]
    for path in files:
        document=json.loads(path.read_text(encoding='utf-8-sig'))
        rows=document.get('rows',[])
        if not rows:continue
        report['chapters']+=1
        updated=False
        for i,row in enumerate(rows,1):
            report['scenes']+=1
            ids=costume_ids(row);report['outfit_mentions']+=len(ids)
            if not ids:continue
            if row.get('refs_confirmed'):
                report['confirmed_untouched']+=1
                continue
            if row.get('image') or row.get('leo_candidate'):
                report['images_untouched']+=1
                continue
            old=list(row.get('refs',[]));new=list(old);miss=[]
            for cid in ids:
                rid,reason=assignable(cid,row,concept,index,project,custom)
                if rid:
                    if rid not in new:
                        if len(new)>=6:miss.append(cid+': ограничение 6 референсов')
                        else:new.append(rid);report['added']+=1
                    else:report['already_present']+=1
                else:miss.append(cid+': '+reason)
            if miss:report['unresolved'][f'{path.parent.name}/SHOT_{i:03}']=miss
            if new!=old:
                row['refs']=new
                row['az_wardrobe_unresolved']=miss
                updated=True
        if updated:changes.append((path,document));report['changed'].append(path.parent.name)
    if changes and not dry_run:
        stamp=datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
        backup=root/'AZ_PREPRODUCTION_BACKUP'/('wardrobe_v3_'+stamp)
        backup.mkdir(parents=True,exist_ok=False)
        for path,_ in changes:
            dest=backup/path.parent.name/'state.json';dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,dest)
        for path,doc in changes:
            temp=path.with_name('state.json.wardrobe_v3_tmp')
            temp.write_text(json.dumps(doc,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
            os.replace(temp,path)
        report['backup']=str(backup)
    return report


def auto_all(studio):
    if studio.selected is not None and studio.selected<len(studio.rows):
        r=studio.rows[studio.selected]
        from_ui=[x.strip() for x in studio.ref_ids.get().split(',') if x.strip()]
        if from_ui!=r.get('refs',[]) or studio.prompt.get('1.0','end-1c').strip()!=r.get('prompt','').strip() or studio.anchor.get('1.0','end-1c').strip()!=r.get('anchor','').strip():
            raise ValueError('Сначала сохраните изменения текущей сцены')
    studio.save()
    report=apply(studio.repo,studio.project.get())
    # Reload without switch_project or save_previous writing an older state.
    path=studio.cp()/'state.json'
    if path.is_file():studio.rows=json.loads(path.read_text(encoding='utf-8-sig')).get('rows',[])
    sel=studio.selected;studio.refresh_rows()
    if sel is not None and sel<len(studio.rows):studio.tree.selection_set(str(sel));studio.select_scene()
    msg=f"Глав: {report['chapters']}; сцен: {report['scenes']}\nКостюмных назначений: {report['outfit_mentions']}\nДобавлено: {report['added']}\nНеоднозначных сцен: {len(report['unresolved'])}\nПодтверждённые и готовые изображения сохранены."
    studio.status.set('Костюмы: добавлено '+str(report['added']))
    mb.showinfo('Подбор костюмов по всем главам',msg,parent=studio)
    return report


def auto_one(studio):
    # Avoid silently saving unsaved manual edits. One-scene button reuses safe all-chapter mechanism.
    return auto_all(studio)
