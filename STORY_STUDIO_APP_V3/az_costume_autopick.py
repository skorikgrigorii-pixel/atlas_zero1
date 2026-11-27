# -*- coding: utf-8 -*-
"""Conservative wardrobe enrichment for existing Story Studio. Offline; no API calls.

Authoritative costume IDs come from approved PRE-PRODUCTION scene metadata.
Approved image paths are sourced from Story Studio reference records. Never replace an
approved image, overwrite a manual assignment, or reset an existing confirmation.
"""
from __future__ import annotations
import json, re
from pathlib import Path
from tkinter import messagebox as mb

# Explicit, reusable wardrobe vocabulary; categories are not cast or identity aliases.
SLOT_HINTS = {
    'home': ('домашн','дома','повседневн','гостиной','бедн','скромн','вдовы','home','casual'),
    'arrival': ('прибыт','приезд','встреча у входа','arrival'),
    'travel': ('дорожн','поездк','путешеств','дорог','travel','journey'),
    'day': ('дневн','день','day','дневного'),
    'garden': ('сад','прогулк','garden','walking'),
    'evening': ('вечерн','evening','платье для вечера'),
    'dinner': ('ужин','парадн','официальн','dinner'),
    'wedding': ('свадебн','свадьб','венчан','wedding'),
    'study': ('кабинет','рабоч','study'),
    'drawing_room': ('гостин','drawing room','drawing_room','parlor'),
    'best_worn': ('изношенн','поношенн','потёрт','бедн','best_worn'),
    'emerald': ('изумруд','emerald'),
    'parlor': ('гостин','приёмн','parlor'),
    'ill': ('болезн','больн','ночн','ill','sick'),
    'uniform': ('мундир','офицер','uniform'),
    'civilian': ('гражданск','civilian'),
    'portrait': ('портрет','portrait'),
}

# Canonical, explicitly disambiguated source ids for STORY06 where a costume is
# not distinguishable from slot names using generic terminology alone. These are
# hints, NOT identity of an image. A hint is used only when one verified approved
# reference exists for the expected character and slot.
STORY06_SLOT_HINTS = {
    'COST_01': ('CHAR_01','home'),
    'COST_02': ('CHAR_01','arrival'),
    'COST_03': ('CHAR_01','day'),
    'COST_04': ('CHAR_01','garden'),
    'COST_05': ('CHAR_01','evening'),
    'COST_06': ('CHAR_01','emerald'),
    'COST_07': ('CHAR_01','best_worn'),
    'COST_08': ('CHAR_01','wedding'),
    'COST_09': ('CHAR_02','day'),
    'COST_10': ('CHAR_02','garden'),
    # COST_11 could be dinner or evening: handled contextually, never guessed
    'COST_12': ('CHAR_02','travel'),
    'COST_13': ('CHAR_02','wedding'),
    # Other characters/slots require disambiguation against actual approved wardrobe
    # descriptors (many characters have multiple day/evening outfits).
    'COST_19': ('CHAR_04','day'),
    'COST_20': ('CHAR_04','garden'),
    'COST_21': ('CHAR_04','wedding'),
    'COST_22': ('CHAR_05','home'),
    'COST_23': ('CHAR_05','ill'),
    'COST_24': ('CHAR_05','wedding'),
    'COST_25': ('CHAR_06','uniform'),
    'COST_26': ('CHAR_06','civilian'),
    'COST_27': ('CHAR_07','home'),
    'COST_28': ('CHAR_08','day'),
    'COST_29': ('CHAR_09','portrait'),
    'COST_30': ('CHAR_10','day'),
}


def _tokens(s):
    return re.sub(r'[^a-z0-9_]+','_',str(s).lower()).strip('_')


def _load_concept(studio):
    # Uses read-only source, ignores all non-verified project ids.
    name=studio.project.get()
    source=studio.repo/'AZ_PREPRODUCTION_PROJECTS'/('STORY06' if name=='STORY6' else name)/'state.json'
    if not source.is_file():return {}
    try:
        data=json.loads(source.read_text(encoding='utf-8-sig'))
        concept=data.get('results',{}).get('concept',{})
        return {x['id']:x for x in concept.get('costumes',[]) if x.get('id') and x.get('character_id')}
    except (OSError,ValueError,TypeError,KeyError):return {}


def _validated_refs(studio):
    """Only approved refs already registered in production, with local image file."""
    ret={}
    for r in studio.refs:
        if r.get('status') != 'APPROVED':continue
        path=Path(r.get('file') or '')
        if not path.is_file() or path.suffix.lower() not in ('.png','.jpg','.jpeg','.webp','.bmp'):continue
        rid=r.get('id')
        if rid:ret[rid]=r
    return ret


def _get_costume_ids(row):
    ids=row.get('az_costume_ids')
    if ids is None:ids=[x for x in row.get('az_requested_reference_ids',[]) if re.fullmatch(r'COST_[A-Za-z0-9_-]+',str(x),re.I)]
    return list(dict.fromkeys(str(v) for v in ids if str(v).strip()))


def _choice(cost_id, row, costumes, valid, project):
    """Return (rid or None, reason). Require unique approved, same-character match."""
    meta=costumes.get(cost_id,{})
    char=meta.get('character_id')
    if not char:
        # Universal alternative: explicit producer-provided costume reference ID.
        exact=[r for rid,r in valid.items() if rid==cost_id or cost_id in r.get('tags',[])]
        if len(exact)==1:return exact[0]['id'],None
        return None,'нет утверждённого описания костюма'
    slots=[]
    for rid,r in valid.items():
        # Stable imported Story06 refs are CHAR_01__costume_home; also tags [CHAR_01,costume_home,...].
        tags=r.get('tags',[]) or []
        slot=(str(tags[1]) if len(tags)>=2 and str(tags[0])==char else '')
        if not slot and rid.startswith(char+'__'):slot=rid[len(char)+2:]
        if slot.startswith('costume_'):
            slots.append((slot[len('costume_'):],rid))
    if not slots:return None,'нет утверждённых вариантов одежды персонажа '+char
    # Exact ID is strongest evidence, if an explicit ID was provided by production.
    exact=[rid for s,rid in slots if s==_tokens(cost_id).lower()]
    if len(exact)==1:return exact[0],None
    # Same character and known slot -> unique approved image.
    hint=STORY06_SLOT_HINTS.get(cost_id) if project=='STORY6' else None
    if hint and hint[0]==char:
        expected=hint[1]
        found=[rid for slot,rid in slots if slot==expected]
        if len(found)==1:return found[0],None
        if len(found)>1:return None,'несколько утверждённых изображений '+expected
        # Never substitute a different costume when the expected image is absent.
        return None,'нет утверждённого варианта '+expected
    # Generic wardrobe semantics: choose only a strictly unique highest scoring slot.
    desc=(str(meta.get('description') or '')+' '+str(row.get('action') or '')).lower()
    scored=[]
    for slot,rid in slots:
        words=SLOT_HINTS.get(slot,(slot,))
        hits=sum(1 for w in words if w in desc)
        if hits:scored.append((hits,slot,rid))
    if not scored:return None,'одежда не сопоставлена по описанию'
    best=max(x[0] for x in scored)
    winners=[x for x in scored if x[0]==best]
    if len(winners)!=1:return None,'несколько подходящих вариантов одежды'
    # Single generic word is too weak for projects with several day/evening outfits.
    if best<2:return None,'слабое совпадение названия одежды'
    return winners[0][2],None


def enrich_row(row,studio,valid,costumes):
    """Pure update of an *unconfirmed* scene only. All existing ids remain in order."""
    costs=_get_costume_ids(row)
    if not costs:return 0,[]
    known=set(valid)
    existing=list(row.get('refs') or [])
    added=[];unresolved=[]
    for cost in costs:
        rid,err=_choice(cost,row,costumes,valid,studio.project.get())
        if rid and rid not in existing and rid not in added:
            if len(existing)+len(added)>=6:
                unresolved.append(cost+': лимит 6 референсов');continue
            added.append(rid)
        elif err:unresolved.append(cost+': '+err)
    if added:
        row['refs']=existing+added
    # Do not overwrite director_missing metadata; track costume-specific issues separately.
    row['az_costume_unresolved']=unresolved
    return len(added),unresolved


def _guard_unsaved(studio):
    if studio.selected is None:return
    row=studio.rows[studio.selected]
    if (studio.prompt.get('1.0','end-1c').strip()!=str(row.get('prompt','')).strip()
        or studio.anchor.get('1.0','end-1c').strip()!=str(row.get('anchor','')).strip()
        or [x.strip() for x in studio.ref_ids.get().split(',') if x.strip()] != row.get('refs',[])):
        raise ValueError('Есть несохранённые правки сцены. Сначала «Подтвердить и сохранить».')


def _base_refs(row, studio, valid):
    """Preserve existing semantic reference assignments for faces, locations, props."""
    if not row.get('az_requested_reference_ids'):return 0
    try:
        import az_story06_batch
        proposed,_=az_story06_batch._safe_suggestions(row,studio.refs)
    except (AttributeError,ImportError):return 0
    ids=list(row.get('refs') or []);added=0
    for rid in proposed:
        if rid not in ids and rid in valid and len(ids)<6:
            ids.append(rid);added+=1
    if added:row['refs']=ids
    return added


def auto_all(studio):
    """Apply across every existing chapter, not just currently open chapter."""
    if not studio.rows:raise ValueError('Нет сцен текущей главы')
    _guard_unsaved(studio)
    # Flush GUI before scanning. Current selected row is unmodified by this function.
    studio.save()
    valid=_validated_refs(studio);costumes=_load_concept(studio)
    root=studio.pp()/'chapters'
    paths=sorted(root.glob('*/state.json'))
    if not paths:raise ValueError('Не найдены сохранённые главы')
    plan=[];totals={'scenes':0,'confirmed':0,'new':0,'affected':0,'unresolved':0,'chapters':0}
    for path in paths:
        try:data=json.loads(path.read_text(encoding='utf-8-sig'))
        except (OSError,ValueError) as exc:raise ValueError('Не удалось прочитать '+str(path)+': '+str(exc))
        rows=data.get('rows',[])
        if not rows:continue
        totals['chapters']+=1
        changed=False
        for row in rows:
            totals['scenes']+=1
            if row.get('refs_confirmed'):
                totals['confirmed']+=1
                continue
            nbase=_base_refs(row,studio,valid)
            ncost,issues=enrich_row(row,studio,valid,costumes)
            if nbase or ncost:
                totals['new']+=nbase+ncost;totals['affected']+=1;changed=True
            if issues:totals['unresolved']+=1
        if changed:plan.append((path,data))
    # Backup modified chapter state files OUTSIDE the project selector.
    if plan:
        import datetime, shutil
        backup=studio.repo/'AZ_PREPRODUCTION_BACKUP'/('costume_autopick_'+datetime.datetime.now().strftime('%Y%m%d_%H%M%S'))
        backup.mkdir(parents=True,exist_ok=False)
        for path,_ in plan:
            target=backup/path.parent.name/'state.json'
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(path,target)
        # Write atomically per chapter. Source snapshots are retained for restore.
        import os
        for path,data in plan:
            temp=path.with_name('state.json.costume_tmp')
            temp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
            os.replace(temp,path)
    # Reload the current chapter to avoid accidental stale saves on window close.
    current=studio.cp()/'state.json'
    if current.is_file():
        data=json.loads(current.read_text(encoding='utf-8-sig'))
        studio.rows=data.get('rows',[])
    selection=studio.selected
    studio.refresh_rows()
    if selection is not None and selection<len(studio.rows):
        studio.tree.selection_set(str(selection));studio.select_scene()
    message=(f'Обработано глав: {totals["chapters"]}. Сцен: {totals["scenes"]}.\n'
             f'Добавлено референсов: {totals["new"]} в {totals["affected"]} сценах.\n'
             f'Утверждённых сцен оставлено без изменений: {totals["confirmed"]}.\n'
             f'Требуют ручного уточнения костюма: {totals["unresolved"]}.\n\n'
             'Одежда назначается только при однозначном соответствии.\n'
             'Подтверждения и готовые кадры не сброшены.')
    studio.status.set('Автоподбор: '+str(totals['chapters'])+' глав, '+str(totals['new'])+' добавленных референсов')
    mb.showinfo('Референсы всех глав',message,parent=studio)
    return totals

def auto_one(studio):
    row=studio.getrow()
    _guard_unsaved(studio)
    if row.get('refs_confirmed'):
        mb.showinfo('Референсы','Сцена уже подтверждена. Автоподбор не меняет утверждённый набор.',parent=studio)
        return
    valid=_validated_refs(studio);costumes=_load_concept(studio)
    nbase=_base_refs(row,studio,valid)
    n,unresolved=enrich_row(row,studio,valid,costumes)
    if n or nbase:
        studio.ref_ids.set(', '.join(row['refs']))
        studio.save()
    studio.status.set(f'Автоподбор одежды: добавлено {n}; нерешённых {len(unresolved)}')
